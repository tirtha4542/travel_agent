import os
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from app.agent.state import TravelState
from app.agent.prompts import (
    ITINERARY_SYSTEM_PROMPT,
    get_itinerary_prompt,
    FINAL_SYSTEM_PROMPT,
    get_final_prompt,
)
from mcp_flight import (
    sync_tavily_mcp_search,
    sync_aviation_mcp_call,
    sync_flight_mcp_search,
)
from app.agent.tools.flight_tool import search_flights

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY environment variable is not set")

llm = ChatGroq(model="openai/gpt-oss-120b", api_key=GROQ_API_KEY, max_tokens=1000)


def flight_agent(state: TravelState):
    """Fetches real-time flight options using AviationStack MCP, direct APIs, and Tavily MCP web verification."""
    query = state["user_query"]
    user_location = state.get("user_location")

    flight_data = ""
    mcp_success = False

    # 1. Attempt to query flight schedules via AviationStack MCP
    try:
        success, mcp_results = sync_flight_mcp_search(
            query=query,
            origin=user_location,
            limit=5
        )
        if success and mcp_results:
            flight_data = mcp_results
            mcp_success = True
    except Exception as e:
        print(f"[!] AviationStack MCP query failed: {e}")

    # 2. If MCP has no live matches or encountered rate limits, fall back to direct search_flights
    if not mcp_success or not flight_data:
        flight_data = search_flights.invoke({
            "query": query,
            "origin": user_location
        })

    # 3. Enrich with real-time Tavily MCP web search for pricing, airlines & schedules
    if "Radar Tracker Status" in flight_data or "No active" in flight_data or "No live" in flight_data or not mcp_success:
        try:
            web_insights = sync_tavily_mcp_search(f"flights from {user_location or ''} for {query} airlines schedule booking price")
            if web_insights and "temporarily unavailable" not in web_insights:
                flight_data += f"\n\n### Web-Verified Route & Carrier Insights:\n{web_insights}"
        except Exception:
            pass

    return {
        "flight_results": flight_data,
        "messages": [AIMessage(content="flight results fetched")],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


def hotel_agent(state: TravelState):
    """Searches top-rated hotels using Tavily MCP search."""
    query = f"Best hotels for {state['user_query']}"
    try:
        hotel_result = sync_tavily_mcp_search(query)
    except Exception as e:
        hotel_result = f"Could not retrieve hotel data: {e}"
    return {
        "hotel_results": hotel_result or "No hotels found.",
        "messages": [AIMessage(content="hotel results fetched")],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


def itinerary_agent(state: TravelState):
    """Generates a day-by-day practical travel itinerary."""
    prompt = get_itinerary_prompt(
        user_query=state["user_query"],
        flight_results=state["flight_results"],
        hotel_results=state["hotel_results"],
        user_location=state.get("user_location")
    )

    response = llm.invoke([
        SystemMessage(content=ITINERARY_SYSTEM_PROMPT),
        HumanMessage(content=prompt),
    ])

    return {
        "itinerary": response.content,
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


def final_agent(state: TravelState):
    """Synthesizes all details into a formatted travel recommendation."""
    final_prompt = get_final_prompt(
        user_query=state["user_query"],
        flight_results=state["flight_results"],
        hotel_results=state["hotel_results"],
        itinerary=state["itinerary"],
        user_location=state.get("user_location")
    )

    response = llm.invoke([
        SystemMessage(content=FINAL_SYSTEM_PROMPT),
        HumanMessage(content=final_prompt),
    ])

    return {
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }
