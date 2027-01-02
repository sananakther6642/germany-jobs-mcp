"""Which of the skills an ad names are in the user's profile.

The profile is a TOML file with a list of skills.
"""

import functools
import os
import re
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

ENV = "GERMAN_JOBS_PROFILE"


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
    skills = tomllib.loads(Path(path).read_text(encoding="utf-8")).get("skills", [])
    if not isinstance(skills, list) or not all(isinstance(item, str) for item in skills):
        raise TypeError('skills must be a list of texts, such as skills = ["a", "b"]')
    return {"have": _found("; ".join(skills))}


def profile() -> dict[str, Any] | None:
    """The user's profile, or None if none is set. Raises ValueError for a file that cannot be read."""
    path = os.environ.get(ENV)
    if not path:
        return None
    try:
        return _parse(path, os.stat(path).st_mtime)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise ValueError(f"cannot read the file named by {ENV}: {e}") from e


def compare(title: str, description: str) -> dict[str, list[str]] | None:
    """The ad's skills, split into those in the profile and those not. None without a readable profile."""
    try:
        wanted = profile()
    except ValueError:
        return None  # the search reports it once
    if wanted is None:
        return None
    asked = _found(f"{title}\n{description}", ad=True)
    return {"matched": sorted(asked & wanted["have"]), "missing": sorted(asked - wanted["have"])}
