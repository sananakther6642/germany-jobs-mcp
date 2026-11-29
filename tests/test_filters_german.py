"""Tests for the German-requirement detector."""

import pytest

from germany_jobs_mcp.filters.german import german_required


# Previously missed phrases (must now pass)
@pytest.mark.parametrize(
    "text",
    [
        "German is required.",
        "German language skills are mandatory.",
        "You speak German and English.",
        # DE_EXTRA cases from find.py
        "Sehr gute Deutsch- und Englischkenntnisse",
        "Du hast sehr gute Deutschkenntnisse.",
        # Other required patterns
        "Fluent German is required.",
        "Fluency in German and English is required.",
        "German and English fluency are required.",
        "Gute Deutschkenntnisse in Wort und Schrift",
        "Deutschkenntnisse sind erforderlich",
        "B2 German",
        "German B2",
        "Deutsch (B2)",
        "fließend Deutsch",
        "verhandlungssicheres Deutsch",
    ],
)
def test_required(text):
    result = german_required(text)
    assert result is not None, f"Should detect required German in: {text!r}"


# Optional / not-required phrases — must NOT be flagged
@pytest.mark.parametrize(
    "text",
    [
        "German is a plus.",
        "German is nice to have.",
        "German is preferred but not required.",
        "German knowledge is an advantage.",
        "Von Vorteil: Deutschkenntnisse",
        "Fluent English. German is a plus.",
        "English required; German optional.",
    ],
)
def test_not_required(text):
    result = german_required(text)
    assert result is None, f"Should NOT flag optional German in: {text!r}"


def test_empty_input():
    assert german_required("") is None
    assert german_required(None) is None
