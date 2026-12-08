"""Search the sources together, remove duplicates and mark applications."""

import dataclasses
import logging
import os
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from germany_jobs_mcp.dedupe import company_key, same_city, similar_title
from germany_jobs_mcp.models import Job, SearchResult, SourceFailure
from germany_jobs_mcp.sources import arbeitnow, boards, englishjobs, tracker
from germany_jobs_mcp.sources.common import MOST, rank

logger = logging.getLogger(__name__)

_PER_SOURCE = 50  # at least this many from each source, so that duplicates are found before the final cut
# ponytail: kept for the life of the process, so get_job can answer for englishjobs ids
_englishjobs_seen: dict[str, Job] = {}


def _is_duplicate(job: Job, kept: Job) -> bool:
    if job.source == kept.source or job.source in {other["source"] for other in kept.also_on}:
        return False  # two ads on one source are two openings
    return (
        company_key(job.company) == company_key(kept.company)
        and similar_title(job.title, kept.title)
        and same_city(job.location, kept.location)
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
) -> SearchResult:
    """One search over the chosen sources, title matches first, then newest."""
    extra = extra or {}
    limit = max(1, min(limit, MOST))
    most = max(limit, _PER_SOURCE)
    args = (query, location, days, english_only, entry_level)
    rejects: list[Job] = []
    full_text = {"german_rejects": rejects}
    progress = {"on_progress": on_progress} if on_progress else {}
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

    _englishjobs_seen.update({j.id: j for j in found if j.source == "englishjobs"})
    kept = _drop_rejected(found, rejects)
    if len(kept) < len(found):
        result.dropped["english_only"] = result.dropped.get("english_only", 0) + len(found) - len(kept)
        found = kept
    jobs = _deduplicate(found)
    if len(found) > len(jobs):
        result.dropped["duplicate"] = len(found) - len(jobs)
    jobs.sort(key=rank(query), reverse=True)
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
    if job := _englishjobs_seen.get(job_id):
        note = "Full text unavailable for englishjobs. Open the url to read the ad."
        return dataclasses.asdict(job) | {"description": note}
    raise ValueError(f"unknown job id: {job_id!r}")
