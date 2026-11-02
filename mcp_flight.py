import os
import json
import shutil
import certifi
import asyncio
import concurrent.futures
from urllib.parse import urlparse
from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

# SSL certificate configuration
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
load_dotenv()

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
AVIATION_STACK_API_KEY = os.getenv("AVIATION_STACK_API_KEY")

# Configure available MCP servers dynamically
_mcp_servers = {
    "tavily": {
        "transport": "streamable_http",
        "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}",
    }
}

# Attach stdio AviationStack MCP server if uvx is available in system PATH
if shutil.which("uvx"):
    _mcp_servers["aviationstack"] = {
        "transport": "stdio",
        "command": "uvx",
        "args": ["aviationstack-mcp"],
        "env": {
            "AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY or "",
            "AVIATIONSTACK_API_KEY": AVIATION_STACK_API_KEY or "",
        },
    }

client = MultiServerMCPClient(_mcp_servers)

_cached_tools = None


async def get_all_tools():
    """Fetches and caches tools from all connected MCP servers."""
    global _cached_tools
    if _cached_tools is None:
        try:
            _cached_tools = await client.get_tools()
        except Exception as e:
            print(f"[!] Error fetching MCP tools: {e}")
            return []
    return _cached_tools


async def get_tool_by_name(tool_name: str):
    """Finds a specific MCP tool by exact name or case-insensitive match."""
    tools = await get_all_tools()
    for t in tools:
        if t.name.strip().lower() == tool_name.strip().lower():
            return t
    return None


def _extract_text_from_mcp_result(raw_result) -> str:
    """Extracts raw text string from various MCP return structures."""
    if isinstance(raw_result, str):
        return raw_result
    if isinstance(raw_result, dict):
        return raw_result.get("text", "") or json.dumps(raw_result)
    if isinstance(raw_result, list):
        parts = []
        for item in raw_result:
            if isinstance(item, dict):
                parts.append(item.get("text", str(item)))
            elif hasattr(item, "text"):
                parts.append(getattr(item, "text", ""))
            else:
                parts.append(str(item))
        return " ".join(parts)
    if hasattr(raw_result, "text"):
        return getattr(raw_result, "text", "")
    return str(raw_result)


def format_mcp_search_results(raw_content) -> str:
    """Parses raw Tavily MCP JSON or content blocks into clean, structured Markdown."""
    text = _extract_text_from_mcp_result(raw_content)
    try:
        data = json.loads(text)
        results = data.get("results", [])
        if not results:
            return text

        formatted = []
        for i, item in enumerate(results, 1):
            title = item.get("title", "Hotel & Travel Recommendation").strip()
            url = item.get("url", "").strip()
            content = item.get("content", "").strip().replace("\n", " ")
            if len(content) > 300:
                content = content[:300].rsplit(" ", 1)[0] + "..."

            domain = urlparse(url).netloc.replace("www.", "") if url else "link"
            link_md = f"[{domain}]({url})" if url else "N/A"
            title_md = f"[{title}]({url})" if url else title

            formatted.append(
                f"{i}. **{title_md}**\n"
                f"   - **Highlights & Pricing:** {content}\n"
                f"   - **Verified Source:** {link_md}"
            )

        return "\n\n".join(formatted)

    except (json.JSONDecodeError, TypeError, KeyError):
        return text


def format_flight_schedule_results(raw_content, dep_iata: str, arr_iata: str = "") -> tuple[bool, str]:
    """Parses AviationStack MCP schedule JSON into structured Markdown.
    
    Returns:
        (has_flights: bool, formatted_markdown: str)
    """
    text = _extract_text_from_mcp_result(raw_content)
    google_flights_url = f"https://www.google.com/travel/flights?q=Flights%20from%20{dep_iata}%20to%20{arr_iata or ''}"
    skyscanner_url = f"https://www.skyscanner.com/transport/flights/{dep_iata.lower()}/{arr_iata.lower() if arr_iata else ''}/"

    validation_footer = (
        f"\n\n**Real-Time Validation & Live Booking Links:**\n"
        f"- [Verify Live Flights on Google Flights]({google_flights_url})\n"
        f"- [Compare Real-Time Fares on Skyscanner]({skyscanner_url})\n"
        f"*(Travelers must validate exact seat availability, baggage allowance, and live prices via the official links above as airfares fluctuate continuously.)*"
    )

    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            return False, text + validation_footer

        if not data.get("ok", True):
            error_msg = data.get("error", "Flight schedule data temporarily unavailable.")
            return False, f"**AviationStack MCP Note:** {error_msg}{validation_footer}"

        flights = data.get("data", [])
        if not flights:
            return False, f"No live flights found in schedule for {dep_iata}.{validation_footer}"

        # If arrival IATA is known, filter or prioritize matching destination
        matching_flights = []
        if arr_iata:
            for f in flights:
                dest = (f.get("arrival_airport_code") or f.get("arrival_iata") or "").upper()
                if dest == arr_iata.upper():
                    matching_flights.append(f)

        display_flights = matching_flights if matching_flights else flights[:5]

        output = [f"### Live Flight Schedule (via AviationStack MCP): {dep_iata} -> {arr_iata or 'Departures'}\n"]
        for i, f in enumerate(display_flights, 1):
            airline = f.get("airline") or "Commercial Airline"
            flight_num = f.get("flight_number") or f.get("flight_iata") or "N/A"
            dep_time = f.get("departure_scheduled_time") or f.get("departure_estimated_time") or "Scheduled"
            arr_airport = f.get("arrival_airport_code") or f.get("arrival_iata") or arr_iata or "Destination"
            arr_time = f.get("arrival_scheduled_time") or f.get("arrival_estimated_time") or "Scheduled"
            terminal = f.get("departure_terminal")
            gate = f.get("departure_gate")
            delay = f.get("departure_delay")

            term_gate = []
            if terminal:
                term_gate.append(f"Terminal {terminal}")
            if gate:
                term_gate.append(f"Gate {gate}")
            term_str = f" ({', '.join(term_gate)})" if term_gate else ""

            delay_str = f" | Delay: {delay}m" if delay and str(delay) != "0" else " | On-Time"

            output.append(
                f"{i}. **{airline} ({flight_num})**{delay_str}\n"
                f"   - **Departure:** {dep_time} from `{dep_iata}`{term_str}\n"
                f"   - **Arrival:** {arr_time} at `{arr_airport}`"
            )

        output.append(validation_footer)
        return True, "\n".join(output)

    except (json.JSONDecodeError, TypeError, KeyError):
        return False, text + validation_footer


