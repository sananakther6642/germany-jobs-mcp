"""Read-only view of a local job application database. Nothing leaves the machine.

Expects a table jobs(id, company, role, job_url, applied_date, status). No other column is ever selected.
"""

import contextlib
import datetime as dt
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from germany_jobs_mcp.dedupe import company_key, similar_title, starts_the_same

ENV = "GERMAN_JOBS_TRACKER_DB"
_SELECT = "select id, company, role, job_url, applied_date, status from jobs"


class TrackerError(Exception):
    pass


@contextlib.contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = os.environ.get(ENV)
    if not path:
        raise TrackerError(f"{ENV} is not set")
    if not Path(path).is_file():
        raise TrackerError(f"{ENV} does not point to a file")
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        yield connection
    finally:
        connection.close()


def _rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    try:
        with connect() as connection:
            return [dict(row) for row in connection.execute(sql, params)]
    except sqlite3.Error as e:
        raise TrackerError(f"cannot read the database named by {ENV}: {e}") from e


def applications() -> list[dict[str, Any]]:
    return _rows(f"{_SELECT} order by applied_date desc, id desc")


def match(
    rows: list[dict[str, Any]], company: str, title: str | None = None, url: str | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split rows into (this ad was applied to, other applications at the same company)."""
    wanted_url = (url or "").strip().rstrip("/")
    wanted_company = company_key(company)
    applied, same_company = [], []
    for row in rows:
        if wanted_url and (row["job_url"] or "").strip().rstrip("/") == wanted_url:
            applied.append(row | {"matched_by": "url"})
        elif wanted_company and company_key(row["company"]) == wanted_company:
            if title and similar_title(row["role"], title):
                applied.append(row | {"matched_by": "company_title"})
            else:
                same_company.append(row)
        elif starts_the_same(company, row["company"]):  # may be a sister company, so never counted as applied
            same_company.append(row)
    return applied, same_company


def check_applied(company: str, title: str | None = None, url: str | None = None) -> dict[str, Any]:
    applied, same_company = match(applications(), company, title, url)
    return {"applied": bool(applied), "matches": applied, "same_company": same_company}


def list_applications(status: str | None = None, since: str | None = None, limit: int = 100) -> dict[str, Any]:
    """Applications, newest first. since is YYYY-MM-DD."""
    where, params = [], []
    if status:
        where.append("lower(status) = lower(?)")
        params.append(status)
    if since:
        params.append(dt.date.fromisoformat(since).isoformat())
        where.append("applied_date >= ?")
    clause = f" where {' and '.join(where)}" if where else ""
    rows = _rows(f"{_SELECT}{clause} order by applied_date desc, id desc", tuple(params))
    return {"total": len(rows), "applications": rows[: max(1, min(limit, 500))]}
