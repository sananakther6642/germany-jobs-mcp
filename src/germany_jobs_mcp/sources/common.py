"""Turn one raw ad into a Job and apply the shared filters."""

import datetime as dt
import html
import os
import re
from typing import Literal

from germany_jobs_mcp.filters import fit
from germany_jobs_mcp.filters.german import german_required, good_german_is_enough, title_requires_german
from germany_jobs_mcp.filters.other import (
    ad_language,
    is_entry_level_blocked,
    is_senior,
    permit_phrase,
    salary,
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
    job = Job(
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
        salary=salary(description),
    )
    job.fit = fit.score(job, description)
    return job


# tools accept up to 50; new_only asks the sources for more, to look past jobs already seen
MOST = 1000


def alternatives(query: str) -> list[str]:
    """Split "QA OR test automation" into separate searches."""
    return [part.strip() for part in re.split(r"\s+OR\s+", query) if part.strip()] or [""]


def _has_word(haystack: str, word: str, german: bool) -> bool:
    if german and len(word) >= 5:  # German joins words: "Softwareentwickler"
        return word in haystack
    # boundaries only where the term itself ends in a letter or digit, so C++, C# and .NET work
    start = r"(?<!\w)" if word[0].isalnum() else ""
    end = r"(?!\w)" if word[-1].isalnum() else ""
    return re.search(start + re.escape(word) + end, haystack) is not None


def _has_phrase(text: str, words: list[str]) -> bool:
    start = r"(?<!\w)" if words[0][0].isalnum() else ""
    end = r"(?!\w)" if words[-1][-1].isalnum() else ""
    return re.search(start + r"\W+".join(map(re.escape, words)) + end, text) is not None


def matches_query(title: str, description: str, query: str) -> bool:
    """True if at least one alternative matches, as whole words.

    One word may be anywhere. Several words must all be in the title, or stand together in the text.
    """
    german = ad_language(description) == "de"
    title, description = title.lower(), description.lower()

    def matches(words: list[str]) -> bool:
        if len(words) < 2:
            return all(_has_word(f"{title} {description}", w, german) for w in words)
        return all(_has_word(title, w, german) for w in words) or _has_phrase(description, words)

    return any(matches(part.lower().split()) for part in alternatives(query))


def title_match(title: str, query: str) -> bool:
    return bool(query.strip()) and matches_query(title, "", query)


def rank(query: str, sort: str = "title"):
    """Sort key for reverse sorting. title: title matches first, then newest. newest. fit: best score first.

    With GERMAN_JOBS_GOOD_GERMAN on, ads that involve German come after all the others, in every order.
    """
    german_last = os.environ.get("GERMAN_JOBS_GOOD_GERMAN") == "1"

    def key(job: Job):
        first = not (german_last and (job.german_required or job.ad_language == "de"))
        posted = job.posted or dt.date.min
        if sort == "newest":
            return (first, posted)
        if sort == "fit":
            return (first, job.fit["score"] if job.fit else -1, posted)
        return (first, title_match(job.title, query), posted)

    return key


def rejected(job: Job, description: str, *, query: str, english_only: bool, entry_level: bool) -> str | None:
    """Name of the filter that drops this job, or None."""
    if not matches_query(job.title, description, query):
        return "query"
    if entry_level and is_entry_level_blocked(job.title, description):
        return "entry_level"
    if english_only and (job.ad_language == "de" or job.german_required):
        if not good_german_is_enough(job.title, description):
            return "english_only"
    return None