async def tavily_mcp_search(query: str) -> str:
    """Executes web search via Tavily MCP server and returns beautifully formatted Markdown."""
    try:
        tool = await get_tool_by_name("tavily_search")
        if not tool:
            return "Tavily search tool not found on MCP server."

        raw_result = await tool.ainvoke({"query": query})
        return format_mcp_search_results(raw_result)
    except Exception as e:
        print(f"[!] MCP Tavily search error: {e}")
        return f"Hotel/Search insights temporarily unavailable via MCP ({str(e)})."


async def aviation_mcp_call(tool_name: str, tool_args: dict = None):
    """Executes an Aviationstack tool via stdio MCP server."""
    tool = await get_tool_by_name(tool_name)
    if not tool:
        raise ValueError(f"Tool '{tool_name}' not found on MCP servers.")
    return await tool.ainvoke(tool_args or {})


async def flight_mcp_search(
    query: str = "",
    origin: str = None,
    destination: str = None,
    date: str = None,
    limit: int = 5
) -> tuple[bool, str]:
    """Queries Aviationstack MCP server for flights based on natural language or airport codes.
    
    Returns:
        (success: bool, result_text: str)
    """
    from app.agent.tools.flight_tool import (
        extract_locations_from_query,
        resolve_airport_code,
        DEFAULT_ORIGIN
    )

    extracted_orig, extracted_dest, extracted_date = extract_locations_from_query(query or "")
    eff_origin = extracted_orig or origin or DEFAULT_ORIGIN
    eff_dest = extracted_dest or destination or query or ""
    eff_date = date or extracted_date

    dep_iata = resolve_airport_code(eff_origin) or "DAC"
    arr_iata = resolve_airport_code(eff_dest) or ""

    try:
        schedule_tool = await get_tool_by_name("flight_arrival_departure_schedule")
        if not schedule_tool:
            return False, "Aviationstack schedule tool not loaded."

        raw_res = await schedule_tool.ainvoke({
            "airport_iata_code": dep_iata,
            "schedule_type": "departure",
            "number_of_flights": limit
        })

        return format_flight_schedule_results(raw_res, dep_iata=dep_iata, arr_iata=arr_iata)

    except Exception as e:
        print(f"[!] Aviationstack MCP error: {e}")
        return False, f"Aviationstack MCP search failed: {e}"


def _run_async_safely(coro):
    """Executes a coroutine safely across sync LangGraph nodes, FastAPI workers, or CLI threads."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()
    else:
        return asyncio.run(coro)


def sync_tavily_mcp_search(query: str) -> str:
    """Safe synchronous wrapper for Tavily MCP search."""
    return _run_async_safely(tavily_mcp_search(query))


def sync_aviation_mcp_call(tool_name: str, tool_args: dict = None):
    """Safe synchronous wrapper for arbitrary Aviationstack MCP tool calls."""
    return _run_async_safely(aviation_mcp_call(tool_name, tool_args))


def sync_flight_mcp_search(
    query: str = "",
    origin: str = None,
    destination: str = None,
    date: str = None,
    limit: int = 5
) -> tuple[bool, str]:
    """Safe synchronous wrapper for Aviationstack flight MCP search."""
    return _run_async_safely(flight_mcp_search(
        query=query,
        origin=origin,
        destination=destination,
        date=date,
        limit=limit
    ))
