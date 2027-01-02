"""Tests for the company job boards source (synthetic fixtures, no network)."""

import datetime as dt
import json
import re
import threading
from email.utils import format_datetime
from unittest.mock import patch

import pytest

from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.sources import boards

TODAY = dt.date.today().isoformat()
NOW_MS = int(dt.datetime.now().timestamp() * 1000)
DESC = "<p>We are looking for a developer to join our team and work with you.</p>"

PAYLOADS = {
    "greenhouse": json.dumps(
        {
            "jobs": [
                {
                    "id": 1,
                    "title": "Developer",
                    "first_published": f"{TODAY}T10:00:00-04:00",
                    "location": {"name": "Berlin"},
                    "absolute_url": "https://example.org/gh/1",
                    "content": "&lt;p&gt;German is required.&lt;/p&gt;",
                }
            ]
        }
    ),
    "ashby": json.dumps(
        {
            "jobs": [
                {
                    "id": "u1",
                    "title": "Developer",
                    "publishedAt": f"{TODAY}T10:00:00.000+00:00",
                    "location": "London",
                    "secondaryLocations": [{"location": "Remote", "address": {"addressCountry": "Germany"}}],
                    "jobUrl": "https://example.org/ashby/u1",
                    "descriptionPlain": "Build things.",
                }
            ]
        }
    ),
    "lever": json.dumps(
        [
            {
                "id": "l1",
                "text": "Developer",
                "createdAt": NOW_MS,
                "categories": {"location": "Munich"},
                "hostedUrl": "https://example.org/lever/l1",
                "descriptionPlain": "Build things.",
                "lists": [{"text": "Requirements", "content": "<li>Fluent German</li>"}],
            }
        ]
    ),
    "recruitee": json.dumps(
        {
            "offers": [
                {
                    "id": 7,
                    "title": "Developer",
                    "published_at": f"{TODAY} 10:00:00 UTC",
                    "city": "Somewhere",
                    "country_code": "DE",
                    "careers_url": "https://example.org/r/7",
                    "description": DESC,
                    "requirements": "<p>Python.</p>",
                }
            ]
        }
    ),
    "personio": f"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs><position><id>9</id><office>Köln</office><name>Developer</name>
<jobDescriptions><jobDescription><name>Tasks</name><value><![CDATA[{DESC}]]></value></jobDescription></jobDescriptions>
<createdAt>{TODAY}T10:00:00+00:00</createdAt></position></workzag-jobs>""",
    "teamtailor": f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Acme</title>
<item><title>Developer</title><description>&lt;p&gt;Build things.&lt;/p&gt;</description>
<pubDate>{format_datetime(dt.datetime.combine(dt.date.today(), dt.time(12), dt.UTC))}</pubDate>
<link>https://example.org/tt/1</link><guid>g-1</guid>
<tt:locations><tt:location><tt:city>Somewhere</tt:city><tt:country>Germany</tt:country></tt:location></tt:locations>
</item></channel></rss>""",
}


def company(ats):
    return {"name": f"Acme {ats}", "ats": ats, "slug": f"acme-{ats}"}


COMPANIES = [company(a) for a in PAYLOADS]


def fake_fetch(url, **kw):
    for ats in PAYLOADS:
        if f"acme-{ats}" in url:
            return PAYLOADS[ats]
    raise HttpError("HTTP 404", status=404)


@pytest.mark.parametrize("ats", list(PAYLOADS))
def test_each_system_is_parsed(ats):
    with patch.object(boards, "fetch", fake_fetch):
        result = boards.search(english_only=False, entry_level=False, companies=[company(ats)])
    assert result.failures == []
    (job,) = result.jobs
    assert job.id.startswith(f"boards:acme-{ats}:")
    assert job.title == "Developer"
    assert job.company == f"Acme {ats}"
    assert job.date_origin == "company"
    assert job.posted.isoformat() == TODAY
    assert job.url.startswith("https://")


def test_german_requirement_found_in_escaped_and_listed_text():
    with patch.object(boards, "fetch", fake_fetch):
        result = boards.search(english_only=True, entry_level=False, companies=COMPANIES)
    assert result.dropped["english_only"] == 2  # greenhouse and lever
    assert result.fetched_count == 6


def test_foreign_and_old_jobs_are_dropped():
    payload = json.loads(PAYLOADS["greenhouse"])
    base = payload["jobs"][0]
    payload["jobs"] = [
        base | {"id": 2, "location": {"name": "San Francisco, CA"}},
        base | {"id": 3, "first_published": "2020-01-01T00:00:00Z"},
    ]
    with patch.object(boards, "fetch", lambda url, **kw: json.dumps(payload)):
        result = boards.search(english_only=False, entry_level=False, companies=[company("greenhouse")])
    assert result.jobs == []
    assert result.dropped == {"location": 1, "date": 1}


