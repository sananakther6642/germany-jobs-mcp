"""Arbeitnow job source.

API: https://www.arbeitnow.com/api/job-board-api?page=N
Terms: free API; every result URL is the Arbeitnow page (link-back required).
Cache: 1 h per page.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import html
import json
import logging
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

from germany_jobs_mcp.filters.german import german_required
from germany_jobs_mcp.filters.other import (
    ad_language,
    in_location,
    is_entry_level_blocked,
    is_senior,
    permit_phrase,
    years_asked,
)
from germany_jobs_mcp.http import HttpError, cache_age, fetch
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure

logger = logging.getLogger(__name__)

_BASE = "https://www.arbeitnow.com/api/job-board-api"
_PAGE_CAP = 20  # 300 ads per page, roughly two days each
_TTL = 3600
_DELAY = 3.0  # the API answered 429 after 14 requests one second apart


def _text(markup: str) -> str:
    """HTML to plain text, keeping line breaks (the German detector reads section headers)."""
    broken = re.sub(r"</(?:p|li|ul|ol|div|h\d)>|<br\s*/?>", "\n", markup or "")
    return re.sub(r"[ \t\xa0]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", broken))).strip()


def _job_id(raw: dict[str, Any]) -> str:
    parts = raw.get("url", "").rstrip("/").split("/")
    company = parts[-2] if len(parts) >= 2 else raw.get("company_name", "").lower().replace(" ", "-")
    return f"arbeitnow:{company}:{raw.get('slug', '')}"


def _build(raw: dict[str, Any], desc: str) -> Job:
    title = raw.get("title", "")
    phrase = german_required(desc)
    years = years_asked(desc)
    return Job(
        id=_job_id(raw),
        title=title,
        company=raw.get("company_name", ""),
        location=raw.get("location", ""),
        posted=dt.datetime.fromtimestamp(raw.get("created_at", 0), tz=dt.UTC).date(),
        date_origin="aggregator",
        source="arbeitnow",
        url=raw.get("url", ""),
        ad_language=ad_language(desc),
        german_required=bool(phrase) if desc else None,
        german_phrase=phrase,
        years_asked=years,
        seniority="senior" if is_senior(title) else "unknown",
        permit_phrase=permit_phrase(desc),
    )


def parse_jobs(
    data: list[dict[str, Any]],
    *,
    query: str = "",
    location: str = "Germany",
    days: int = 14,
    english_only: bool = False,
    entry_level: bool = False,
    dropped: dict[str, int] | None = None,
) -> list[Job]:
    """Parse Arbeitnow job dicts into Jobs, counting what each filter drops."""
    cutoff = (dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=days)).timestamp()
    words = query.lower().split()
    dropped = {} if dropped is None else dropped
    jobs: list[Job] = []

    def drop(reason: str) -> None:
        dropped[reason] = dropped.get(reason, 0) + 1

    for raw in data:
        if raw.get("created_at", 0) < cutoff:
            drop("date")
            continue
        # the one API also serves the .co.uk, .fr, .ch and .nl sites
        abroad = urlparse(raw.get("url", "")).netloc != "www.arbeitnow.com"
        if abroad or not in_location(raw.get("location", ""), location):
            drop("location")
            continue
        title = raw.get("title", "")
        desc = _text(raw.get("description", ""))
        haystack = f"{title} {desc}".lower()
        if not all(w in haystack for w in words):
            drop("query")
            continue
        if entry_level and is_entry_level_blocked(title, desc):
            drop("entry_level")
            continue
        job = _build(raw, desc)
        if english_only and (job.ad_language == "de" or job.german_required):
            drop("english_only")
            continue
        jobs.append(job)
    return jobs


def _pages() -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Yield (url, items) per page until the API runs out or the page cap. Raises HttpError."""
    for page in range(1, _PAGE_CAP + 1):
        url = f"{_BASE}?page={page}"
        try:
            items = json.loads(fetch(url, ttl=_TTL, delay=_DELAY))["data"]
        except (ValueError, KeyError, TypeError) as e:
            raise HttpError(f"unexpected response on page {page}: {e}") from e
        if not items:
            return
        yield url, items


def search(
    query: str = "",
    location: str = "Germany",
    days: int = 14,
    english_only: bool = True,
    entry_level: bool = True,
    limit: int = 25,
) -> SearchResult:
    """Fetch jobs from Arbeitnow, filter, and return a SearchResult."""
    days = max(1, min(days, 60))
    limit = max(1, min(limit, 50))
    cutoff = (dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=days)).timestamp()
    result = SearchResult()
    found: dict[str, Job] = {}
    seen: set[str] = set()
    pages = 0

    try:
        for url, items in _pages():
            pages += 1
            result.cache_age_seconds = max(result.cache_age_seconds or 0, cache_age(url) or 0)
            new = [r for r in items if r.get("slug") not in seen]
            seen.update(r.get("slug") for r in new)
            result.fetched_count += len(new)
            for job in parse_jobs(
                new,
                query=query,
                location=location,
                days=days,
                english_only=english_only,
                entry_level=entry_level,
                dropped=result.dropped,
            ):
                found[job.id] = job
            # pages are only roughly ordered, so stop once a whole page is too old
            if max(r.get("created_at", 0) for r in items) < cutoff:
                break
        else:
            if pages == _PAGE_CAP:
                result.failures.append(
                    SourceFailure("arbeitnow", f"page cap {_PAGE_CAP} reached; older ads not checked")
                )
    except HttpError as e:
        logger.error("arbeitnow failed after %d pages: %s", pages, e)
        result.failures.append(SourceFailure("arbeitnow", str(e)))

    result.jobs = sorted(found.values(), key=lambda j: j.posted or dt.date.min, reverse=True)[:limit]
    return result


def get_job(job_id: str) -> dict[str, Any]:
    """Return one job with its full text, looked up by id in the listing. Never fetches a caller's URL."""
    if job_id.startswith("arbeitnow:"):
        for _, items in _pages():
            for raw in items:
                if _job_id(raw) == job_id:
                    desc = _text(raw.get("description", ""))
                    return dataclasses.asdict(_build(raw, desc)) | {"description": desc}
    raise ValueError(f"unknown job id: {job_id!r}")
