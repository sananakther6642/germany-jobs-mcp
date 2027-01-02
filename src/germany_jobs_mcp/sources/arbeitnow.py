"""Arbeitnow job source.

API: https://www.arbeitnow.com/api/job-board-api?page=N
Terms: free API; every result URL is the Arbeitnow page (link-back required).
Cache: 1 h per page.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import logging
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

from germany_jobs_mcp.filters.other import in_location
from germany_jobs_mcp.http import HttpError, cache_age, fetch
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure
from germany_jobs_mcp.sources.common import MOST, build_job, html_to_text, matches_query, rank, rejected

logger = logging.getLogger(__name__)

_BASE = "https://www.arbeitnow.com/api/job-board-api"
_PAGE_CAP = 20  # 300 ads per page, roughly two days each
_TTL = 3600
_DELAY = 3.0  # the API answered 429 after 14 requests one second apart


def _job_id(raw: dict[str, Any]) -> str:
    parts = raw.get("url", "").rstrip("/").split("/")
    company = parts[-2] if len(parts) >= 2 else raw.get("company_name", "").lower().replace(" ", "-")
    return f"arbeitnow:{company}:{raw.get('slug', '')}"


def _text(raw: dict[str, Any]) -> str:
    # some descriptions arrive with their tags entity-encoded, so one pass would leave the tags in
    return html_to_text(html_to_text(raw.get("description", "")))


def _build(raw: dict[str, Any], desc: str) -> Job:
    return build_job(
        id=_job_id(raw),
        title=raw.get("title", ""),
        company=raw.get("company_name", ""),
        location=raw.get("location", ""),
        posted=dt.datetime.fromtimestamp(raw.get("created_at", 0), tz=dt.UTC).date(),
        date_origin="aggregator",
        source="arbeitnow",
        url=raw.get("url", ""),
        description=desc,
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
    german_rejects: list[Job] | None = None,
) -> list[Job]:
    """Parse Arbeitnow job dicts into Jobs, counting what each filter drops."""
    cutoff = (dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=days)).timestamp()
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
        desc = _text(raw)
        if not matches_query(raw.get("title", ""), desc, query):
            drop("query")  # checked first: building a job is the slow part
            continue
        job = _build(raw, desc)
        if reason := rejected(job, desc, query=query, english_only=english_only, entry_level=entry_level):
            drop(reason)
            if reason == "english_only" and german_rejects is not None:
                german_rejects.append(job)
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
    *,
    german_rejects: list[Job] | None = None,
) -> SearchResult:
    """Fetch jobs from Arbeitnow, filter, and return a SearchResult."""
    days = max(1, min(days, 60))
    limit = max(1, min(limit, MOST))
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
                german_rejects=german_rejects,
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

    result.jobs = sorted(found.values(), key=rank(query), reverse=True)[:limit]
    return result


def get_job(job_id: str) -> dict[str, Any]:
    """Return one job with its full text, looked up by id in the listing. Never fetches a caller's URL."""
    if job_id.startswith("arbeitnow:"):
        for _, items in _pages():
            for raw in items:
                if _job_id(raw) == job_id:
                    desc = _text(raw)
                    return dataclasses.asdict(_build(raw, desc)) | {"description": desc}
    raise ValueError(f"unknown job id: {job_id!r}")
