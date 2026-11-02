import os
import json
import certifi
from urllib.parse import urlparse
from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

# SSL certificate configuration
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

load_dotenv()
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

# 1. Initialize MCP Client
client = MultiServerMCPClient(
    {
        "tavily": {
            "transport": "streamable_http",
            "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}",
        },
    }
)


def format_mcp_search_results(raw_content) -> str:
    """Parses raw Tavily MCP JSON or content blocks into clean, structured Markdown."""
    text = ""
    # 1. Extract raw text from various MCP result structures
    if isinstance(raw_content, dict):
        text = raw_content.get("text", "") or str(raw_content)
    elif isinstance(raw_content, list):
        if raw_content and isinstance(raw_content[0], dict):
            text = raw_content[0].get("text", "")
        else:
            text = " ".join([getattr(b, "text", str(b)) for b in raw_content])
    elif hasattr(raw_content, "text"):
        text = getattr(raw_content, "text", "")
    elif isinstance(raw_content, str):
        text = raw_content

    # 2. Parse JSON payload from Tavily MCP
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


async def get_tavily_tool():
    """Dynamically finds the search tool from the Tavily MCP server."""
    tools = await client.get_tools()
    if not tools:
        return None
    return next((t for t in tools if "search" in t.name.lower()), tools[0])


async def tavily_mcp_search(query: str) -> str:
    """Executes search via Tavily MCP server and returns beautifully formatted Markdown."""
    try:
        tool = await get_tavily_tool()
        if not tool:
            return "No search tool found on MCP server."

        raw_result = await tool.ainvoke({"query": query})

        # Extract content block from tool response
        if isinstance(raw_result, tuple):
            content = raw_result[0]
        else:
            content = raw_result

        # Format JSON into clean structured Markdown
        return format_mcp_search_results(content)

    except Exception as e:
        print(f"[!] MCP Tavily search error: {e}")
        return f"Hotel/Search insights temporarily unavailable via MCP ({str(e)})."


def sync_tavily_mcp_search(query: str) -> str:
    """Safe synchronous wrapper for LangGraph nodes and FastAPI threads."""
    import concurrent.futures
    import asyncio

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, tavily_mcp_search(query)).result()
    else:
        return asyncio.run(tavily_mcp_search(query))
