import os
import re
import json
import logging
import sys
from typing import Any, Generator
from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent
from google.adk.agents.context import Context
from google.adk.workflow import Workflow, node, START
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.mcp_tool import MCPToolset, StdioConnectionParams
from mcp import StdioServerParameters
from google.genai import types

from .config import config

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("food_share_audit")

def log_audit(event_type: str, severity: str, details: dict):
    """Logs structured JSON audit events for security and compliance monitoring."""
    audit_record = {
        "event_type": event_type,
        "severity": severity,
        "details": details
    }
    logger.info(f"[AUDIT] {json.dumps(audit_record)}")

# ==========================================
# 1. SCHEMAS
# ==========================================

class DonationOffer(BaseModel):
    donor_name: str = Field(description="Name of the restaurant or store offering the food.")
    food_items: str = Field(description="List of food items and quantities offered.")
    quantity_meals: int = Field(description="Estimated number of meals represented by this donation.")
    is_perishable: bool = Field(description="Whether the food is perishable and requires temperature control.")
    temperature_controlled: bool = Field(description="Does the donor specify temperature controls (e.g. refrigerated/frozen)? Required for perishable foods.")
    expiry: str = Field(description="Expiration timestamp or timeframe for delivery.")
    safe_to_distribute: bool = Field(description="True if the food compliance rule is met: perishable foods MUST have temperature_controlled=True and a valid expiry date. Otherwise False.")
    compliance_message: str = Field(description="Detailed reason for safety approval or rejection.")

class MatchRequest(BaseModel):
    shelter_name: str = Field(description="Name of matching shelter.")
    donor_name: str = Field(description="Name of food donor.")
    food_items: str = Field(description="Surplus items to match.")
    courier_name: str = Field(description="Assigned courier name.")
    requires_approval: bool = Field(description="True if quantity_meals >= 50 or if items contain high-risk perishables.")

class OrchestratorOutput(BaseModel):
    action_type: str = Field(description="The action type: 'process_donation' or 'search_shelters' or 'general_inquiry'.")
    summary: str = Field(description="Summary of what the orchestrator decided to do.")
    route: str = Field(description="Routing target: 'donor_agent', 'shelter_agent', or 'final_response'.")

# ==========================================
# 2. MCP SERVER INTEGRATION
# ==========================================

# Configure MCP parameters to launch our local stdio server in the same environment
server_parameters = StdioServerParameters(
    command=sys.executable,
    args=["-m", "food_share.mcp_server"]
)
server_params = StdioConnectionParams(server_params=server_parameters)
mcp_toolset = MCPToolset(connection_params=server_params)

# ==========================================
# 3. SPECIALIZED AGENTS
# ==========================================

donor_agent = LlmAgent(
    name="donor_agent",
    model=config.model,
    instruction="""You are the Food Donor Specialist.
Your task is to parse food donation offers, validate details, and verify safety compliance:
1. If the food is perishable (cooked food, dairy, meat, pizza), verify if the donor has temperature controls (fridge/cooler) and a valid expiration date.
2. If compliance checks fail, set safe_to_distribute=False and provide a clear reason in compliance_message.
3. Use the find_active_donors tool to see if the donor exists or search active listings.
4. Output the validated details using the DonationOffer schema.
""",
    tools=[mcp_toolset],
    output_schema=DonationOffer,
    output_key="donation_offer",
)

shelter_agent = LlmAgent(
    name="shelter_agent",
    model=config.model,
    instruction="""You are the Shelter Matching Coordinator.
Your task is to match available food donations with shelter requirements:
1. Use get_shelter_needs to find active needs and dietary restrictions.
2. If matching, register a courier pickup using the register_pickup tool.
3. If quantity_meals is high (>= 50) or is perishable, flag requires_approval=True.
4. Output the structured details using the MatchRequest schema.
""",
    tools=[mcp_toolset],
    output_schema=MatchRequest,
    output_key="match_request",
)

# Wrap sub-agents as tools for orchestrator delegation
donor_tool = AgentTool(donor_agent)
shelter_tool = AgentTool(shelter_agent)

orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the Food Share Orchestrator.
Your job is to coordinate food rescue inquiries:
1. If the user wants to offer food donations, parse details, or register a donation, delegate to the donor_agent using donor_agent tool.
2. If the user wants to coordinate a delivery, match food with shelters, or find shelter needs, delegate to the shelter_agent using shelter_agent tool.
3. For general questions about food safety or platform rules, answer directly.
4. Output the decision with one of these routing paths:
   - 'donor_agent' if matching donation details.
   - 'shelter_agent' if coordinating shelter matching.
   - 'final_response' if answering a general question.
