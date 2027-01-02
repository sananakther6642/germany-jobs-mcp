"""Core data models."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class Job:
    id: str  # source:company:key
    title: str
    company: str
    location: str
    posted: dt.date | None
    date_origin: Literal["company", "aggregator"]
    source: str  # boards / arbeitnow / englishjobs, or an extra source's name
    url: str
    ad_language: Literal["en", "de", "unknown"]
    german_required: bool | None  # None = unknown
    german_phrase: str | None  # matched phrase, or None
    years_asked: int | None
    seniority: Literal["senior", "entry", "unknown"]
    permit_phrase: str | None
    salary: str | None = None  # euros as written in the ad; monthly and hourly pay end in "per month"/"per hour"
    new: bool | None = None  # False if an earlier search already returned it
    also_in: list[str] = field(default_factory=list)  # other towns the same ad is listed for (englishjobs)
    # set by `all`: links to the same job on other sources
    also_on: list[dict[str, str]] = field(default_factory=list)
    # set by `all` when tracker is configured
    applied: dict | None = None  # {status, applied_date} or None
    # {matched, missing}: the ad's skills that are and are not in the profile, or None without one
    skills: dict | None = None


@dataclass
class SourceFailure:
    source: str
    reason: str


@dataclass
class SearchResult:
    jobs: list[Job] = field(default_factory=list)
    fetched_count: int = 0
    dropped: dict[str, int] = field(default_factory=dict)  # filter_name -> count
    failures: list[SourceFailure] = field(default_factory=list)
    cache_age_seconds: int | None = None
    sources_checked: list[str] = field(default_factory=list)
