"""End-to-end through the MCP protocol, with the sources faked."""

from types import SimpleNamespace
from unittest.mock import patch

import anyio
import pytest
from mcp import Client

from germany_jobs_mcp.models import SearchResult, SourceFailure
from germany_jobs_mcp.servers import build
from germany_jobs_mcp.sources import tracker

PUBLIC = [f"germany_jobs_mcp.sources.{name}.search" for name in ("boards", "arbeitnow", "englishjobs")]


def call(server, tool, args):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, args)

    return anyio.run(run)


def tools_of(server):
    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return anyio.run(run)


def test_search_tools_over_mcp(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    tools = tools_of(build())
    assert {t.name for t in tools} == {"search_jobs", "get_job"}
    assert all("untrusted" in t.description for t in tools)
    assert call(build(), "search_jobs", {"days": 999}).is_error


def test_tracker_tools_only_with_a_tracker(monkeypatch, tmp_path):
    monkeypatch.setenv(tracker.ENV, str(tmp_path / "jobs.db"))
    assert {t.name for t in tools_of(build())} == {"search_jobs", "get_job", "check_applied", "list_applications"}


def test_sources_selects_what_is_searched(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    fake = SearchResult(failures=[SourceFailure("arbeitnow", "boom")])
    with patch(PUBLIC[0]) as boards, patch(PUBLIC[1], return_value=fake), patch(PUBLIC[2]) as english:
        result = call(build(), "search_jobs", {"sources": ["arbeitnow"]}).structured_content
    assert result["sources_checked"] == ["arbeitnow"]
    assert result["failures"][0]["reason"] == "boom"
    boards.assert_not_called()
    english.assert_not_called()


def test_unknown_source_is_an_error():
    assert call(build(), "search_jobs", {"sources": ["nosuchsite"]}).is_error


def test_extra_source_is_searched_and_serves_get_job(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    extra = SimpleNamespace(search=lambda *a: SearchResult(fetched_count=3), get_job=lambda i: {"id": i})
    with (
        patch(PUBLIC[0], return_value=SearchResult()),
        patch(PUBLIC[1], return_value=SearchResult()),
        patch(PUBLIC[2], return_value=SearchResult()),
    ):
        server = build({"private": extra})
        result = call(server, "search_jobs", {}).structured_content
    assert result["sources_checked"] == ["boards", "arbeitnow", "private", "englishjobs"]
    assert result["fetched_count"] == 3
    assert call(server, "get_job", {"job_id": "private:x"}).structured_content == {"id": "private:x"}


def test_search_reports_board_progress(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    steps = []

    async def progress(done, total, message):
        steps.append((done, total, message))

    async def run():
        async with Client(build()) as client:
            return await client.call_tool("search_jobs", {"sources": ["boards"]}, progress_callback=progress)

    acme = {"name": "Acme", "ats": "ashby", "slug": "acme"}
    with (
        patch("germany_jobs_mcp.sources.boards.load_companies", return_value=[acme]),
        patch("germany_jobs_mcp.sources.boards.fetch_board", return_value=[]),
    ):
        assert not anyio.run(run).is_error
    assert steps == [(1, 1, "Acme")]


@pytest.mark.parametrize(("setting", "calls"), [(None, 1), ("0", 0)])
def test_warm_up_starts_with_the_server_unless_switched_off(monkeypatch, setting, calls):
    if setting is None:
        monkeypatch.delenv("GERMAN_JOBS_WARMUP", raising=False)
    with patch("germany_jobs_mcp.sources.boards.warm_up") as warm_up:
        tools_of(build())
    assert warm_up.call_count == calls