@pytest.mark.parametrize("bad", ["not json", '{"unexpected": 1}', '<!DOCTYPE x [<!ENTITY a "b">]><x/>'])
def test_one_broken_board_is_reported_and_others_still_work(bad):
    broken = {"name": "Broken", "ats": "personio" if bad.startswith("<") else "greenhouse", "slug": "broken"}

    def fetch(url, **kw):
        return bad if "broken" in url else fake_fetch(url)

    with patch.object(boards, "fetch", fetch):
        result = boards.search(english_only=False, entry_level=False, companies=[broken, company("ashby")])
    assert len(result.jobs) == 1
    assert [f.source for f in result.failures] == ["boards:broken"]


def test_time_budget_lists_unchecked_companies():
    with patch.object(boards, "fetch", fake_fetch):
        result = boards.search(companies=COMPANIES, budget=-1)
    assert result.jobs == []
    assert len(result.failures) == 6
    assert all("not checked" in f.reason for f in result.failures)


def test_teamtailor_places_and_missing_parts():
    feed = """<rss xmlns:tt="https://teamtailor.com/locations"><channel>
<item><title>A</title><guid>a</guid><link>https://example.org/a</link><tt:locations>
<tt:location><tt:city>München</tt:city><tt:country>Germany</tt:country></tt:location>
<tt:location><tt:name>Office North</tt:name></tt:location></tt:locations></item>
<item><title>B</title><guid>b</guid><link>https://example.org/b</link><pubDate>soon</pubDate></item>
</channel></rss>"""
    first, second = boards._teamtailor(feed, "acme")
    assert first["location"] == "München; Germany; Office North"
    assert (second["location"], second["posted"], second["description"]) == ("", None, "")


@pytest.mark.parametrize("bad", ['<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "<html></html>", "<rss"])
def test_teamtailor_refuses_what_is_not_a_feed(bad):
    with patch.object(boards, "fetch", lambda url, **kw: bad), pytest.raises(HttpError):
        boards.fetch_board(company("teamtailor"))


def test_get_job():
    with patch.object(boards, "fetch", fake_fetch):
        job = boards.get_job("boards:acme-lever:l1", companies=COMPANIES)
    assert "Fluent German" in job["description"]


@pytest.mark.parametrize("bad", ["boards:unknown:1", "boards:acme-lever:nope", "arbeitnow:acme-lever:l1", "x"])
def test_get_job_unknown(bad):
    with patch.object(boards, "fetch", fake_fetch):
        with pytest.raises(ValueError):
            boards.get_job(bad, companies=COMPANIES)


def test_packaged_company_list_is_valid():
    companies = boards.load_companies()
    assert len(companies) > 50
    assert len({c["slug"] for c in companies}) == len(companies)
    for c in companies:
        assert c["ats"] in boards.SYSTEMS
        assert boards.board_url(c).startswith("https://")


def test_personio_ad_missing_in_english_uses_the_default_feed():
    english = re.sub(r"<jobDescriptions>.*</jobDescriptions>", "<jobDescriptions/>", PAYLOADS["personio"], flags=re.S)

    def fetch(url, **kw):
        return english if "language=en" in url else PAYLOADS["personio"]

    with patch.object(boards, "fetch", fetch):
        (job,) = boards.fetch_board(company("personio"))
    assert "join our team" in job["description"]


def test_german_rejects_are_handed_back():
    rejects = []
    with patch.object(boards, "fetch", fake_fetch):
        boards.search(entry_level=False, companies=COMPANIES, german_rejects=rejects)
    assert sorted(j.id for j in rejects) == ["boards:acme-greenhouse:1", "boards:acme-lever:l1"]


def test_progress_is_reported_once_per_company():
    seen = []
    with patch.object(boards, "fetch", fake_fetch):
        boards.search(companies=COMPANIES, on_progress=lambda *step: seen.append(step))
    assert [(done, total) for done, total, _ in seen] == [(n, 6) for n in range(1, 7)]
    assert sorted(name for *_, name in seen) == sorted(c["name"] for c in COMPANIES)


def test_warm_up_reads_only_stale_boards_in_background_threads():
    asked = []
    fresh, stale = company("ashby"), company("lever")
    with (
        patch.object(boards, "load_companies", return_value=[fresh, stale]),
        patch.object(boards, "cache_age", lambda url: 60 if "ashby" in url else None),
        patch.object(boards, "fetch_board", asked.append),
    ):
        threads = boards.warm_up()
        for thread in threads:
            thread.join(5)
    assert asked == [stale]
    assert all(thread.daemon for thread in threads)  # a closing server must not wait for them


def test_warm_up_survives_a_broken_board():
    with (
        patch.object(boards, "load_companies", return_value=[company("ashby"), {**company("ashby"), "slug": "b"}]),
        patch.object(boards, "fetch_board", side_effect=HttpError("HTTP 500")) as asked,
    ):
        for thread in boards.warm_up():
            thread.join(5)
    assert asked.call_count == 2


def test_personio_boards_are_read_side_by_side(monkeypatch):
    both = threading.Barrier(2, timeout=5)
    monkeypatch.setattr(boards, "fetch_board", lambda company: both.wait() and [] or [])
    companies = [{"name": n, "ats": "personio", "slug": n} for n in ("a", "b")]
    assert boards.search(companies=companies).failures == []
