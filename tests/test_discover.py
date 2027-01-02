"""Finding a company's board, with the network faked."""

import datetime as dt
import json
import time
import urllib.error
from unittest.mock import patch

import pytest

from germany_jobs_mcp import http
from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.sources import boards, discover

ASHBY = json.dumps(
    {
        "jobs": [
            {
                "id": "1",
                "title": "Engineer",
                "location": "Berlin",
                "publishedAt": dt.date.today().isoformat(),
                "jobUrl": "https://jobs.ashbyhq.com/nordwind/1",
                "descriptionPlain": "We build things.",
            }
        ]
    }
)


def site(has=("ashby",), error=404):
    asked = []

    def fetch(url, **kw):
        asked.append(url)
        if "ashbyhq" in url and "ashby" in has:
            return ASHBY
        raise HttpError(f"HTTP {error}", status=error)

    return fetch, asked


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://boards.greenhouse.io/acme/jobs/1", ("greenhouse", "acme", "")),
        ("https://job-boards.greenhouse.io/acme", ("greenhouse", "acme", "")),
        ("https://jobs.ashbyhq.com/Acme", ("ashby", "Acme", "")),
        ("https://jobs.lever.co/acme/123", ("lever", "acme", "")),
        ("https://jobs.eu.lever.co/acme", ("lever", "acme", "eu")),
        ("https://acme.recruitee.com/o/x", ("recruitee", "acme", "")),
        ("https://acme.jobs.personio.de/job/5", ("personio", "acme", "")),
        ("acme.jobs.personio.com", ("personio", "acme", "com")),
        ("https://acme.teamtailor.com/jobs/1-x", ("teamtailor", "acme", "")),
        ("https://boards.greenhouse.io/embed/job_board?for=acme", ("greenhouse", "acme", "")),
        ("https://job-boards.greenhouse.io/embed/job_app?token=1&for=acme", ("greenhouse", "acme", "")),
    ],
)
def test_career_address_names_the_board(url, expected):
    board = discover.from_url(url)
    assert (board["ats"], board["slug"], board.get("host", "")) == expected


@pytest.mark.parametrize(
    "url", ["https://app.teamtailor.com/x", "https://acme.com/careers", "https://evil.com/jobs.lever.co/acme", ""]
)
def test_other_addresses_are_not_a_board(url):
    assert discover.from_url(url) is None


def test_a_name_costs_at_most_one_request_per_system_and_the_answer_is_kept():
    fetch, asked = site(has=())
    with patch.object(boards, "fetch", fetch):
        assert discover.find("Nobody Knows GmbH")["found"] is False
        assert len(asked) == 6
        assert discover.find("Nobody Knows GmbH")["found"] is False
    assert len(asked) == 6


def test_a_name_finds_the_board():
    fetch, asked = site()
    with patch.object(boards, "fetch", fetch):
        answer = discover.find("Nordwind GmbH")
    assert answer["company"] == {"name": "Nordwind GmbH", "ats": "ashby", "slug": "nordwind"}
    assert (answer["found"], answer["listed"], answer["jobs_in_germany"]) == (True, False, 1)


def test_a_listed_company_needs_no_request():
    fetch, asked = site()
    with patch.object(boards, "fetch", fetch):
        answer = discover.find("Apex.AI")
    assert answer["found"] and answer["listed"] and asked == []


def test_a_network_error_is_not_remembered_as_not_found():
    fetch, asked = site(has=(), error=500)
    with patch.object(boards, "fetch", fetch):
        answer = discover.find("Nordwind")
        discover.find("Nordwind")
    assert len(asked) == 12
    assert "could not be checked" in answer["note"]


def test_an_old_answer_is_asked_again(monkeypatch):
    fetch, asked = site(has=())
    with patch.object(boards, "fetch", fetch):
        discover.find("Nordwind")
        later = time.time() + 31 * 86400
        monkeypatch.setattr(discover.time, "time", lambda: later)
        discover.find("Nordwind")
    assert len(asked) == 12


def test_add_appends_to_the_users_list_and_the_search_includes_it():
    fetch, _ = site()
    with patch.object(boards, "fetch", fetch):
        first = discover.find(career_url="https://jobs.ashbyhq.com/nordwind", name="Nordwind", add=True)
        again = discover.find("Nordwind", add=True)
    assert first["added_to"].endswith("companies.toml")
    assert "added_to" not in again and again["listed"]
    names = [c["name"] for c in boards.load_companies()]
    assert names.count("Nordwind") == 1 and "Apex.AI" in names


def test_add_keeps_what_the_users_file_already_holds(tmp_path, monkeypatch):
    own = tmp_path / "own.toml"
    own.write_text('# mine\nonly = true\n[[company]]\nname = "Mine"\nats = "ashby"\nslug = "mine"')
    monkeypatch.setenv("GERMAN_JOBS_COMPANIES", str(own))
    fetch, _ = site()
    with patch.object(boards, "fetch", fetch):
        discover.find("Nordwind", add=True)
    assert own.read_text().startswith("# mine\nonly = true\n")
    assert [c["name"] for c in boards.load_companies()] == ["Mine", "Nordwind"]


def test_a_name_or_an_address_is_required():
    with pytest.raises(ValueError):
        discover.find()


def test_a_busy_site_is_not_asked_twice():
    asked = []

    def open_(request, timeout=None):
        asked.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, 429, "busy", {}, None)

    with patch.object(http._opener, "open", open_):
        assert discover.find("Nobody Knows GmbH")["found"] is False
    assert len(asked) == 6
