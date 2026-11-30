"""Tests for the German-requirement detector."""

import pytest

from germany_jobs_mcp.filters.german import german_required, title_requires_german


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


@pytest.mark.parametrize(
    "text",
    [
        "German and English language skills required.\nExperience with SAP is a plus",
        "Fluent German is required. Python is a plus.",
    ],
)
def test_optional_wording_elsewhere_does_not_cancel(text):
    assert german_required(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "Du hast hervorragende Deutschkenntnisse.",
        "Perfektes Deutsch setzen wir voraus.",
        "You write exceptional German and tell good stories.",
        "Native-level German and fluent English.",
        "We are looking for a native German speaker.",
        "Deutsch auf Muttersprach-Niveau ist für uns wichtig.",
        "Sehr gutes Auftreten, Deutschkenntnisse sind dabei ein Muss.",
        "Du telefonierst sicher mit Kunden, auf Deutsch und Englisch.",
    ],
)
def test_phrasings_found_while_tuning(text):
    assert german_required(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "Deutsch ist kein Muss.",
        "Native-level German is a plus.",
        "Our app is available in German and English.",
        "We value exceptional German engineering.",
    ],
)
def test_phrasings_that_are_not_requirements(text):
    assert german_required(text) is None


# German named as the language of the work
@pytest.mark.parametrize(
    "text",
    [
        "Run cold calls and discovery conversations in German that find the problem.",
        "Discovery calls and outreach happen in German.",
        "Our market is German and the team writes English, so you need both at a professional level.",
    ],
)
def test_work_done_in_german(text):
    assert german_required(text) is not None, f"Should detect required German in: {text!r}"


@pytest.mark.parametrize(
    "text",
    [
        "You will run calls in German-speaking markets.",
        "Calls in Germany are billed monthly.",
        "Customer calls are in German or English.",
        "Outreach in German is a plus.",
        "We hire German and French reps. You need a laptop.",
    ],
)
def test_work_not_done_in_german(text):
    assert german_required(text) is None, f"Should not flag: {text!r}"


@pytest.mark.parametrize(
    "title", ["Forward Deployed Engineer - German Speaking", "German-speaking Support Agent", "Sales (German Speaker)"]
)
def test_title_requires_german(title):
    assert title_requires_german(title) is not None


@pytest.mark.parametrize(
    "title",
    [
        "Software Engineer",
        "Account Manager, German Market",
        "Non-German Speaking Support Agent",
        "Dutch or German Speaking Agent",
        "German Speaking is a plus - Support Agent",
        "",
    ],
)
def test_title_does_not_require_german(title):
    assert title_requires_german(title) is None
