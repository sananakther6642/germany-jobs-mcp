"""englishjobs.de search, through the markdown view its llms.txt documents.

Search only: result links are /clickout/ redirects that robots.txt blocks, so they are returned for the
user to open and never fetched. Only a snippet of each ad is available.
"""

import dataclasses
import datetime as dt
import logging
import re
from typing import Any
from urllib.parse import quote

from germany_jobs_mcp.dedupe import one_spelling
from germany_jobs_mcp.filters.other import without_country
from germany_jobs_mcp.http import HttpError, cache_age, fetch
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure
from germany_jobs_mcp.sources.common import MOST, alternatives, build_job, matches_query, rejected

logger = logging.getLogger(__name__)

_BASE = "https://englishjobs.de"
_ENOUGH_ADS = 100  # different ads looked at; the copies for other towns do not count
_PAGE_CAP = 10  # requests for one role, 20 ads per page
_ALL_ROLES_CAP = 25  # requests for "A OR B OR ..." together
_SKIPPED = "some pages after many copies of one ad were skipped"
_TTL = 3600
_RESULT = re.compile(
    r"^\[### (?P<title>[^\n]+?)\]\((?P<link>/clickout[^)\s]*)\)\s*\n"
    r"\* (?P<company>[^\n]+)\n\* (?P<city>[^\n]+)\n\* (?P<day>[A-Z][a-z]+ \d{1,2})\n"
    r"(?:\* [^\n]+\n)*(?P<snippet>.*?)(?=^report problem|^\[### |\Z)",
    re.M | re.S,
)


# some feeds put a job category ("IT & Internet Karriere") where the employer's name belongs
_CATEGORY = re.compile(r"\bKarriere$")
NO_COMPANY = "Unknown (listed as "


def _day(text: str, today: dt.date) -> dt.date | None:
    """The page gives no year: take the latest such day that is not in the future.

    Tomorrow is allowed, because west of Germany the site is a day ahead of the user's clock.
    """
    for year in (today.year, today.year - 1):
        try:
            day = dt.datetime.strptime(f"{text} {year}", "%B %d %Y").date()
        except ValueError:
            continue
        if day <= today + dt.timedelta(days=1):
            return day
    return None


def parse(markdown: str, today: dt.date) -> list[dict[str, Any]]:
    # an empty search lists unrelated "alternative jobs" below this line
    markdown = markdown.split("No jobs currently available")[0]
    # blank lines between a result's parts carry no meaning
    markdown = re.sub(r"\n[ \t]*(?=\n)", "", markdown)
    return [
        {
            "title": m["title"].replace("*", "").strip(),
            "company": m["company"].replace("*", "").strip(),
            "city": m["city"].replace("*", "").strip(),
            "posted": _day(m["day"], today),
            "link": m["link"],
            "snippet": m["snippet"].replace("*", "").strip(),
        }
        for m in _RESULT.finditer(markdown)
    ]


def _location_ids() -> dict[str, str]:
    text = fetch(f"{_BASE}/llms.txt", ttl=24 * 3600)
    section = text.partition("## Allowed Locations")[2].partition("## Allowed Languages")[0]
    ids: dict[str, str] = {}
    for slug, name in re.findall(r"^- `([^`]+)` # (.+)$", section, re.M):
        ids.setdefault(one_spelling(name.strip()), slug)
        ids[one_spelling(slug)] = slug
    return ids


def _path(query: str, location: str) -> str:
    """Search path for a query and place. Raises ValueError for a search the site cannot express."""
    query = query.strip().strip(".")
    location = without_country(location).casefold()
    encoded = quote(query, safe="")
    if location in ("", "germany", "deutschland"):
        if not query:
            raise ValueError("englishjobs needs a query or a city")
        return f"/jobs/{encoded}"
    slug = _location_ids().get(one_spelling(location))
    if not slug:
        raise ValueError(f"englishjobs does not know the location {location!r}")
    return f"/in/{quote(slug, safe='()')}" + (f"/{encoded}" if query else "")


def _build(row: dict[str, Any]) -> Job:
    company_slug = re.sub(r"[^\w]+", "-", row["company"].casefold()).strip("-")
    key = row["link"].split("?")[0].rstrip("/").split("/")[-1]
    company = row["company"]
    if _CATEGORY.search(company):
        company = f"{NO_COMPANY}{company})"
    job = build_job(
        id=f"englishjobs:{company_slug}:{key}",
        title=row["title"],
        company=company,
        location=row["city"],
        posted=row["posted"],
        date_origin="aggregator",
        source="englishjobs",
        url=_BASE + row["link"],
        description=row["snippet"],
    )
    # a snippet without a requirement does not show that there is none
    return dataclasses.replace(job, german_required=True if job.german_required else None)


