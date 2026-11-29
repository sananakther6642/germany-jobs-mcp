"""End-to-end through the MCP protocol, with the source faked."""

from unittest.mock import patch

import anyio
import pytest
from mcp import Client

from germany_jobs_mcp.models import SearchResult, SourceFailure
from germany_jobs_mcp.servers import SERVERS, build_arbeitnow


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


@pytest.mark.parametrize(
    "name,tools",
    [
        ("arbeitnow", {"search_jobs", "get_job"}),
        ("boards", {"search_jobs", "get_job"}),
        ("englishjobs", {"search_jobs"}),
        ("tracker", {"check_applied", "list_applications"}),
        ("all", {"search_jobs", "get_job"}),
    ],
)
def test_each_server_lists_its_tools(name, tools):
    async def run():
        async with Client(SERVERS[name]()) as client:
            return await client.list_tools()

    assert {t.name for t in anyio.run(run).tools} == tools
