"""Tests for the read-only application tracker (synthetic database)."""

import sqlite3

import pytest

from germany_jobs_mcp.sources import tracker

SECRET = "private note"


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "my jobs #1.db"
    with sqlite3.connect(path) as c:
        c.execute(
            "create table jobs(id integer primary key, company text, role text, job_url text, applied_date text,"
            " status text, notes text)"
        )
        c.executemany(
            "insert into jobs(company, role, job_url, applied_date, status, notes) values (?,?,?,?,?,?)",
            [
                (
                    "Acme GmbH",
                    "Python Developer (m/f/d)",
                    "https://example.org/jobs/1",
                    "2026-11-01",
                    "applied",
                    SECRET,
                ),
                ("Globex AG", "Prüfingenieur", None, "2026-10-01", "rejected", SECRET),
            ],
        )
    c.close()
    monkeypatch.setenv("GERMAN_JOBS_TRACKER_DB", str(path))
    return path


def test_match_by_url(db):
    result = tracker.check_applied("Someone else", url="https://example.org/jobs/1/")
    assert result["applied"] is True
    assert result["matches"][0]["matched_by"] == "url"


def test_match_by_company_and_title(db):
    result = tracker.check_applied("ACME", title="Python Developer")
    assert result["applied"] is True
    assert result["matches"][0]["status"] == "applied"


def test_company_alone_is_not_applied(db):
    result = tracker.check_applied("Acme", title="Sales Manager")
    assert result["applied"] is False
    assert [a["role"] for a in result["same_company"]] == ["Python Developer (m/f/d)"]


def test_unknown_company(db):
    assert tracker.check_applied("Initech") == {"applied": False, "matches": [], "same_company": []}


def test_blank_company_matches_nothing(db):
    assert tracker.check_applied("")["same_company"] == []


def test_list_and_filters(db):
    assert len(tracker.list_applications()["applications"]) == 2
    assert [a["company"] for a in tracker.list_applications(status="REJECTED")["applications"]] == ["Globex AG"]
    assert [a["company"] for a in tracker.list_applications(since="2026-10-15")["applications"]] == ["Acme GmbH"]
    limited = tracker.list_applications(limit=1)
    assert len(limited["applications"]) == 1
    assert limited["total"] == 2


def test_bad_since(db):
    with pytest.raises(ValueError):
        tracker.list_applications(since="last week")


def test_injection_is_only_text(db):
    assert tracker.list_applications(status="x' or '1'='1")["applications"] == []


def test_notes_never_returned(db):
    assert SECRET not in str(tracker.list_applications()) + str(tracker.check_applied("Acme"))


def test_database_cannot_be_written(db):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        with tracker.connect() as c:
            c.execute("delete from jobs")


@pytest.mark.parametrize("value", [None, "", "/nonexistent/jobs.db"])
def test_missing_database_is_a_clear_error(monkeypatch, tmp_path, value):
    if value is None:
        monkeypatch.delenv("GERMAN_JOBS_TRACKER_DB", raising=False)
    else:
        monkeypatch.setenv("GERMAN_JOBS_TRACKER_DB", value)
    with pytest.raises(tracker.TrackerError, match="GERMAN_JOBS_TRACKER_DB"):
        tracker.list_applications()


@pytest.mark.parametrize("asked", ["Acme", "Acme Tools Software GmbH"])
def test_a_company_name_that_starts_the_same_is_listed_not_counted(db, asked):
    with sqlite3.connect(db) as c:
        c.execute("insert into jobs(company, role) values ('Acme Tools GmbH', 'Python Developer')")
    c.close()
    result = tracker.check_applied(asked, "Python Developer")
    assert "Acme Tools GmbH" in [row["company"] for row in result["same_company"]]
    assert "Acme Tools GmbH" not in [row["company"] for row in result["matches"]]


@pytest.mark.parametrize("asked", ["Acm", "Tools"])
def test_part_of_a_word_or_a_later_word_is_not_the_company(db, asked):
    assert tracker.check_applied(asked)["same_company"] == []
