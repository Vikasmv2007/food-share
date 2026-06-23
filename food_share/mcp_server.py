import sys
import json
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP Server
mcp = FastMCP("food-share-server")

# In-memory mock database
DONORS = [
    {
        "id": "don-01",
        "name": "Green Garden Bistro",
        "city": "Metroville",
        "address": "456 Salad Lane",
        "surplus_items": "20 portions of vegetarian pasta, 15 side salads",
        "temperature_controlled": True,
        "expiry": "2026-06-24T22:00:00"
    },
    {
        "id": "don-02",
        "name": "Daily Bread Bakery",
        "city": "Metroville",
        "address": "789 Rye Road",
        "surplus_items": "30 loaves of sourdough bread, 12 pastries",
        "temperature_controlled": False,
        "expiry": "2026-06-25T18:00:00"
    },
    {
        "id": "don-03",
        "name": "Piazza Pizzeria",
        "city": "Metroville",
        "address": "121 Napoli Way",
        "surplus_items": "8 boxes of hot cheese pizza (perishable)",
        "temperature_controlled": True,
        "expiry": "2026-06-23T23:59:59"
    }
]

SHELTERS = [
    {
        "id": "she-01",
        "name": "Hope Haven Community Center",
        "city": "Metroville",
        "address": "100 Safe Harbor Blvd",
        "needs": "Vegetarian meals, fresh bread, hot foods",
        "dietary_restrictions": "Vegetarian preferred, nut-free",
        "capacity_meals": 50
    },
    {
        "id": "she-02",
        "name": "Metro Youth Shelter",
        "city": "Metroville",
        "address": "250 Rising Sun Ave",
        "needs": "High-protein meals, baked goods, pizzas",
        "dietary_restrictions": "None",
        "capacity_meals": 30
    }
]

PICKUPS = []

@mcp.tool()
def find_active_donors(city: str) -> str:
    """
    Find active food donors with surplus food in a specific city.
    
    Args:
        city: Name of the city to filter donors (e.g. 'Metroville').
    """
    matches = [d for d in DONORS if d["city"].lower() == city.lower()]
    if not matches:
        return f"No active donors found in {city}."
    return json.dumps(matches, indent=2)

@mcp.tool()
def get_shelter_needs(city: str) -> str:
    """
    Get active dietary requirements and food needs for shelters in a specific city.
    
    Args:
        city: Name of the city to search (e.g. 'Metroville').
    """
    matches = [s for s in SHELTERS if s["city"].lower() == city.lower()]
    if not matches:
        return f"No active shelters found in {city}."
    return json.dumps(matches, indent=2)

@mcp.tool()
def register_pickup(donor_name: str, shelter_name: str, food_items: str, courier_name: str) -> str:
    """
    Register a food pickup, generate a delivery confirmation code, and log the route.
    
    Args:
        donor_name: Name of the food donor establishment.
        shelter_name: Name of the destination shelter.
        food_items: Description of the food items being picked up.
        courier_name: Name of the volunteer or courier handling the transport.
    """
    pickup_id = f"PKP-{1000 + len(PICKUPS):04d}"
    pickup_record = {
        "pickup_id": pickup_id,
        "donor_name": donor_name,
        "shelter_name": shelter_name,
        "food_items": food_items,
        "courier_name": courier_name,
        "status": "Scheduled"
    }
    PICKUPS.append(pickup_record)
    
    return json.dumps({
        "status": "SUCCESS",
        "pickup_id": pickup_id,
        "message": f"Successfully registered pickup route {pickup_id}. Volunteer {courier_name} will pick up '{food_items}' from {donor_name} and deliver to {shelter_name}."
    }, indent=2)

if __name__ == "__main__":
    mcp.run()
