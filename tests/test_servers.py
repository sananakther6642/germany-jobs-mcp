"""End-to-end through the MCP protocol, with the source faked."""

from unittest.mock import patch

import anyio
from mcp import Client

from germany_jobs_mcp.models import SearchResult, SourceFailure
from germany_jobs_mcp.servers import build_arbeitnow


def test_arbeitnow_tools_over_mcp():
    fake = SearchResult(failures=[SourceFailure("arbeitnow", "boom")])

    async def run():
        async with Client(build_arbeitnow()) as client:
            tools = await client.list_tools()
            ok = await client.call_tool("search_jobs", {"query": "python"})
            bad = await client.call_tool("search_jobs", {"days": 999})
            return tools, ok, bad

    with patch("germany_jobs_mcp.sources.arbeitnow.search", return_value=fake):
        tools, ok, bad = anyio.run(run)
    assert {t.name for t in tools.tools} == {"search_jobs", "get_job"}
    assert all("untrusted" in t.description for t in tools.tools)
    assert ok.structured_content["failures"][0]["reason"] == "boom"
    assert bad.is_error
