import asyncio
from mcp_flight import tavily_mcp_search, get_all_tools, sync_flight_mcp_search

if __name__ == '__main__':
    print("Testing Tavily MCP...")
    res = asyncio.run(tavily_mcp_search("best hotels in nepal"))
    print(res[:300])

    print("\nListing all MCP tools...")
    tools = asyncio.run(get_all_tools())
    for t in tools:
        print("-", t.name)

    print("\nTesting Flight MCP...")
    success, flight_res = sync_flight_mcp_search(query="flights from dhaka to nepal", origin="Dhaka")
    print(flight_res[:300])
