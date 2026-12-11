"""Decide whether two ads name the same company and role."""

import difflib
import re

SIMILAR = 0.85
_LEGAL = re.compile(
    r"\b(?:gmbh|mbh|ag|se|kg|kgaa|co|inc|ltd|llc|group|gruppe|deutschland|germany|holding|e\.?v)\b|[&.,|()]"
)


def _company_words(name: str) -> list[str]:
    lowered = (name or "").casefold()
    return _LEGAL.sub(" ", lowered).split() or lowered.split()


def company_key(name: str) -> str:
    return "".join(_company_words(name))


def starts_the_same(a: str, b: str) -> bool:
    """True if one name begins with all the words of the other, as "Acme" and "Acme Mobility" do."""
    shorter, longer = sorted((_company_words(a), _company_words(b)), key=len)
    return bool(shorter) and longer[: len(shorter)] == shorter


def _title_key(title: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)|[^\w+# ]", " ", (title or "").casefold()).split())


_SPELLINGS = {
    "münchen": "munich",
    "muenchen": "munich",
    "köln": "cologne",
    "koeln": "cologne",
    "nürnberg": "nuremberg",
    "nuernberg": "nuremberg",
    "düsseldorf": "dusseldorf",
    "duesseldorf": "dusseldorf",
    "hannover": "hanover",
}
_NOT_A_CITY = {"germany", "deutschland", "de", "remote", "hybrid", "office", "on", "site"}


def one_spelling(location: str) -> str:
    """Lower case, with German city names written one way."""
    return re.sub(r"[^\W\d_]+", lambda word: _SPELLINGS.get(word[0], word[0]), location.casefold())


def _places(location: str) -> set[str]:
    """The words naming places, in one spelling."""
    words = re.findall(r"[^\W\d_]+", (location or "").casefold())
    return {_SPELLINGS.get(w, w) for w in words} - _NOT_A_CITY


def same_city(a: str, b: str) -> bool:
    """True if both name a common place. An unknown place matches nothing."""
    return bool(_places(a) & _places(b))


_GENDER = re.compile(
    r"\(?\b(?:(?:div|[mwfdxi*])\s*[/|]\s*){1,3}(?:div\b|[mwfdxi*]\b)\)?|"
    r"\(gn\*?\)|\(?\ball genders?\b\)?|(?<=\w)[:*_]in\b"
)


def same_title(a: str, b: str) -> bool:
    """True if both have the same words, apart from the gender marker."""
    return set(re.findall(r"[\w+#]+", _GENDER.sub(" ", a.casefold()))) == set(
        re.findall(r"[\w+#]+", _GENDER.sub(" ", b.casefold()))
    )


def similar_title(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, _title_key(a), _title_key(b)).ratio() >= SIMILAR
