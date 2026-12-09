"""End-to-end through the MCP protocol, with the sources faked."""

import json
import time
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
    assert {t.name for t in tools} == {"search_jobs", "get_job", "find_company"}
    assert all("untrusted" in t.description for t in tools)
    assert call(build(), "search_jobs", {"days": 999}).is_error


@pytest.mark.parametrize(
    ("tool", "args", "message"),
    [
        ("get_job", {"job_id": "nonsense:123"}, "unknown job id"),
        ("find_company", {}, "give a company name"),
        ("list_applications", {}, "does not point to a file"),
    ],
)
def test_tool_errors_say_what_is_wrong(monkeypatch, tmp_path, tool, args, message):
    monkeypatch.setenv(tracker.ENV, str(tmp_path / "missing.db"))
    result = call(build(), tool, args)
    assert result.is_error
    assert message in result.content[0].text


def test_tracker_tools_only_with_a_tracker(monkeypatch, tmp_path):
    monkeypatch.setenv(tracker.ENV, str(tmp_path / "jobs.db"))
    assert {t.name for t in tools_of(build())} == {
        "search_jobs",
        "get_job",
        "find_company",
        "check_applied",
        "list_applications",
    }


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


def ask(server, method, *args):
    async def run():
        async with Client(server) as client:
            return await getattr(client, method)(*args)

    return anyio.run(run)


def read(uri):
    return ask(build(), "read_resource", uri).contents[0].text


def test_resources_and_prompt_are_listed():
    resources = {str(r.uri) for r in ask(build(), "list_resources").resources}
    assert resources == {"germany-jobs://companies", "germany-jobs://profile"}
    assert [p.name for p in ask(build(), "list_prompts").prompts] == ["daily_search"]


def test_companies_resource_lists_the_searched_boards(monkeypatch, tmp_path):
    own = tmp_path / "companies.toml"
    own.write_text('only = true\n[[company]]\nname = "Acme"\nats = "ashby"\nslug = "acme"\n')
    monkeypatch.setenv("GERMAN_JOBS_COMPANIES", str(own))
    assert json.loads(read("germany-jobs://companies")) == [{"name": "Acme", "ats": "ashby", "slug": "acme"}]


def test_profile_resource_shows_the_users_file(monkeypatch, tmp_path):
    monkeypatch.delenv("GERMAN_JOBS_PROFILE", raising=False)
    assert "GERMAN_JOBS_PROFILE" in read("germany-jobs://profile")
    profile = tmp_path / "profile.toml"
    profile.write_text('skills = ["python"]\n')
    monkeypatch.setenv("GERMAN_JOBS_PROFILE", str(profile))
    assert read("germany-jobs://profile") == 'skills = ["python"]\n'
    monkeypatch.setenv("GERMAN_JOBS_PROFILE", str(tmp_path / "missing.toml"))
    assert "cannot read" in read("germany-jobs://profile")


@pytest.mark.parametrize("with_tracker", [False, True])
def test_daily_search_prompt(monkeypatch, tmp_path, with_tracker):
    monkeypatch.delenv(tracker.ENV, raising=False)
    if with_tracker:
        monkeypatch.setenv(tracker.ENV, str(tmp_path / "jobs.db"))
    args = {"roles": "python OR test engineer", "city": "Munich"}
    text = ask(build(), "get_prompt", "daily_search", args).messages[0].content.text
    assert 'query="python OR test engineer"' in text
    assert 'location="Munich"' in text
    assert "new_only=true" in text
    assert ("check_applied" in text) is with_tracker


def test_search_jobs_passes_sort_on(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    with patch("germany_jobs_mcp.sources.combined.search", return_value=SearchResult()) as search:
        assert not call(build(), "search_jobs", {"sort": "fit"}).is_error
    assert search.call_args.kwargs["sort"] == "fit"
    assert call(build(), "search_jobs", {"sort": "cheapest"}).is_error


@pytest.mark.parametrize("profile", [None, "p.toml"])
def test_daily_search_sorts_by_fit_only_with_a_profile(monkeypatch, profile):
    if profile:
        monkeypatch.setenv("GERMAN_JOBS_PROFILE", profile)
    text = ask(build(), "get_prompt", "daily_search", {"roles": "python"}).messages[0].content.text
    assert ('sort="fit"' in text) is bool(profile)


def test_a_cancelled_search_stops_reading_boards(monkeypatch):
    monkeypatch.delenv(tracker.ENV, raising=False)
    read = []

    def fetch_board(company):
        time.sleep(0.1)
        read.append(company["slug"])
        return []

    async def run():
        async with Client(build()) as client:
            with anyio.CancelScope() as scope:

                async def progress(*step):
                    scope.cancel()

                await client.call_tool("search_jobs", {"sources": ["boards"]}, progress_callback=progress)
            await anyio.sleep(0.8)

    companies = [{"name": f"C{i}", "ats": "ashby", "slug": f"c{i}"} for i in range(6)]
    with (
        patch("germany_jobs_mcp.sources.boards.load_companies", return_value=companies),
        patch("germany_jobs_mcp.sources.boards.fetch_board", fetch_board),
    ):
        anyio.run(run)
    assert len(read) < 6
