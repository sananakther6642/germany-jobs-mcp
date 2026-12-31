"""Search the sources together, remove duplicates and mark applications."""

import dataclasses
import datetime as dt
import json
import logging
import os
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from germany_jobs_mcp.dedupe import company_key, same_city, same_title, similar_title
from germany_jobs_mcp.filters import fit
from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure
from germany_jobs_mcp.sources import arbeitnow, boards, discover, englishjobs, tracker
from germany_jobs_mcp.sources.common import MOST, build_job, rank

logger = logging.getLogger(__name__)

_PER_SOURCE = 50  # at least this many from each source, so that duplicates are found before the final cut
_KEEP_DAYS = 14  # englishjobs has no page per ad that may be read, so get_job answers from what search saw


def _store() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "germany-jobs-mcp" / "englishjobs.json"


def _stored() -> dict[str, dict[str, Any]]:
    oldest = (dt.date.today() - dt.timedelta(days=_KEEP_DAYS)).isoformat()
    try:
        data = json.loads(_store().read_text(encoding="utf-8"))
        return {key: row for key, row in data.items() if row["day"] >= oldest}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


_writing = threading.Lock()  # searches run side by side


def _remember(jobs: list[Job]) -> None:
    if not jobs:
        return
    today = dt.date.today().isoformat()
    with _writing:
        rows = _stored() | {job.id: dataclasses.asdict(job) | {"day": today} for job in jobs}
        try:
            _store().parent.mkdir(parents=True, exist_ok=True)
            tmp = _store().with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(rows, default=str), encoding="utf-8")
            tmp.replace(_store())
        except OSError:
            pass  # the store is optional


def _englishjobs_job(job_id: str, row: dict[str, Any]) -> dict[str, Any]:
    """The ad as search saw it, with the full text from the company's own board when one holds it."""
    posted = dt.date.fromisoformat(row["posted"]) if row["posted"] else None
    data = {key: value for key, value in row.items() if key != "day"} | {"posted": posted}
    try:
        # a job category in place of the employer's name has no board to look for
        named = not row["company"].startswith(englishjobs.NO_COMPANY)
        answer = discover.find(row["company"]) if named else {"found": False}
        for ad in boards.fetch_board(answer["company"]) if answer["found"] else []:
            towns = [row["location"], *row.get("also_in", [])]  # rows stored before 1.0.0b2 have no also_in
            if same_title(ad["title"], row["title"]) and any(same_city(ad["location"], town) for town in towns):
                # judge the ad again: the snippet hid most of it
                keys = ("title", "company", "location", "date_origin", "source", "url")
                job = build_job(
                    id=job_id, posted=posted, description=ad["description"], **{key: row[key] for key in keys}
                )
                return (
                    data
                    | dataclasses.asdict(job)
                    | {
                        "new": row["new"],
                        "also_on": row["also_on"],
                        "also_in": row.get("also_in", []),
                        "applied": row["applied"],
                        "description": ad["description"],
                        "full_text_from": ad["url"],
                    }
                )
    except (HttpError, ValueError) as e:
        logger.warning("no full ad for %s: %s", job_id, e)
    note = "The company's own board does not show this ad. Open the url to read it."
    return data | {"description": note}


def _is_duplicate(job: Job, kept: Job) -> bool:
    if job.source == kept.source or job.source in {other["source"] for other in kept.also_on}:
        return False  # two ads on one source are two openings
    return (
        company_key(job.company) == company_key(kept.company)
        and similar_title(job.title, kept.title)
        and any(same_city(town, kept.location) for town in [job.location, *job.also_in])
    )


def _deduplicate(jobs: list[Job]) -> list[Job]:
    """Keep the first copy; jobs must come in order of preference."""
    kept: list[Job] = []
    for job in jobs:
        first = next((k for k in kept if _is_duplicate(job, k)), None)
        if first:
            first.also_on.append({"source": job.source, "url": job.url})
        else:
            kept.append(dataclasses.replace(job, also_on=[]))
    return kept


def _drop_rejected(jobs: list[Job], rejects: list[Job]) -> list[Job]:
    """Remove englishjobs copies of ads whose full text elsewhere failed the German filter."""
    return [
        job for job in jobs if job.source != "englishjobs" or not any(_is_duplicate(job, reject) for reject in rejects)
    ]


