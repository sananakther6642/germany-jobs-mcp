"""How well an ad fits the user's profile.

Rules always score. With GERMAN_JOBS_SEMANTIC=1 and the [semantic] extra, a local text embedding is mixed in.
The profile is a TOML file with skills, german (A1 to C2), years, roles and avoid.
"""

import functools
import math
import os
import re
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

from germany_jobs_mcp.filters.german import good_german_is_enough
from germany_jobs_mcp.models import Job

ENV = "GERMAN_JOBS_PROFILE"
_MODEL = "BAAI/bge-small-en-v1.5"
_TEXT = 2000  # characters of an ad that are embedded
# ponytail: ad texts for the semantic score, kept for the life of the process and only when it is switched on
_texts: dict[str, str] = {}


@functools.cache
def _skills() -> tuple[re.Pattern, dict[str, list[str]]]:
    """One pattern for every spelling, and spelling -> the skills it stands for."""
    text = resources.files("germany_jobs_mcp").joinpath("skills.toml").read_text(encoding="utf-8")
    names: dict[str, list[str]] = {}
    for skill, others in tomllib.loads(text)["skills"].items():
        for spelling in (skill, *others):
            names.setdefault(spelling, []).append(skill)
    longest_first = sorted(names, key=len, reverse=True)
    pattern = r"(?<!\w)(?:" + "|".join(map(re.escape, longest_first)) + r")(?![\w+#])"
    return re.compile(pattern), names


# skills that are also everyday words: in an ad the bare word counts only when written like the technology
_EVERYDAY = {
    "assembly": r"Assembly",
    "c": r"(?<!Series )C(?!-)",
    "embedded": r"Embedded",
    "express": r"(?:(?<=[,/&] )|(?<=and )|(?<=[(/]))Express",
    "react": r"React",
    "rest": r"REST",
    "security": r"Security",
    "spring": r"Spring(?!\s+20\d\d)",
    "windows": r"Windows",
}


def _found(text: str, ad: bool = False) -> set[str]:
    pattern, names = _skills()
    low = text.replace("İ", "I").lower()  # "İ" lowercases to two characters and would shift the positions
    return {
        skill
        for match in pattern.finditer(low)
        if not (ad and (written := _EVERYDAY.get(match[0])) and not re.compile(written).match(text, match.start()))
        for skill in names[match[0]]
    }


@functools.lru_cache(maxsize=4)
def _parse(path: str, changed: float) -> dict[str, Any]:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    skills, roles, avoid = (data.get(key, []) for key in ("skills", "roles", "avoid"))
    for key, value in (("skills", skills), ("roles", roles), ("avoid", avoid)):
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise TypeError(f'{key} must be a list of texts, such as {key} = ["a", "b"]')
    years = data.get("years", 0)
    if isinstance(years, bool) or not isinstance(years, int | float):
        raise TypeError("years must be a number")
    return {
        "have": _found("; ".join(skills)),
        "german": str(data.get("german", "")).upper(),
        "years": int(years),
        "roles": [r.lower() for r in roles],
        "avoid": avoid,
        "text": ", ".join([*roles, *skills]),
    }


def profile() -> dict[str, Any] | None:
    """The user's profile, or None if none is set. Raises ValueError for a file that cannot be read."""
    path = os.environ.get(ENV)
    if not path:
        return None
    try:
        return _parse(path, os.stat(path).st_mtime)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise ValueError(f"cannot read the file named by {ENV}: {e}") from e


def _has(text: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", text) is not None


def score(job: Job, description: str) -> dict[str, Any] | None:
    try:
        wanted = profile()
    except ValueError:
        return None  # the search reports it once
    if wanted is None:
        return None
    if os.environ.get("GERMAN_JOBS_SEMANTIC") == "1":
        _texts[job.id] = f"{job.title}\n{description}"[:_TEXT]
    title, everything = job.title.lower(), f"{job.title}\n{description}".lower()
    asked = _found(f"{job.title}\n{description}", ad=True)
    matched, missing = sorted(asked & wanted["have"]), sorted(asked - wanted["have"])

    points = 60 * len(matched) / len(asked) if asked else 0
    points += 25 if any(_has(title, role) for role in wanted["roles"]) else 0
    penalties = []
    beyond = wanted["german"] not in ("B2", "C1", "C2")
    if job.german_required and beyond and not good_german_is_enough(job.title, description):
        points -= 40
        penalties.append("German required")
    if job.years_asked and job.years_asked > wanted["years"] + 1:
        points -= 20
        penalties.append(f"asks for {job.years_asked} years")
    if job.seniority == "senior":
        points -= 20
        penalties.append("senior title")
    if avoided := [term for term in wanted["avoid"] if _has(everything, term)]:
        points -= 30
        penalties.append(f"avoid: {', '.join(avoided)}")

    rules = round(max(0, min(100, points)))
    return {
        "score": rules,
        "rules": rules,
        "semantic": None,
        "matched": matched,
        "missing": missing,
        "penalties": penalties,
    }


@functools.cache
def _model():
    from fastembed import TextEmbedding  # the optional [semantic] extra

    return TextEmbedding(_MODEL)  # downloaded once, then runs on this machine


def _embed(texts: list[str]) -> list:
    return list(_model().embed(texts))


def _cosine(a, b) -> float:
    length = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return float(sum(x * y for x, y in zip(a, b, strict=True)) / length) if length else 0.0


def add_semantic(jobs: list[Job]) -> str | None:
    """Mix the embedding score into each job's fit. Returns what went wrong, if anything."""
    if os.environ.get("GERMAN_JOBS_SEMANTIC") != "1":
        return None
    scored = [job for job in jobs if job.fit and job.id in _texts]
    if not scored:
        return None
    try:
        vectors = _embed([profile()["text"], *(_texts[job.id] for job in scored)])
    except ImportError:
        return "semantic scoring needs the extra: install germany-jobs-mcp[semantic]"
    except Exception as e:  # a failed model download must not fail the search
        return f"semantic scoring failed: {e}"
    for job, vector in zip(scored, vectors[1:], strict=True):
        semantic = round(max(0.0, _cosine(vectors[0], vector)) * 100)
        job.fit = job.fit | {"semantic": semantic, "score": round(0.7 * job.fit["rules"] + 0.3 * semantic)}
    return None
