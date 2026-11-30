"""Tests for the combined `all` search (sources faked)."""

import datetime as dt
import sqlite3
from unittest.mock import patch

import pytest

from germany_jobs_mcp.models import SearchResult, SourceFailure
from germany_jobs_mcp.sources import combined
from germany_jobs_mcp.sources.common import build_job

TODAY = dt.date.today()


def job(source, key="1", title="Python Developer", company="Acme GmbH", location="Munich", posted=TODAY):
    return build_job(
        id=f"{source}:acme:{key}",
        title=title,
        company=company,
        location=location,
        posted=posted,
        date_origin="company" if source == "boards" else "aggregator",
        source=source,
        url=f"https://example.org/{source}/{key}",
        description="Build things.",
    )


@pytest.fixture(autouse=True)
def no_tracker(monkeypatch):
    monkeypatch.delenv("GERMAN_JOBS_TRACKER_DB", raising=False)
    combined._englishjobs_seen.clear()


def run(boards=(), arbeitnow=(), englishjobs=(), **kw):
    def result(value):
        if isinstance(value, Exception):
            return {"side_effect": value}
        return {"return_value": SearchResult(jobs=list(value), fetched_count=len(value), dropped={"date": 1})}

    with (
        patch.object(combined.boards, "search", **result(boards)),
        patch.object(combined.arbeitnow, "search", **result(arbeitnow)),
        patch.object(combined.englishjobs, "search", **result(englishjobs)),
    ):
        return combined.search("python", **kw)


def test_duplicate_keeps_the_boards_copy_and_lists_the_other_links():
    result = run(
        boards=[job("boards", location="Munich; Germany")],
        arbeitnow=[job("arbeitnow", title="Python Developer (m/f/d)", company="ACME", location="München")],
        englishjobs=[job("englishjobs", location="Munich")],
    )
    (only,) = result.jobs
    assert only.source == "boards"
    assert [o["source"] for o in only.also_on] == ["arbeitnow", "englishjobs"]
    assert only.also_on[0]["url"] == "https://example.org/arbeitnow/1"
    assert result.dropped == {"date": 3, "duplicate": 2}
    assert result.fetched_count == 3


def test_same_title_in_two_cities_stays_two_jobs():
    result = run(boards=[job("boards", location="Berlin")], arbeitnow=[job("arbeitnow", location="Hamburg")])
    assert len(result.jobs) == 2


def test_two_openings_from_one_source_are_both_kept():
    assert len(run(boards=[job("boards", "1"), job("boards", "2")]).jobs) == 2


def test_unknown_place_is_not_merged():
    result = run(boards=[job("boards", location="")], arbeitnow=[job("arbeitnow", location="")])
    assert len(result.jobs) == 2


def test_newest_first_and_limit():
    old = job("boards", "old", title="Tester", posted=TODAY - dt.timedelta(days=3))
    result = run(boards=[old], arbeitnow=[job("arbeitnow", "new")], limit=1)
    assert [j.id for j in result.jobs] == ["arbeitnow:acme:new"]


def test_one_source_down_does_not_fail_the_search():
    result = run(boards=RuntimeError("boom"), arbeitnow=[job("arbeitnow")])
    assert len(result.jobs) == 1
    assert result.failures == [SourceFailure("boards", "RuntimeError('boom')")]


def test_without_tracker_nothing_is_marked_or_read():
    with patch.object(combined.tracker, "applications", side_effect=AssertionError("read")):
        result = run(boards=[job("boards")])
    assert result.jobs[0].applied is None
    assert result.failures == []


def make_db(path, url, role="Python Developer"):
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "create table jobs(id integer, company text, role text, job_url text, applied_date text, status text)"
        )
        connection.execute("insert into jobs values (1, 'Acme', ?, ?, '2026-11-01', 'rejected')", (role, url))
    connection.close()


@pytest.mark.parametrize(
    "url,role",
    [("https://example.org/arbeitnow/1", "Something else"), (None, "Python Developer (m/w/d)")],
)
def test_applied_jobs_are_marked_not_dropped(tmp_path, monkeypatch, url, role):
    make_db(tmp_path / "jobs.db", url, role)
    monkeypatch.setenv("GERMAN_JOBS_TRACKER_DB", str(tmp_path / "jobs.db"))
    result = run(boards=[job("boards")], arbeitnow=[job("arbeitnow")])
    assert result.jobs[0].applied == {"status": "rejected", "applied_date": "2026-11-01"}


def test_same_company_other_role_is_not_marked(tmp_path, monkeypatch):
    make_db(tmp_path / "jobs.db", None, "Sales Manager")
    monkeypatch.setenv("GERMAN_JOBS_TRACKER_DB", str(tmp_path / "jobs.db"))
    assert run(boards=[job("boards")]).jobs[0].applied is None


def test_broken_tracker_is_reported_and_search_still_works(tmp_path, monkeypatch):
    (tmp_path / "jobs.db").write_text("not a database")
    monkeypatch.setenv("GERMAN_JOBS_TRACKER_DB", str(tmp_path / "jobs.db"))
    result = run(boards=[job("boards")])
    assert len(result.jobs) == 1
    assert result.failures[0].source == "tracker"


def test_get_job_routes_by_source():
    with patch.object(combined.boards, "get_job", return_value={"from": "boards"}):
        assert combined.get_job("boards:acme:1") == {"from": "boards"}
    with patch.object(combined.arbeitnow, "get_job", return_value={"from": "arbeitnow"}):
        assert combined.get_job("arbeitnow:acme:1") == {"from": "arbeitnow"}


def test_get_job_for_englishjobs_returns_the_search_data():
    run(englishjobs=[job("englishjobs")])
    found = combined.get_job("englishjobs:acme:1")
    assert found["title"] == "Python Developer"
    assert "unavailable" in found["description"]


@pytest.mark.parametrize("bad", ["englishjobs:acme:404", "tracker:acme:1", "https://example.org", ""])
def test_get_job_unknown(bad):
    with pytest.raises(ValueError):
        combined.get_job(bad)


@pytest.mark.parametrize("source", ["boards", "arbeitnow"])
def test_german_rejection_from_full_text_also_removes_the_englishjobs_copy(source):
    def search(*args, german_rejects):
        german_rejects.append(job(source))
        return SearchResult(dropped={"english_only": 1})

    other = "arbeitnow" if source == "boards" else "boards"
    snippets = [job("englishjobs", "1"), job("englishjobs", "2", location="Hamburg")]
    with (
        patch.object(getattr(combined, source), "search", side_effect=search),
        patch.object(getattr(combined, other), "search", return_value=SearchResult()),
        patch.object(combined.englishjobs, "search", return_value=SearchResult(jobs=snippets)),
    ):
        result = combined.search("python")
    assert [j.id for j in result.jobs] == ["englishjobs:acme:2"]
    assert result.dropped == {"english_only": 2}
