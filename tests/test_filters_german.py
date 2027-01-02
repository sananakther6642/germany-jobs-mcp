"""Tests for the German-requirement detector."""

import dataclasses
import datetime as dt

import pytest

from germany_jobs_mcp.filters.german import asks_only_good_german, german_required, title_requires_german
from germany_jobs_mcp.sources.common import build_job, rank, rejected


@pytest.mark.parametrize(
    "text",
    [
        "Good German skills are required.",
        "Good command of German and English.",
        "Fluent English and good German.",
        "German: good. English: fluent.",
        "Du hast gute Deutschkenntnisse.",
        "Gute Deutsch- und sehr gute Englischkenntnisse.",
        "Sehr gute Englischkenntnisse und gute Deutschkenntnisse.",
        "Good written and spoken German.",
        "Good knowledge of the German language.",
        "Good communication skills in German.",
        "Gute Kenntnisse in Deutsch und Englisch.",
        "Good German skills, business trips twice a year.",
        "Good German, fluent English.",
        "Good spoken German.",
        "Good skills in German.",
        "Good level of German.",
        "German at a good level.",
        "Gute Sprachkenntnisse in Deutsch.",
        "Good German skills, strong Python and cloud-native experience.",
    ],
)
def test_asks_only_good_german(text):
    assert asks_only_good_german(text)


@pytest.mark.parametrize(
    "text",
    [
        "Very good German skills.",
        "Sehr gute Deutschkenntnisse.",
        "Gute bis sehr gute Deutschkenntnisse.",
        "Fluent German is required.",
        "Good German (C1) is required.",
        "German B2.",
        "Gute Deutschkenntnisse (mind. B2).",
        "Good German skills (min. B2).",
        "Verhandlungssichere Deutschkenntnisse.",
        "Native German speaker.",
        "German is required.",
        "Gute Deutschkenntnisse.\nYou will present to customers in fluent German.",
        "We offer good coffee.",
        # a higher level after a comma or in the next sentence
        "Good German, level C1.",
        "Good German, minimum level B2.",
        "Good German. Mother tongue German preferred.",
        # higher levels in other words
        "Good German (business level) required.",
        "Good German at mother tongue level.",
        "Gute Deutschkenntnisse auf Geschäftsniveau",
        # a higher level later in the same sentence
        "Good German skills, ideally C1.",
        "Good German, preferably native.",
        "Good German skills; C1 level is required.",
        "Gute Deutschkenntnisse, idealerweise C1",
        "Good German skills, ideally at C1 level.",
        "Good German, ideally business fluent.",
        "Good German skills, preferably fluent.",
        "Good German, business proficiency.",
        "Good German, which means C1.",
        # the "good" belongs to another skill
        "You speak German and have good Python skills.",
        "",
    ],
)
def test_asks_for_more_than_good_german_or_none(text):
    assert not asks_only_good_german(text)


def _ad(description, title="Software Engineer"):
    return build_job(
        id="boards:acme:1",
        title=title,
        company="Acme",
        location="Berlin",
        posted=dt.date.today(),
        date_origin="company",
        source="boards",
        url="https://example.org/1",
        description=description,
    )


def _dropped(description, title="Software Engineer"):
    job = _ad(description, title)
    return rejected(job, description, query="", english_only=True, entry_level=False)


def test_good_german_ads_are_hidden_unless_switched_on(monkeypatch):
    assert _dropped("Good German skills are required.") == "english_only"
    monkeypatch.setenv("GERMAN_JOBS_GOOD_GERMAN", "1")
    assert _dropped("Good German skills are required.") is None
    assert _dropped("Fluent German is required.") == "english_only"
    assert _dropped("Good German skills.", title="Engineer - German Speaking") == "english_only"


@pytest.mark.parametrize("sort", ["title", "newest"])
def test_good_german_ads_come_after_all_others_when_switched_on(monkeypatch, sort):
    # the German ad is the newer one and has the query in its title, so it would otherwise come first
    german = _ad("Good German skills are required.", title="Python Developer")
    other = dataclasses.replace(_ad("We use Java.", title="Analyst"), posted=dt.date.today() - dt.timedelta(days=9))
    monkeypatch.setenv("GERMAN_JOBS_GOOD_GERMAN", "1")
    assert sorted([german, other], key=rank("python", sort), reverse=True) == [other, german]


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
        # the word "level" between the grade and the language
        "Fluent in English and at least C1-level German. This requirement is mandatory.",
        "B2 level German",
        "Very good command of the German language",
        "You communicate confidently in German.",
        "Business-level German and English",
        "German at least B2",
        "C1 in German",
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
        # said not to be needed
        "No German required.",
        "You don't need to speak German.",
        "Excellent German skills are not necessary.",
        # knowledge of something German is not the language
        "Good knowledge of the German labour market",
        "Strong command of the German grid codes",
    ],
)
def test_not_required(text):
    result = german_required(text)
    assert result is None, f"Should NOT flag optional German in: {text!r}"


# a "not needed" or "no" that is about something else, or only about one level, must not hide a demand
@pytest.mark.parametrize(
    "text",
    [
        "Fluent German required, prior industry experience not needed",
        "Native German speaker, previous experience not necessary",
        "Fluent German is required; a degree is not necessary",
        "You speak fluent German; relocation is not necessary.",
        "Good German skills required, Java not needed",
        "You don't need to speak German perfectly, but B2 is required.",
        "You don't need to speak German fluently, but B1 is required.",
        "No German skills needed for the first year, after that German B2 is required.",
        "Without German C1 we cannot consider your application.",
        "No C1 German certificate, no interview.",
        "You will work with no German colleagues; fluent German is required.",
    ],
)
def test_required_despite_another_negation(text):
    assert german_required(text) is not None, f"Should detect required German in: {text!r}"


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


@pytest.mark.parametrize(
    "text",
    [
        "Experience with Tableau is a strong plus\n\n Fluency in German & English",
        "Fluent English and German. Degree in Chemistry.",
        "Du hast sehr gute (mind. C1) Deutsch- und gute (mind. B2) Englischkenntnisse.",
        "Native or near-native German and fluent English.",
        "Language Skills: Native or bilingual German and professional English.",
    ],
)
def test_phrasings_missed_in_second_sample(text):
    assert german_required(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "Fluent English and German is a plus.",
        "Native or near-native German is a bonus.",
    ],
)
def test_new_phrasings_can_still_be_optional(text):
    assert german_required(text) is None
