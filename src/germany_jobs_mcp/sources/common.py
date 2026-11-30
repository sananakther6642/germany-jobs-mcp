"""Turn one raw ad into a Job and apply the shared filters."""

import datetime as dt
import html
import re
from typing import Literal

from germany_jobs_mcp.filters.german import german_required, title_requires_german
from germany_jobs_mcp.filters.other import (
    ad_language,
    is_entry_level_blocked,
    is_senior,
    permit_phrase,
    years_asked,
)
from germany_jobs_mcp.models import Job


def html_to_text(markup: str) -> str:
    """HTML to plain text, keeping line breaks (the German detector reads section headers)."""
    broken = re.sub(r"</(?:p|li|ul|ol|div|h\d)>|<br\s*/?>", "\n", markup or "")
    return re.sub(r"[ \t\xa0]+", " ", html.unescape(re.sub(r"<[^<>]+>", " ", broken))).strip()


def build_job(
    *,
    id: str,
    title: str,
    company: str,
    location: str,
    posted: dt.date | None,
    date_origin: Literal["company", "aggregator"],
    source: str,
    url: str,
    description: str,
) -> Job:
    phrase = title_requires_german(title) or german_required(description)
    return Job(
        id=id,
        title=title,
        company=company,
        location=location,
        posted=posted,
        date_origin=date_origin,
        source=source,
        url=url,
        ad_language=ad_language(description),
        german_required=bool(phrase) if description or phrase else None,
        german_phrase=phrase,
        years_asked=years_asked(description),
        seniority="senior" if is_senior(title) else "unknown",
        permit_phrase=permit_phrase(description),
    )


def matches_query(title: str, description: str, query: str) -> bool:
    haystack = f"{title} {description}".lower()
    return all(word in haystack for word in query.lower().split())


def rejected(job: Job, description: str, *, query: str, english_only: bool, entry_level: bool) -> str | None:
    """Name of the filter that drops this job, or None."""
    if not matches_query(job.title, description, query):
        return "query"
    if entry_level and is_entry_level_blocked(job.title, description):
        return "entry_level"
    if english_only and (job.ad_language == "de" or job.german_required):
        return "english_only"
    return None
