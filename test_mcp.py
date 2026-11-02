import os
from dotenv import load_dotenv

load_dotenv()

from mcp_flight import (
    sync_flight_mcp_search,
    sync_tavily_mcp_search,
    get_all_tools,
)
from app.agent.nodes import flight_agent, hotel_agent

def main():
    print("=" * 60)
    print("TEST 1: Testing MCP Flight Search directly...")
    print("=" * 60)
    try:
        success, flight_res = sync_flight_mcp_search(
            query="flights from dhaka to nepal",
            origin="Dhaka"
        )
        print(f"MCP Search Success: {success}")
        print("Flight MCP Results preview:\n", flight_res[:400], "...\n")
    except Exception as e:
        print(f"MCP Flight Search Error: {e}")

    print("=" * 60)
    print("TEST 2: Testing flight_agent Node...")
    print("=" * 60)
    state = {
        "user_query": "plan a 7 day trip to nepal from dhaka",
        "user_location": "Dhaka",
        "llm_calls": 0,
    }
    flight_node_res = flight_agent(state)
    print("Flight Agent Output preview:\n", flight_node_res["flight_results"][:500], "...\n")

    print("=" * 60)
    print("TEST 3: Testing hotel_agent Node...")
    print("=" * 60)
    hotel_node_res = hotel_agent(state)
    print("Hotel Agent Output preview:\n", hotel_node_res["hotel_results"][:500], "...\n")

if __name__ == "__main__":
    main()

