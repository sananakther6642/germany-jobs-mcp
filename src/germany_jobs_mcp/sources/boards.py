"""Company job boards: Greenhouse, Ashby, Lever, Recruitee, Personio, Teamtailor.

Only the companies listed in companies.toml, or in the user's own list, are queried. Each board is cached for 6 hours.
"""

import dataclasses
import datetime as dt
import itertools
import json
import logging
import os
import re
import threading
import time
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from importlib import resources
from pathlib import Path
from typing import Any

from germany_jobs_mcp.filters.other import in_location
from germany_jobs_mcp.http import HttpError, cache_age, fetch
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure
from germany_jobs_mcp.sources.common import MOST, build_job, html_to_text, matches_query, rank, rejected

logger = logging.getLogger(__name__)

_TTL = 6 * 3600
_MAX_BYTES = 20 * 1024 * 1024  # large boards with full descriptions pass 5 MB
_BUDGET = 50.0  # seconds; unchecked companies are reported and picked up from cache next time
# seconds between requests: Ashby and Greenhouse serve every company from one host, so this sets the first search
_DELAY = {"ashby": 0.5, "greenhouse": 0.5}
# boards read side by side: each Personio company has its own host
_WORKERS = {"personio": 4}

# system -> {host key: URL template}
SYSTEMS = {
    "greenhouse": {"": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"},
    "ashby": {"": "https://api.ashbyhq.com/posting-api/job-board/{}"},
    "lever": {
        "": "https://api.lever.co/v0/postings/{}?mode=json",
        "eu": "https://api.eu.lever.co/v0/postings/{}?mode=json",
    },
    "recruitee": {"": "https://{}.recruitee.com/api/offers/"},
    "personio": {
        "": "https://{}.jobs.personio.de/xml?language=en",
        "com": "https://{}.jobs.personio.com/xml?language=en",
    },
    # the feed stops at 100 jobs unless asked for more
    "teamtailor": {"": "https://{}.teamtailor.com/jobs.rss?per_page=200"},
}


ENV = "GERMAN_JOBS_COMPANIES"
# these systems put the slug in the host name, where a dot would change the domain
_SUBDOMAIN = ("recruitee", "personio", "teamtailor")


def check_company(company: dict[str, Any]) -> None:
    """Raise ValueError unless the entry names a supported board with a safe slug."""
    name, ats, slug = (company.get(key) for key in ("name", "ats", "slug"))
    if not all(isinstance(value, str) and value for value in (name, ats, slug)):
        raise ValueError(f"each company needs name, ats and slug: {company!r}")
    if ats not in SYSTEMS or company.get("host", "") not in SYSTEMS[ats]:
        raise ValueError(f"unsupported job board system or host for {name!r}")
    pattern = r"[A-Za-z0-9-]+" if ats in _SUBDOMAIN else r"[A-Za-z0-9_-][A-Za-z0-9._-]*"
    if not re.fullmatch(pattern, slug):
        raise ValueError(f"invalid slug for {name!r}: {slug!r}")


def _packaged() -> list[dict[str, str]]:
    text = resources.files("germany_jobs_mcp").joinpath("companies.toml").read_text(encoding="utf-8")
    return tomllib.loads(text).get("company", [])


def own_list() -> Path:
    """The user's company list: the file named by ENV, else companies.toml in the config folder."""
    if path := os.environ.get(ENV):
        return Path(path)
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "germany-jobs-mcp" / "companies.toml"


def load_companies() -> list[dict[str, str]]:
    """The packaged list, after the user's own. Raises ValueError for a bad file."""
    path = own_list()
    named = os.environ.get(ENV)
    if not named and not path.is_file():
        return _packaged()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        own = data.get("company", [])
        for company in own:
            check_company(company)
    except (OSError, AttributeError, TypeError, tomllib.TOMLDecodeError) as e:
        what = f"the file named by {ENV}" if named else str(path)
        raise ValueError(f"cannot read {what}: {e}") from e
    if data.get("only") is True:
        return own
    listed = {(c["ats"], c["slug"]) for c in own}
    return own + [c for c in _packaged() if (c["ats"], c["slug"]) not in listed]


def board_url(company: dict[str, str]) -> str:
    return SYSTEMS[company["ats"]][company.get("host", "")].format(company["slug"])


def _date(value: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _joined(*parts: Any) -> str:
    return "; ".join(dict.fromkeys(str(p) for p in parts if p))


def _greenhouse(body: str, slug: str) -> list[dict[str, Any]]:
    return [
        {
            "key": j["id"],
            "title": j["title"],
            "location": (j.get("location") or {}).get("name", ""),
            "posted": _date(j.get("first_published")),
            "url": j["absolute_url"],
            # the content field is HTML with its tags entity-encoded
            "description": html_to_text(html_to_text(j.get("content", ""))),
        }
        for j in json.loads(body)["jobs"]
    ]


def _ashby(body: str, slug: str) -> list[dict[str, Any]]:
    def places(j: dict[str, Any]) -> str:
        parts = []
        for p in [j, *(j.get("secondaryLocations") or [])]:
            country = ((p.get("address") or {}).get("postalAddress") or p.get("address") or {}).get("addressCountry")
            parts += [p.get("location"), country]
        return _joined(*parts)

    return [
        {
            "key": j["id"],
            "title": j["title"],
            "location": places(j),
            "posted": _date(j.get("publishedAt")),
            "url": j["jobUrl"],
            "description": j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
        }
        for j in json.loads(body)["jobs"]
        if j.get("isListed", True)
    ]


def _lever(body: str, slug: str) -> list[dict[str, Any]]:
    jobs = []
    for j in json.loads(body):
        categories = j.get("categories") or {}
        lists = [f"{x.get('text', '')}\n{html_to_text(x.get('content', ''))}" for x in j.get("lists") or []]
        created = j.get("createdAt")
        jobs.append(
            {
                "key": j["id"],
                "title": j["text"],
                "location": _joined(categories.get("location"), *(categories.get("allLocations") or [])),
                "posted": dt.datetime.fromtimestamp(created / 1000, tz=dt.UTC).date() if created else None,
                "url": j["hostedUrl"],
                "description": "\n".join([j.get("descriptionPlain", ""), *lists, j.get("additionalPlain", "")]).strip(),
            }
        )
    return jobs


def _recruitee(body: str, slug: str) -> list[dict[str, Any]]:
    return [
        {
            "key": j["id"],
            "title": j["title"],
            "location": _joined(j.get("location") or j.get("city"), j.get("country_code") == "DE" and "Germany"),
            "posted": _date(j.get("published_at")),
            "url": j["careers_url"],
            "description": html_to_text(f"{j.get('description') or ''}<br>{j.get('requirements') or ''}"),
        }
        for j in json.loads(body)["offers"]
    ]


def _xml(body: str, root_tag: str) -> ET.Element:
    if "<!DOCTYPE" in body:  # no entity definitions from an untrusted feed
        raise ValueError("unexpected DOCTYPE in feed")
    root = ET.fromstring(body.encode())
    if root.tag != root_tag:
        raise ValueError(f"unexpected root element {root.tag!r}")
    return root


def _personio(body: str, slug: str) -> list[dict[str, Any]]:
    root = _xml(body, "workzag-jobs")
    jobs = []
    for p in root.findall("position"):
        key = p.findtext("id", "")
        sections = [
            f"{d.findtext('name', '')}\n{html_to_text(d.findtext('value', ''))}"
            for d in p.findall("jobDescriptions/jobDescription")
        ]
        offices = [p.findtext("office"), *(o.text for o in p.findall("additionalOffices/office"))]
        jobs.append(
            {
                "key": key,
                "title": p.findtext("name", ""),
                "location": _joined(*offices),
                "posted": _date(p.findtext("createdAt")),
                "url": f"https://{slug}.jobs.personio.de/job/{key}",
                "description": "\n".join(sections).strip(),
            }
        )
    return jobs


def _teamtailor(body: str, slug: str) -> list[dict[str, Any]]:
    root = _xml(body, "rss")
    ns = {"tt": "https://teamtailor.com/locations"}

    def places(item: ET.Element) -> str:
        parts = []
        for p in item.findall("tt:locations/tt:location", ns):
            city, country = p.findtext("tt:city", "", ns), p.findtext("tt:country", "", ns)
            parts += [city, country] if city or country else [p.findtext("tt:name", "", ns)]
        return _joined(*parts)

    def published(item: ET.Element) -> dt.date | None:
        try:
            return parsedate_to_datetime(item.findtext("pubDate", "")).date()
        except ValueError:
            return None

    return [
        {
            "key": item.findtext("guid", ""),
            "title": item.findtext("title", ""),
            "location": places(item),
            "posted": published(item),
            "url": item.findtext("link", ""),
            "description": html_to_text(item.findtext("description", "")),
        }
        for item in root.findall("channel/item")
    ]


_PARSERS = {
    "greenhouse": _greenhouse,
    "ashby": _ashby,
    "lever": _lever,
    "recruitee": _recruitee,
    "personio": _personio,
    "teamtailor": _teamtailor,
}


def read_feed(url: str, company: dict[str, str], retries: int = 1) -> list[dict[str, Any]]:
    delay = _DELAY.get(company["ats"], 1.0)
    body = fetch(url, retries=retries, ttl=_TTL, delay=delay, max_bytes=_MAX_BYTES)
    try:
        return _PARSERS[company["ats"]](body, company["slug"])
    except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as e:
        raise HttpError(f"unexpected response: {e!r}") from e


def fetch_board(company: dict[str, str]) -> list[dict[str, Any]]:
    """All ads of one company. Raises HttpError if it cannot be read or understood."""
    url = board_url(company)
    jobs = read_feed(url, company)
    if company["ats"] == "personio" and not all(j["description"] for j in jobs):
        # ads without an English version are empty in the English feed
        default = {j["key"]: j["description"] for j in read_feed(url.split("?")[0], company)}
        for job in jobs:
            job["description"] = job["description"] or default.get(job["key"], "")
    if company.get("host") == "com" and company["ats"] == "personio":
        for job in jobs:
            job["url"] = job["url"].replace(".jobs.personio.de/", ".jobs.personio.com/")
    return jobs


def _is_stale(company: dict[str, str]) -> bool:
    age = cache_age(board_url(company))
    return age is None or age >= _TTL


def warm_up() -> list[threading.Thread]:
    """Read the boards whose cache is stale, so that the first search finds them cached.

    One daemon thread per system, not a pool: a server that is closing must not wait for them.
    """
    try:
        stale = [c for c in load_companies() if _is_stale(c)]
    except ValueError:
        return []  # search_jobs reports a bad company list

    def read(group: list[dict[str, str]]) -> None:
        for company in group:
            try:
                fetch_board(company)
            except HttpError as e:
                logger.warning("board %s failed: %s", company["slug"], e)

    groups = [[c for c in stale if c["ats"] == ats] for ats in SYSTEMS]
    threads = [threading.Thread(target=read, args=(group,), daemon=True) for group in groups if group]
    for thread in threads:
        thread.start()
    return threads


def is_german(company: dict[str, str], location: str, wanted: str = "Germany") -> bool:
    # Personio employers are mostly German and give bare town names, so only drop places known to be abroad
    return in_location(location, wanted, strict=company["ats"] != "personio")


def _build(company: dict[str, str], raw: dict[str, Any]) -> Job:
    return build_job(
        id=f"boards:{company['slug']}:{raw['key']}",
        title=raw["title"],
        company=company["name"],
        location=raw["location"],
        posted=raw["posted"],
        date_origin="company",
        source="boards",
        url=raw["url"],
        description=raw["description"],
    )


def search(
    query: str = "",
    location: str = "Germany",
    days: int = 14,
    english_only: bool = True,
    entry_level: bool = True,
    limit: int = 25,
    *,
    companies: list[dict[str, str]] | None = None,
    budget: float = _BUDGET,
    german_rejects: list[Job] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    stop: threading.Event | None = None,
) -> SearchResult:
    """Search every listed company board, newest first.

    on_progress is called after each company with the number done, the total and its name.
    """
    list_error = None
    if companies is None:
        try:
            companies = load_companies()
        except ValueError as e:
            companies, list_error = _packaged(), str(e)
    cutoff = dt.date.today() - dt.timedelta(days=max(1, min(days, 60)))
    limit = max(1, min(limit, MOST))
    deadline = time.monotonic() + budget
    done = itertools.count(1)
    report = threading.Lock()  # the counts must reach the caller in order

    def read(company: dict[str, str]) -> list | str:
        if stop and stop.is_set():
            return "not checked: search cancelled"
        if _is_stale(company) and time.monotonic() > deadline:
            return "not checked: time budget used up; search again to continue"
        try:
            return fetch_board(company)
        except HttpError as e:
            logger.warning("board %s failed: %s", company["slug"], e)
            return str(e)

    def check(group: list[dict[str, str]]) -> list[tuple[dict[str, str], list | str]]:
        out = []
        for company in group:
            out.append((company, read(company)))
            if on_progress:
                with report:
                    on_progress(next(done), len(companies), company["name"])
        return out

    # systems run side by side; within one, _WORKERS boards at a time
    groups = [
        [c for c in companies if c["ats"] == ats][i :: _WORKERS.get(ats, 1)]
        for ats in SYSTEMS
        for i in range(_WORKERS.get(ats, 1))
    ]
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        checked = [item for group in pool.map(check, groups) for item in group]

    result = SearchResult()
    if list_error:
        result.failures.append(SourceFailure("boards:own list", list_error))
    ages = []
    for company, outcome in checked:
        if isinstance(outcome, str):
            result.failures.append(SourceFailure(f"boards:{company['slug']}", outcome))
            continue
        ages.append(cache_age(board_url(company)) or 0)
        result.fetched_count += len(outcome)
        for raw in outcome:
            if raw["posted"] and raw["posted"] < cutoff:
                reason = "date"
            elif not is_german(company, raw["location"], location):
                reason = "location"
            elif not matches_query(raw["title"], raw["description"], query):
                reason = "query"
            else:
                job = _build(company, raw)
                reason = rejected(
                    job, raw["description"], query=query, english_only=english_only, entry_level=entry_level
                )
                if not reason:
                    result.jobs.append(job)
                    continue
                if reason == "english_only" and german_rejects is not None:
                    german_rejects.append(job)
            result.dropped[reason] = result.dropped.get(reason, 0) + 1
    result.cache_age_seconds = max(ages, default=None)
    result.jobs.sort(key=rank(query), reverse=True)
    del result.jobs[limit:]
    return result


def get_job(job_id: str, *, companies: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """Return one job with its full text. Only listed companies are queried; no caller URL is fetched."""
    source, _, rest = job_id.partition(":")
    slug, _, key = rest.partition(":")
    for company in load_companies() if companies is None else companies:
        if source == "boards" and company["slug"] == slug:
            for raw in fetch_board(company):
                if str(raw["key"]) == key:
                    return dataclasses.asdict(_build(company, raw)) | {"description": raw["description"]}
    raise ValueError(f"unknown job id: {job_id!r}")
