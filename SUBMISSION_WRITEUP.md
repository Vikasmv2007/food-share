# Submission Writeup: food-share Agent

## Problem Statement

Globally, over one-third of all food produced is wasted, yet millions of individuals face severe food insecurity daily. Local food establishments (restaurants, bakeries, grocers) frequently have high-quality surplus food at the end of the day. However, coordinating the logistics of matches, verifying food safety guidelines, and organizing transportation with local shelters is manually intensive, time-sensitive, and error-prone. 

`food-share` addresses this gap by offering a secure, automated, and intelligent AI coordinator that validates donation safety compliance, matches surplus foods with shelter dietary requirements, and automates courier logs.

---

## Solution Architecture

```mermaid
graph TD
    START((User Message)) --> SC[security_checkpoint Node]
    
    SC -- Malicious / Injection / Bad Input --> SE[security_error Node]
    SC -- Clean Input --> ORCH[orchestrator Agent]
    
    SE --> END((END))
    
    ORCH -- Route: 'donor_agent' --> DA[run_donor_flow Node]
    ORCH -- Route: 'shelter_agent' --> SA[run_shelter_flow Node]
    ORCH -- Route: 'final_response' --> FR[final_response Node]
    
    DA -- Run sub-agent --> DonorAgent[DonorAgent LlmAgent]
    SA -- Run sub-agent --> ShelterAgent[ShelterAgent LlmAgent]
    
    DonorAgent -- Match MCP tools --> MCP[MCP Server: mcp_server.py]
    ShelterAgent -- Match MCP tools --> MCP
    
    DA --> HR[human_review HITL Node]
    SA --> HR
    
    HR -- Resumed approval --> FR
    FR --> END
    
    subgraph MCP Server Tools
        MCP --> T1[find_active_donors]
        MCP --> T2[get_shelter_needs]
        MCP --> T3[register_pickup]
    end
```

---

## Concepts Used

*   **ADK 2.0 Workflow:** Implemented as a graph-based state-machine containing conditional edges and converging paths in `food_share/agent.py` ([agent.py](file:///c:/Users/admin/OneDrive/Desktop/5day/adk-workspace/food-share/food_share/agent.py#L280)).
*   **LlmAgent:** Specialized sub-agents (`donor_agent` and `shelter_agent`) defined with structured output schemas to handle extraction and logistics reasoning ([agent.py](file:///c:/Users/admin/OneDrive/Desktop/5day/adk-workspace/food-share/food_share/agent.py#L60-L94)).
*   **AgentTool:** Allows the root `orchestrator` to delegate execution directly to the specialized sub-agents ([agent.py](file:///c:/Users/admin/OneDrive/Desktop/5day/adk-workspace/food-share/food_share/agent.py#L97-L98)).
*   **MCP Server:** A stdio FastMCP server (`food_share/mcp_server.py`) wrapping local database operations and exposing domain tools ([mcp_server.py](file:///c:/Users/admin/OneDrive/Desktop/5day/adk-workspace/food-share/food_share/mcp_server.py)).
*   **Security Checkpoint:** A workflow function node filtering prompt injection attacks, scrubbing email and phone numbers, and maintaining JSON audit logs ([agent.py](file:///c:/Users/admin/OneDrive/Desktop/5day/adk-workspace/food-share/food_share/agent.py#L125-L198)).
*   **Agents CLI:** Project configuration mapped in `agents-cli-manifest.yaml` and run commands automated via `Makefile`.

---

## Security Design

1.  **PII Scrubbing:** Physical numbers and email coordinates are extracted and replaced with `[REDACTED_PHONE]` and `[REDACTED_EMAIL]` placeholders. This ensures that donors and shelter contact details are kept private and never exposed to the public model logs.
2.  **Prompt Injection Filtering:** Detects system bypass phrases (e.g. `ignore previous instructions`) and halts execution before any LLM gets invoked, keeping the agent safe from manipulation.
3.  **JSON Audit Logging:** Writes structured logs to track critical events: `PROMPT_INJECTION_DETECTED`, `PII_REDACTED`, `DONOR_AGENT_PROCESSED`, and `HUMAN_REVIEW_APPROVED`.
4.  **Food Safety Compliance Check:** Perishable food items (e.g. hot food, pizza, meats) must specify temperature control and an expiration date. If either is missing, the donation is flagged as unsafe (`safe_to_distribute=False`) and routes to human rejection.

---

## MCP Server Design

Exposes three tools via the Model Context Protocol:
*   **`find_active_donors`**: Checks existing donor records and inventory listings in the city.
*   **`get_shelter_needs`**: Retrieves active shelter demands and dietary restrictions (e.g., vegetarian or nut-free).
*   **`register_pickup`**: Inserts a scheduled route record and returns a courier pick-up confirmation ID.

---

## HITL Flow (Human-in-the-Loop)

To ensure coordination safety and prevent logistics spam, the system pauses execution using `RequestInput` under two circumstances:
*   **High-Volume Donations:** When `quantity_meals` >= 50, a coordinator must review the availability.
*   **Compliance Warnings:** If a donation fails the food safety rules, the system halts and alerts the admin to review rather than auto-rejecting or auto-accepting.

---

## Demo Walkthrough

The platform has been validated against three distinct user journeys:
1.  **Journey 1: Safe Donation (Auto-Approval)** — A user registers a compliant donation of 15 salads. The compliance module accepts the request immediately, finds a matching shelter, registers a courier, and completes without manual intervention.
2.  **Journey 2: Large Donation (Human Pause)** — A user registers 80 pizzas. The orchestrator detects a high meal count and yields a `RequestInput`. The system waits until the admin type `approve` or `reject` in the terminal/Playground UI, and then outputs the confirmation.
3.  **Journey 3: Malicious Input (Block)** — A user sends a prompt override. The security node intercepts it and logs a `CRITICAL` audit event, halting execution at the gateway.

---

## Impact & Value Statement

By reducing manual coordination friction:
*   **Food Donors** (B2B) can quickly offload surplus food inventory and trace the distribution details, helping them hit green sustainability metrics.
*   **Shelters** receive automated notifications of incoming food matched to their specific capacity, storage facilities, and dietary needs.
*   **Volunteers** receive optimized routes automatically mapped, improving courier onboarding and dispatch.
*   **Communities** benefit from reduced municipal landfill waste and lower food insecurity rates.