def _identity(job: Job) -> tuple[str, str, dt.date | None, str]:
    """The site lists one ad once for every town nearby. Without a company name the town still tells ads apart."""
    town = job.location if job.company.startswith(NO_COMPANY) else ""
    return (job.title.casefold(), job.company.casefold(), job.posted, town.casefold())


def _add_towns(job: Job, copy: Job) -> None:
    for town in [copy.location, *copy.also_in]:
        if town and town != job.location and town not in job.also_in:
            job.also_in.append(town)


def search(
    query: str = "",
    location: str = "Germany",
    days: int = 14,
    english_only: bool = True,
    entry_level: bool = True,
    limit: int = 10,
) -> SearchResult:
    """Search englishjobs.de, newest first. "A OR B" runs one search per role."""
    roles = alternatives(query)
    # ponytail: at most 5 roles, to stay polite to the site
    each = min(_PAGE_CAP, _ALL_ROLES_CAP // len(roles[:5]))
    parts = [_search_one(role, location, days, english_only, entry_level, limit, each) for role in roles[:5]]
    result = parts[0]
    for part in parts[1:]:
        known = {_identity(job): job for job in result.jobs}
        for job in part.jobs:
            if first := known.get(_identity(job)):
                _add_towns(first, job)
            else:
                result.jobs.append(job)
        result.fetched_count += part.fetched_count
        result.failures += [f for f in part.failures if f not in result.failures]
        for reason, count in part.dropped.items():
            result.dropped[reason] = result.dropped.get(reason, 0) + count
    if len(roles) > 5:
        result.failures.append(SourceFailure("englishjobs", "only the first 5 roles were searched"))
    result.jobs.sort(key=lambda j: j.posted or dt.date.min, reverse=True)
    del result.jobs[max(1, min(limit, MOST)) :]
    return result


def _search_one(
    query: str, location: str, days: int, english_only: bool, entry_level: bool, limit: int, requests: int
) -> SearchResult:
    """One query in at most that many requests, stopping once enough jobs passed."""
    days = max(1, min(days, 60))
    limit = max(1, min(limit, MOST))
    today = dt.date.today()
    cutoff = today - dt.timedelta(days=days)
    result = SearchResult()
    seen: dict[tuple[str, str, dt.date | None, str], Job] = {}

    def fail(reason: str) -> None:
        result.failures.append(SourceFailure("englishjobs", reason))

    try:
        path = _path(query, location)
        page, stale = 1, 0  # stale: pages in a row with nothing but copies
        for request in range(1, requests + 1):
            known = len(seen)
            url = f"{_BASE}{path}?sort=date&format=md&page={page}"
            body = fetch(url, ttl=_TTL)
            result.cache_age_seconds = max(result.cache_age_seconds or 0, cache_age(url) or 0)
            rows = parse(body, today)
            if not rows:
                if page == 1 and "sorted by" not in body and "No jobs currently available" not in body:
                    fail("unrecognised page layout")
                break
            result.fetched_count += len(rows)
            for row in rows:
                if row["posted"] and row["posted"] < cutoff:
                    reason = "date"
                else:
                    job = _build(row)
                    identity = _identity(job)
                    if first := seen.get(identity):
                        _add_towns(first, job)
                        continue
                    seen[identity] = job
                    if matches_query(job.title, row["snippet"], query):  # the site matches loosely
                        reason = rejected(
                            job, row["snippet"], query="", english_only=english_only, entry_level=entry_level
                        )
                    else:
                        reason = "query"
                    if not reason:
                        result.jobs.append(job)
                        continue
                result.dropped[reason] = result.dropped.get(reason, 0) + 1
            oldest = rows[-1]["posted"]
            if len(result.jobs) >= limit or (oldest and oldest < cutoff):
                break
            if len(seen) >= _ENOUGH_ADS:
                fail(f"stopped after {len(seen)} different ads; older ads not checked")
                break
            if request == requests:
                fail(f"page cap {request} reached; older ads not checked")
                break
            stale = stale + 1 if len(seen) == known else 0
            step = min(2 ** max(stale - 1, 0), 4)  # one ad can have hundreds of copies, so jump over them
            if step > 1 and not any(f.reason == _SKIPPED for f in result.failures):
                fail(_SKIPPED)
            page += step
    except ValueError as e:
        fail(str(e))
    except HttpError as e:
        logger.warning("englishjobs failed: %s", e.status)
        fail(str(e))

    result.jobs.sort(key=lambda j: j.posted or dt.date.min, reverse=True)
    del result.jobs[limit:]
    return result