def _mark_applied(jobs: list[Job]) -> None:
    rows = tracker.applications()
    for job in jobs:
        for url in [job.url, *(other["url"] for other in job.also_on)]:
            applied, _ = tracker.match(rows, job.company, job.title, url)
            if applied:
                job.applied = {"status": applied[0]["status"], "applied_date": applied[0]["applied_date"]}
                break


def names(extra: Mapping[str, Any]) -> list[str]:
    """Source names in order of preference between duplicates; snippet-only englishjobs comes last."""
    return ["boards", "arbeitnow", *extra, "englishjobs"]


def search(
    query: str = "",
    location: str = "Germany",
    days: int = 14,
    english_only: bool = True,
    entry_level: bool = True,
    limit: int = 25,
    sources: list[str] | None = None,
    extra: Mapping[str, Any] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    sort: str = "title",
    stop: threading.Event | None = None,
) -> SearchResult:
    """One search over the chosen sources, ordered as sort says (see rank)."""
    extra = extra or {}
    limit = max(1, min(limit, MOST))
    # the best fit or the newest can be any ad, so the sources must not cut theirs short by title
    most = MOST if sort in ("fit", "newest") else max(limit, _PER_SOURCE)
    args = (query, location, days, english_only, entry_level)
    rejects: list[Job] = []
    full_text = {"german_rejects": rejects}
    progress = {k: v for k, v in (("on_progress", on_progress), ("stop", stop)) if v}
    runs = {
        "boards": (boards.search, most, full_text | progress),
        "arbeitnow": (arbeitnow.search, most, full_text),
        **{name: (module.search, most, {}) for name, module in extra.items()},
        "englishjobs": (englishjobs.search, limit, {}),
    }
    chosen = [name for name in names(extra) if not sources or name in sources]

    result = SearchResult(sources_checked=chosen)
    found: list[Job] = []
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        futures = [(name, pool.submit(runs[name][0], *args, runs[name][1], **runs[name][2])) for name in chosen]
        for name, future in futures:
            try:
                part = future.result()
            except Exception as e:  # one broken source must not fail the others
                logger.exception("%s failed", name)
                result.failures.append(SourceFailure(name, repr(e)))
                continue
            found += part.jobs
            result.fetched_count += part.fetched_count
            result.failures += part.failures
            for reason, count in part.dropped.items():
                result.dropped[reason] = result.dropped.get(reason, 0) + count
            if part.cache_age_seconds is not None:
                result.cache_age_seconds = max(result.cache_age_seconds or 0, part.cache_age_seconds)

    _remember([j for j in found if j.source == "englishjobs"])
    kept = _drop_rejected(found, rejects)
    if len(kept) < len(found):
        result.dropped["english_only"] = result.dropped.get("english_only", 0) + len(found) - len(kept)
        found = kept
    jobs = _deduplicate(found)
    if len(found) > len(jobs):
        result.dropped["duplicate"] = len(found) - len(jobs)
    try:
        wanted = fit.profile()
        if problem := fit.add_semantic(jobs):
            result.failures.append(SourceFailure("profile", problem))
        if sort == "fit" and wanted is None:
            sort = "title"
            result.failures.append(SourceFailure("profile", f"sort=fit needs a profile: set {fit.ENV}"))
    except ValueError as e:
        sort = "title" if sort == "fit" else sort
        result.failures.append(SourceFailure("profile", str(e)))
    jobs.sort(key=rank(query, sort), reverse=True)
    result.jobs = jobs[:limit]

    if os.environ.get(tracker.ENV):
        try:
            _mark_applied(result.jobs)
        except tracker.TrackerError as e:
            result.failures.append(SourceFailure("tracker", str(e)))
    return result


def get_job(job_id: str, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    source = job_id.partition(":")[0]
    if extra and source in extra:
        return extra[source].get_job(job_id)
    if source == "boards":
        return boards.get_job(job_id)
    if source == "arbeitnow":
        return arbeitnow.get_job(job_id)
    if row := _stored().get(job_id):
        return _englishjobs_job(job_id, row)
    raise ValueError(f"unknown job id: {job_id!r}")
