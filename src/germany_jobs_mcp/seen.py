"""Remember which jobs were already returned, so a search can show what is new.

The history is one small JSON file in the cache folder: a hashed key per job and the day it was last returned.
Nothing leaves the machine.
"""

import datetime as dt
import hashlib
import json
import os
import threading
from collections.abc import Callable
from pathlib import Path

from germany_jobs_mcp.models import Job, SearchResult
from germany_jobs_mcp.sources.common import MOST

_KEEP_DAYS = 90  # longer than the 60 days a search can reach back


def path() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "germany-jobs-mcp" / "seen.json"


def _keys(job: Job) -> list[str]:
    # the other keys recognise the same ad under another id, from another source or listed first for another town
    texts = [job.id, *(f"{job.company}|{job.title}|{town}".casefold() for town in [job.location, *job.also_in])]
    return [hashlib.sha256(text.encode()).hexdigest()[:20] for text in texts]


def _load() -> dict[str, str]:
    oldest = (dt.date.today() - dt.timedelta(days=_KEEP_DAYS)).isoformat()
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return {key: day for key, day in data.items() if day >= oldest}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _save(history: dict[str, str]) -> None:
    try:
        path().parent.mkdir(parents=True, exist_ok=True)
        tmp = path().with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(history), encoding="utf-8")
        tmp.replace(path())
    except OSError:
        pass  # the history is optional


def _leave_out_long_links(result: SearchResult) -> None:
    """An englishjobs link is about 2,000 characters, so a search leaves it out and get_job gives it."""
    for job in result.jobs:
        job.also_on = [{"source": o["source"]} if o["source"] == "englishjobs" else o for o in job.also_on]
        if job.source == "englishjobs":
            job.url = ""


_writing = threading.Lock()  # searches run side by side


def search(run: Callable[[int], SearchResult], limit: int, new_only: bool) -> SearchResult:
    """Run a search, flag each job as new or not, and remember the ones returned.

    run takes a limit. With new_only it is asked for as many as it can give, so that seen jobs do not use up
    the limit.
    """
    result = run(MOST if new_only else limit)
    with _writing:
        _flag_and_remember(result, limit, new_only)
    _leave_out_long_links(result)
    return result


def _flag_and_remember(result: SearchResult, limit: int, new_only: bool) -> None:
    history = _load()
    for job in result.jobs:
        job.new = not any(key in history for key in _keys(job))
    if new_only:
        unseen = [job for job in result.jobs if job.new]
        if len(unseen) < len(result.jobs):
            result.dropped["seen"] = len(result.jobs) - len(unseen)
        result.jobs = unseen
    del result.jobs[limit:]
    today = dt.date.today().isoformat()
    history.update({key: today for job in result.jobs for key in _keys(job)})
    _save(history)
