"""Decide whether two ads name the same company and role."""

import difflib
import re

SIMILAR = 0.85
_LEGAL = re.compile(
    r"\b(?:gmbh|mbh|ag|se|kg|kgaa|co|inc|ltd|llc|group|gruppe|deutschland|germany|holding|e\.?v)\b|[&.,|()]"
)


def company_key(name: str) -> str:
    lowered = (name or "").casefold()
    words = _LEGAL.sub(" ", lowered).split()
    return "".join(words) or "".join(lowered.split())


def _title_key(title: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)|[^\w+# ]", " ", (title or "").casefold()).split())


def similar_title(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, _title_key(a), _title_key(b)).ratio() >= SIMILAR