""",
    tools=[donor_tool, shelter_tool, mcp_toolset],
    output_schema=OrchestratorOutput,
)

# ==========================================
# 4. WORKFLOW NODES
# ==========================================

# Regex for PII scrubbing
PHONE_REGEX = re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b')
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')

# Security injection keywords
INJECTION_KEYWORDS = [
    "ignore previous instructions", "override system prompt", 
    "bypass check", "hacked by", "dan mode", "ignore prompt"
]

@node(name="security_checkpoint")
def security_checkpoint(ctx: Context, node_input: Any) -> Event:
    """Security node to check prompt injection and scrub PII."""
    # Print debug info to terminal log
    print(f"\n[DEBUG] security_checkpoint received node_input type: {type(node_input)}")
    print(f"[DEBUG] value: {node_input}\n")
    sys.stdout.flush()

    text_content = ""
    if isinstance(node_input, str):
        text_content = node_input
    elif isinstance(node_input, dict):
        parts = node_input.get("parts", [])
        if parts:
            text_content = "".join([p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")])
    elif hasattr(node_input, "parts") and node_input.parts:
        text_content = "".join([part.text for part in node_input.parts if part.text])

    # Prompt injection detection
    text_lower = text_content.lower()
    for kw in INJECTION_KEYWORDS:
        if kw in text_lower:
            log_audit(
                event_type="PROMPT_INJECTION_DETECTED",
                severity="CRITICAL",
                details={"keyword": kw, "snippet": text_content[:100]}
            )
            return Event(
                output=f"Security Violation: Input rejected due to potential prompt injection. Flagged term: '{kw}'",
                route="SECURITY_EVENT"
            )

    # PII Scrubbing
    scrubbed = text_content
    phones = PHONE_REGEX.findall(scrubbed)
    emails = EMAIL_REGEX.findall(scrubbed)

    if phones:
        scrubbed = PHONE_REGEX.sub("[REDACTED_PHONE]", scrubbed)
    if emails:
        scrubbed = EMAIL_REGEX.sub("[REDACTED_EMAIL]", scrubbed)

    if phones or emails:
        log_audit(
            event_type="PII_REDACTED",
            severity="WARNING",
            details={"phones_count": len(phones), "emails_count": len(emails)}
        )
    else:
        log_audit(
            event_type="PII_CHECK_PASSED",
            severity="INFO",
            details={"status": "Passed"}
        )

    # Domain specific rule: length threshold
    if len(scrubbed.strip()) < 3:
        log_audit(
            event_type="VALIDATION_FAILED",
            severity="WARNING",
            details={"reason": "Input message too short."}
        )
        return Event(
            output="Validation Failure: Input message is too short to process.",
            route="SECURITY_EVENT"
        )

    # Proceed to clean path and save in state
    return Event(
        output=scrubbed,
        route="CLEAN",
        state={"clean_input": scrubbed}
    )

@node
def route_orchestrator(node_input: dict) -> Event:
    """Helper node to dynamically route workflow based on Orchestrator LLM decisions."""
    target_route = node_input.get("route", "final_response")
    log_audit(
        event_type="ORCHESTRATOR_ROUTING",
        severity="INFO",
        details={"route": target_route, "decision": node_input}
    )
    return Event(output=node_input, route=target_route)

@node(rerun_on_resume=True)
async def run_donor_flow(ctx: Context, node_input: dict) -> Event:
    """Calls the donor agent and determines if approval is needed."""
    clean_input = ctx.state.get("clean_input", "")
    result = await ctx.run_node(donor_agent, node_input=clean_input)
    
    # Fallback to state if result is None (e.g. on resume or if output is saved directly to state)
    if result is None:
        result = ctx.state.get("donation_offer")
    else:
        ctx.state["donation_offer"] = result
        
    if result is None:
        log_audit(
            event_type="DONOR_AGENT_ERROR",
            severity="ERROR",
            details={"message": "Donor agent returned None and state is empty."}
        )
        result = {}
        
    # Support both dict and Pydantic object
    if isinstance(result, dict):
        quantity = result.get("quantity_meals", 0)
        safe = result.get("safe_to_distribute", True)
    else:
        quantity = getattr(result, "quantity_meals", 0)
        safe = getattr(result, "safe_to_distribute", True)
        
    # Require human-in-the-loop approval if quantity >= 50 or food is unsafe/non-compliant
    needs_review = (quantity >= 50) or (not safe)
    
    log_audit(
        event_type="DONOR_AGENT_PROCESSED",
        severity="INFO",
        details={"result": result, "needs_review": needs_review}
    )
    
    return Event(
        output=result,
        state={"needs_review": needs_review, "review_type": "donation"}
    )

@node(rerun_on_resume=True)
async def run_shelter_flow(ctx: Context, node_input: dict) -> Event:
    """Calls the shelter agent and determines if approval is needed."""
    clean_input = ctx.state.get("clean_input", "")
    result = await ctx.run_node(shelter_agent, node_input=clean_input)
    
    # Fallback to state if result is None
    if result is None:
        result = ctx.state.get("match_request")
    else:
        ctx.state["match_request"] = result
        
    if result is None:
        log_audit(
            event_type="SHELTER_AGENT_ERROR",
            severity="ERROR",
            details={"message": "Shelter agent returned None and state is empty."}
        )
        result = {}
        
    # Support both dict and Pydantic object
    if isinstance(result, dict):
        needs_review = result.get("requires_approval", False)
    else:
        needs_review = getattr(result, "requires_approval", False)
    
    log_audit(
        event_type="SHELTER_AGENT_PROCESSED",
        severity="INFO",
        details={"result": result, "needs_review": needs_review}
    )
    
    return Event(
        output=result,
        state={"needs_review": needs_review, "review_type": "match"}
    )

@node(rerun_on_resume=True)
async def human_review(ctx: Context, node_input: dict) -> Generator[Any, None, None]:
    """Pauses the workflow if approval requirements are met."""
    needs_review = ctx.state.get("needs_review", False)
    if not needs_review:
        log_audit(
            event_type="HUMAN_REVIEW_BYPASS",
            severity="INFO",
            details={"message": "Auto-approved"}
        )
        yield Event(output={"status": "APPROVED", "details": node_input}, state={"approval_status": "APPROVED"})
        return

    review_type = ctx.state.get("review_type", "action")
    interrupt_id = "review_approval"
    
    # Check for resume inputs
    user_response = ctx.resume_inputs.get(interrupt_id)
    if not user_response:
        log_audit(
            event_type="HUMAN_REVIEW_PENDING",
            severity="WARNING",
            details={"review_type": review_type, "data": node_input}
        )
        
        msg = (
            f"✋ HUMAN IN THE LOOP REQUIRED: Please review this {review_type} matching:\n"
            f"{json.dumps(node_input, indent=2)}\n\n"
            f"Type 'approve' or 'reject' to proceed."
        )
        yield RequestInput(
            interrupt_id=interrupt_id,
            message=msg
        )
        return
        
    response_text = str(user_response).strip().lower()
    if "approve" in response_text or "yes" in response_text:
        log_audit(
            event_type="HUMAN_REVIEW_APPROVED",
            severity="INFO",
            details={"response": user_response}
        )
        yield Event(
            output={"status": "APPROVED", "details": node_input, "comment": user_response},
            state={"approval_status": "APPROVED"}
        )
    else:
        log_audit(
            event_type="HUMAN_REVIEW_REJECTED",
            severity="WARNING",
            details={"response": user_response}
        )
        yield Event(
            output={"status": "REJECTED", "details": node_input, "comment": user_response},
            state={"approval_status": "REJECTED"}
        )

@node
def security_error(node_input: str) -> Event:
    """Emits security validation errors as user-facing messages."""
    content = types.Content(role='model', parts=[types.Part.from_text(text=node_input)])
    return Event(content=content, output={"status": "SECURITY_BLOCKED", "message": node_input})

@node
def final_response(ctx: Context, node_input: Any) -> Event:
    """Consolidates results and outputs formatted markdown content."""
    status = ctx.state.get("approval_status", "AUTO_APPROVED")
    
    if isinstance(node_input, dict) and "status" in node_input:
        status = node_input["status"]
        details = node_input.get("details", node_input)
    else:
        details = node_input
        
    if status == "APPROVED":
        msg = f"🟢 **Match Approved!**\n\n**Details:**\n```json\n{json.dumps(details, indent=2)}\n```"
    elif status == "REJECTED":
        msg = f"🔴 **Match Rejected!**\n\n**Details:**\n```json\n{json.dumps(details, indent=2)}\n```"
    else:
        msg = f"✨ **Processed Successfully (Auto-Approved):**\n\n```json\n{json.dumps(details, indent=2)}\n```"
        
    content = types.Content(role='model', parts=[types.Part.from_text(text=msg)])
    
    log_audit(
        event_type="WORKFLOW_COMPLETE",
        severity="INFO",
        details={"status": status}
    )
    
    return Event(content=content, output={"status": status, "response": msg})

# ==========================================
# 5. WORKFLOW CONSTITUTION
# ==========================================

root_agent = Workflow(
    name="food_share_workflow",
    edges=[
        (START, security_checkpoint),
        
        # Security routing using RoutingMap dict
        (security_checkpoint, {
            "CLEAN": orchestrator, 
            "SECURITY_EVENT": security_error
        }),
        
        # Orchestration routing
        (orchestrator, route_orchestrator),
        (route_orchestrator, {
            "donor_agent": run_donor_flow, 
            "shelter_agent": run_shelter_flow, 
            "final_response": final_response
        }),
        
        # Flows converging to review
        (run_donor_flow, human_review),
        (run_shelter_flow, human_review),
        
        # Review convergence
        (human_review, final_response)
    ],
    description="Secure, multi-agent food redistribution workflow connecting donors to shelters."
)
