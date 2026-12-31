"""Bugs found by reading the code before 1.0.2, with cases that must keep working next to them."""

import datetime as dt
import threading
import time
from unittest.mock import patch

import pytest

from germany_jobs_mcp import seen
from germany_jobs_mcp.filters.german import german_required
from germany_jobs_mcp.filters.other import in_location, is_entry_level_blocked, is_senior, years_asked
from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.models import SearchResult
from germany_jobs_mcp.sources import boards, combined, discover, englishjobs


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv(boards.ENV, raising=False)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.5 years of experience", None),
        ("1,5 Jahre Erfahrung", None),
        ("3.5 years of experience", 3),
        ("We will double the team in the next 5 years", None),
        ("We grew tenfold in the last 3 years", None),
        ("The position is limited for 3 years", None),
        ("funded for a period of 3 years", None),
        ("mit mindestens 5 Jahren Erfahrung", 5),
        ("mit 3-5 Jahren Berufserfahrung", 3),
        ("Das Unternehmen entwickelt seit 10 Jahren Software", None),
        ("vor 5 Jahren gegründet", None),
        ("seit mindestens 5 Jahren am Markt", None),
        ("3 years of experience in the last 5 years", 3),
    ],
)
def test_years(text, expected):
    assert years_asked(text) == expected


@pytest.mark.parametrize("title", ["Ingenieur Halbleiter (m/w/d)", "Halbleiterin", "Reisebegleiter"])
def test_a_semiconductor_is_not_a_leader(title):
    assert not is_senior(title)


@pytest.mark.parametrize("title", ["Teamleiter", "Abteilungsleiterin", "Leiter IT"])
def test_a_leader_is_still_senior(title):
    assert is_senior(title)


@pytest.mark.parametrize(
    "title",
    [
        "Werkstudentin Software",
        "Werkstudenten IT",
        "Bachelorarbeit Robotik",
        "Masterthesis KI",
        "Pflichtpraktikum IT",
        "Interns Software",
    ],
)
def test_more_student_titles_are_not_entry_level(title):
    assert is_entry_level_blocked(title, "")


@pytest.mark.parametrize("title", ["Synthesis Engineer", "Internal Tools Developer"])
def test_words_that_only_look_like_student_titles(title):
    assert not is_entry_level_blocked(title, "")


@pytest.mark.parametrize(
    "text",
    [
        "German is not mandatory.",
        "German skills are not a must.",
        "German language skills are not essential.",
        "Knowledge of German is not strictly required.",
        "German knowledge is not mandatory.",
    ],
)
def test_german_not_mandatory(text):
    assert german_required(text) is None


@pytest.mark.parametrize("text", ["German is mandatory, French is not mandatory.", "German is a must."])
def test_german_still_mandatory(text):
    assert german_required(text)


@pytest.mark.parametrize("wanted", ["Berlin, Germany", "berlin, Deutschland", "Berlin, DE"])
def test_city_with_country_finds_the_bare_city(wanted):
    assert in_location("Berlin", wanted)
    assert not in_location("Hamburg, Germany", wanted)


@pytest.mark.parametrize("wanted", ["München", "Munich, Germany", "Köln"])
def test_englishjobs_knows_the_city_in_either_spelling(wanted):
    llms = "## Allowed Locations\n- `muenchen` # Munich\n- `koeln` # Cologne\n\n## Allowed Languages\n"
    with patch.object(englishjobs, "fetch", return_value=llms):
        assert englishjobs._path("python", wanted) in ("/in/muenchen/python", "/in/koeln/python")


def test_an_ad_dated_tomorrow_is_not_a_year_old():
    """West of Germany the site is a day ahead of the user's clock."""
    assert englishjobs._day("December 10", dt.date(2026, 12, 9)) == dt.date(2026, 12, 10)
    assert englishjobs._day("December 11", dt.date(2026, 12, 9)) == dt.date(2025, 12, 11)


def test_category_in_place_of_a_company_is_not_looked_up():
    row = {"company": "Unknown (listed as IT & Internet Karriere)", "title": "x", "location": "Berlin", "posted": None}
    with patch.object(boards, "read_feed", return_value=[]) as read:
        assert "description" in combined._englishjobs_job("englishjobs:x:1", row)
    read.assert_not_called()


def test_same_slug_on_another_host_is_another_board():
    def feed(url, company, retries=1):
        if ".personio.de/" in url:
            raise HttpError("HTTP 404", status=404)
        return []

    with patch.object(boards, "read_feed", feed):
        assert not discover.find(career_url="https://zzacme.jobs.personio.de")["found"]
        assert discover.find(career_url="https://zzacme.jobs.personio.com")["found"]


def test_the_name_given_later_is_the_one_added():
    with patch.object(boards, "read_feed", return_value=[]):
        discover.find(career_url="https://jobs.lever.co/zzfoo")
        discover.find("Foo GmbH", "https://jobs.lever.co/zzfoo", add=True)
    assert boards.load_companies()[0]["name"] == "Foo GmbH"


def test_host_of_a_career_page_may_be_in_capitals():
    assert discover.from_url("HTTPS://Jobs.Lever.co/Acme") == {"name": "Acme", "ats": "lever", "slug": "Acme"}


def test_searches_side_by_side_all_reach_the_history(monkeypatch):
    from test_seen import job  # the helper that builds one Job

    load = seen._load

    def slow():
        history = load()
        time.sleep(0.05)
        return history

    monkeypatch.setattr(seen, "_load", slow)
    ids = [f"boards:acme:{n}" for n in range(4)]
    threads = [
        threading.Thread(target=seen.search, args=(lambda _, i=i: SearchResult(jobs=[job(i, title=i)]), 5, False))
        for i in ids
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(any(key in load() for key in seen._keys(job(i, title=i))[:1]) for i in ids)
