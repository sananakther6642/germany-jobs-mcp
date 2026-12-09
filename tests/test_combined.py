"""Tests for the combined `all` search (sources faked)."""

import datetime as dt
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from germany_jobs_mcp.dedupe import same_title
from germany_jobs_mcp.http import HttpError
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


def test_a_town_listed_on_the_copy_counts_for_the_duplicate_check():
    copy = job("englishjobs", location="Hochreit")
    copy.also_in = ["Munich"]
    (only,) = run(boards=[job("boards", location="Munich")], englishjobs=[copy]).jobs
    assert only.source == "boards"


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
    with patch.object(combined.discover, "find", return_value={"found": False}):
        found = combined.get_job("englishjobs:acme:1")
    assert found["title"] == "Python Developer"
    assert "Open the url" in found["description"]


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


def englishjobs_result():
    (listed,) = run(englishjobs=[job("englishjobs", title="Python Developer (m/f/d)")]).jobs
    return listed.id


def board_ad(title="Python Developer", location="München", text="Fluent German is required."):
    url = "https://jobs.ashbyhq.com/acme/7"
    return {"key": "7", "title": title, "location": location, "posted": TODAY, "url": url, "description": text}


FOUND = {"found": True, "company": {"name": "Acme GmbH", "ats": "ashby", "slug": "acme"}}


def test_get_job_takes_the_full_ad_from_the_company_board():
    job_id = englishjobs_result()
    with (
        patch.object(combined.discover, "find", return_value=FOUND) as find,
        patch.object(combined.boards, "fetch_board", return_value=[board_ad("Recruiter"), board_ad()]),
    ):
        found = combined.get_job(job_id)
    find.assert_called_once_with("Acme GmbH")
    assert found["description"] == "Fluent German is required."
    assert found["full_text_from"] == "https://jobs.ashbyhq.com/acme/7"
    assert found["german_required"] is True  # judged on the full text, not the snippet
    assert (found["id"], found["url"]) == (job_id, "https://example.org/englishjobs/1")


@pytest.mark.parametrize("other", [board_ad(location="Hamburg"), board_ad("Sales Manager")])
def test_another_ad_on_the_board_is_not_passed_off_as_this_one(other):
    job_id = englishjobs_result()
    with (
        patch.object(combined.discover, "find", return_value=FOUND),
        patch.object(combined.boards, "fetch_board", return_value=[other]),
    ):
        found = combined.get_job(job_id)
    assert "full_text_from" not in found and "Open the url" in found["description"]


def test_a_failing_board_still_returns_the_search_data():
    job_id = englishjobs_result()
    with patch.object(combined.discover, "find", side_effect=HttpError("HTTP 500", status=500)):
        assert "Open the url" in combined.get_job(job_id)["description"]


def test_englishjobs_ids_are_kept_on_disk_for_14_days():
    job_id = englishjobs_result()
    old = (TODAY - dt.timedelta(days=15)).isoformat()
    data = json.loads(combined._store().read_text())
    assert data[job_id]["day"] == TODAY.isoformat()
    data[job_id]["day"] = old
    combined._store().write_text(json.dumps(data))
    with pytest.raises(ValueError):
        combined.get_job(job_id)


@pytest.mark.parametrize(
    ("listed", "on_board"),
    [
        ("Software Engineer (Backend)", "Software Engineer (Frontend)"),
        ("Machine Learning Engineer", "Machine Learning Engineer Intern"),
        ("Data Engineer", "Data Engineer II"),
    ],
)
def test_a_merely_similar_title_is_not_passed_off_as_this_ad(listed, on_board):
    (found,) = run(englishjobs=[job("englishjobs", title=listed)]).jobs
    with (
        patch.object(combined.discover, "find", return_value=FOUND),
        patch.object(combined.boards, "fetch_board", return_value=[board_ad(on_board)]),
    ):
        assert "full_text_from" not in combined.get_job(found.id)


def test_stored_ads_survive_searches_that_run_at_the_same_time():
    def keep(start):
        for i in range(start, start + 20):
            combined._remember([job("englishjobs", str(i))])

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(keep, range(0, 80, 20)))
    assert len(combined._stored()) == 80


@pytest.mark.parametrize(
    "marked",
    [
        "Software Engineer (gn*)",
        "Software Engineer (f/m/div)",
        "Software Engineer - all genders",
        "Software Engineer:in",
    ],
)
def test_same_title_ignores_other_gender_markers(marked):
    assert same_title(marked, "Software Engineer")


def test_same_title_still_tells_roles_apart():
    assert not same_title("Software Engineer Intern", "Software Engineer")
