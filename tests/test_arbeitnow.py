"""Tests for the Arbeitnow source (synthetic fixtures, no network)."""

import datetime as dt
import json
from unittest.mock import patch

import pytest

from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.sources.arbeitnow import get_job, parse_jobs, search

NOW = int(dt.datetime.now().timestamp())

# --- parse_jobs ---

_PAGE = {
    "data": [
        {
            "slug": "abc-123",
            "company_name": "Acme GmbH",
            "title": "Python Developer",
            "description": "We are looking for a Python developer to join our team.",
            "location": "Berlin, Germany",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/acme-gmbh/python-developer-abc-123",
            "tags": ["python", "django"],
            "job_types": ["full-time"],
            "created_at": NOW,
        },
        {
            "slug": "xyz-456",
            "company_name": "Bad Corp",
            "title": "Senior Engineer",
            "description": "Sehr gute Deutschkenntnisse erforderlich.",
            "location": "Munich, Germany",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/bad-corp/senior-engineer-xyz-456",
            "tags": [],
            "job_types": [],
            "created_at": NOW,
        },
    ]
}


def test_parse_jobs_basic():
    jobs = parse_jobs(_PAGE["data"])
    assert len(jobs) == 2
    j = jobs[0]
    assert j.id == "arbeitnow:acme-gmbh:abc-123"
    assert j.title == "Python Developer"
    assert j.company == "Acme GmbH"
    assert j.source == "arbeitnow"
    assert j.date_origin == "aggregator"
    assert j.url == "https://www.arbeitnow.com/jobs/acme-gmbh/python-developer-abc-123"


def test_parse_jobs_german_detected():
    jobs = parse_jobs(_PAGE["data"])
    senior = next(j for j in jobs if j.title == "Senior Engineer")
    assert senior.german_required is True
    assert senior.german_phrase is not None


def test_parse_jobs_english_ad_no_german():
    jobs = parse_jobs(_PAGE["data"])
    python_dev = jobs[0]
    assert python_dev.german_required is False


def test_parse_jobs_seniority():
    jobs = parse_jobs(_PAGE["data"])
    senior = next(j for j in jobs if j.title == "Senior Engineer")
    assert senior.seniority == "senior"
    python_dev = next(j for j in jobs if j.title == "Python Developer")
    assert python_dev.seniority == "unknown"


def test_parse_jobs_location_filter():
    """Jobs outside Germany should be filtered when location filter applied."""
    data = [
        {
            "slug": "uk-job",
            "company_name": "UK Corp",
            "title": "Engineer",
            "description": "London office job.",
            "location": "London, UK",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/uk-corp/engineer-uk-job",
            "tags": [],
            "job_types": [],
            "created_at": NOW,
        }
    ]
    jobs = parse_jobs(data, location="Germany")
    assert len(jobs) == 0


def test_parse_jobs_days_filter():
    """Jobs older than `days` should be excluded."""
    old_ts = int((dt.datetime.now() - dt.timedelta(days=30)).timestamp())
    data = [
        {
            "slug": "old-job",
            "company_name": "Old Corp",
            "title": "Old Engineer",
            "description": "Very old job posting.",
            "location": "Berlin, Germany",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/old-corp/old-engineer-old-job",
            "tags": [],
            "job_types": [],
            "created_at": old_ts,
        }
    ]
    jobs = parse_jobs(data, days=14)
    assert len(jobs) == 0


def test_parse_jobs_entry_level_filter():
    """Internships should be dropped when entry_level=True."""
    data = [
        {
            "slug": "intern-job",
            "company_name": "Corp",
            "title": "Software Engineering Intern",
            "description": "Internship opportunity.",
            "location": "Berlin, Germany",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/corp/intern-intern-job",
            "tags": [],
            "job_types": ["internship"],
            "created_at": NOW,
        }
    ]
    jobs = parse_jobs(data, entry_level=True)
    assert len(jobs) == 0


def _raw(slug, **kw):
    base = {
        "slug": slug,
        "company_name": "Acme",
        "title": "Developer",
        "description": "<p>Build things.</p>",
        "location": "Berlin",
        "url": f"https://www.arbeitnow.com/jobs/companies/acme/{slug}",
        "created_at": NOW,
    }
    return base | kw


def test_description_html_is_stripped_before_detection():
    jobs = parse_jobs([_raw("a", description="<ul><li><strong>German</strong> is required.</li></ul>")])
    assert jobs[0].german_required is True
    assert "<" not in jobs[0].german_phrase


def test_empty_description_is_unknown():
    assert parse_jobs([_raw("a", description="")])[0].german_required is None


def test_dropped_counts():
    dropped = {}
    data = [_raw("a", title="Senior Developer"), _raw("b", location="Amsterdam, Netherlands"), _raw("c")]
    jobs = parse_jobs(data, entry_level=True, dropped=dropped)
    assert [j.id for j in jobs] == ["arbeitnow:acme:c"]
    assert dropped == {"entry_level": 1, "location": 1}


def _pages(*pages):
    def fake(url, **kw):
        n = int(url.rsplit("=", 1)[1])
        if n > len(pages):
            return json.dumps({"data": []})
        if isinstance(pages[n - 1], Exception):
            raise pages[n - 1]
        return json.dumps({"data": pages[n - 1]})

    return fake


def test_search_keeps_results_when_a_later_page_fails():
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", _pages([_raw("a")], HttpError("boom"))):
        result = search()
    assert len(result.jobs) == 1
    assert result.failures[0].source == "arbeitnow"


def test_search_stops_when_a_whole_page_is_too_old():
    old = NOW - 40 * 86400
    # one stray old item must not stop paging
    first = [_raw("a"), _raw("old", created_at=old)]
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", _pages(first, [_raw("b")], [_raw("c", created_at=old)])):
        result = search()
    assert {j.id.split(":")[-1] for j in result.jobs} == {"a", "b"}
    assert result.fetched_count == 4
    assert result.failures == []


def test_search_reports_page_cap():
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", lambda url, **kw: json.dumps({"data": [_raw("a")]})):
        result = search()
    assert len(result.jobs) == 1  # repeated slugs are kept once
    assert "page cap" in result.failures[0].reason


def test_get_job():
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", _pages([_raw("a")])):
        assert get_job("arbeitnow:acme:a")["description"] == "Build things."


@pytest.mark.parametrize("bad", ["boards:acme:a", "arbeitnow:acme:missing", "https://evil.com", ""])
def test_get_job_unknown_id(bad):
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", _pages([_raw("a")])):
        with pytest.raises(ValueError):
            get_job(bad)


def test_other_country_sites_are_dropped():
    uk = _raw("uk", location="Nous HQ", url="https://www.arbeitnow.co.uk/jobs/companies/nous/uk")
    assert parse_jobs([uk]) == []


def test_german_rejects_are_handed_back():
    rejects = []
    data = [_raw("a", description="German is required."), _raw("b")]
    with patch("germany_jobs_mcp.sources.arbeitnow.fetch", _pages(data)):
        search(german_rejects=rejects)
    assert [j.id for j in rejects] == ["arbeitnow:acme:a"]


def test_title_naming_german_speakers_flags_the_job():
    job = parse_jobs([_raw("a", title="Engineer - German Speaking", description="")])[0]
    assert job.german_required is True
    assert job.german_phrase == "German Speaking"


def test_escaped_html_is_removed_from_descriptions():
    job = parse_jobs(
        [_raw("a", description="&lt;li&gt;&lt;strong&gt;Fluent&lt;/strong&gt; German is required&lt;/li&gt;")]
    )[0]
    assert job.german_required is True
    assert "<" not in job.german_phrase
