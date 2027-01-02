"""Tests for ad-language, years, seniority, entry-level, and permit-phrase filters."""

import pytest

from germany_jobs_mcp.filters.other import (
    ad_language,
    in_location,
    is_entry_level_blocked,
    is_senior,
    permit_phrase,
    years_asked,
)


# --- ad_language ---
def test_ad_language_english():
    text = "We are looking for a software engineer to join our team. You will work on challenging problems."
    assert ad_language(text) == "en"


def test_ad_language_german():
    text = "Wir suchen einen Softwareentwickler für unser Team. Sie werden an anspruchsvollen Aufgaben arbeiten."
    assert ad_language(text) == "de"


def test_ad_language_unknown_short():
    assert ad_language("Hello") == "unknown"


def test_ad_language_empty():
    assert ad_language("") == "unknown"


# --- years_asked ---
@pytest.mark.parametrize(
    "text,expected",
    [
        ("3+ years of experience", 3),
        ("Minimum 5 years experience", 5),
        ("2-3 years", 2),
        ("At least 4 years", 4),
        ("1 year of experience", None),  # below threshold (< 3)
        ("2 years experience", None),
        ("No experience required", None),
        ("", None),
        # years that are not experience
        ("We have been building software for over 25 years.", None),
        ("Founded 12 years ago, we are still growing.", None),
        ("The contract is limited to 3 years.", None),
        ("You must be at least 18 years old.", None),
        ("You are 18-30 years old.", None),
        ("20 years of experience in the market.", None),
        ("25 years on the market. You bring 3+ years of experience.", 3),
        ("You have worked as a developer for over 3 years.", 3),
        ("You have been coding for more than 5 years.", 5),
        ("You have been working in robotics since 5 years.", 5),
        ("Experience since 3 years in Python", 3),
    ],
)
def test_years_asked(text, expected):
    assert years_asked(text) == expected


# --- is_senior (title-based) ---
@pytest.mark.parametrize(
    "title",
    [
        "Senior Software Engineer",
        "Lead Developer",
        "Principal Engineer",
        "Head of Engineering",
        "Staff Engineer",
        "Client Management Team Leader",
        "Teamleiter Entwicklung",
        "Vice President of Engineering",
        "VP Product",
        "Engineering Director",
        "Chief Information Security Officer (CISO)",
        "Chief Executive Officer",
    ],
)
def test_is_senior_true(title):
    assert is_senior(title) is True


@pytest.mark.parametrize(
    "title",
    [
        "Software Engineer",
        "Junior Software Engineer",
        "Graduate Engineer",
        "Test Automation Engineer",
        "Police Officer",
        "Junior Compliance Officer",
        "Member of Technical Staff",
    ],
)
def test_is_senior_false(title):
    assert is_senior(title) is False


# --- is_entry_level_blocked (drops internships, working-student, 3+ years) ---
@pytest.mark.parametrize(
    "title,desc,expected",
    [
        ("Software Engineer Intern", "", True),
        ("Working Student Python", "", True),
        ("Werkstudent Software", "", True),
        ("Thesis Project Software", "", True),
        ("Software Engineer", "3+ years of experience required", True),
        ("Software Engineer", "2 years experience", False),
        ("Software Engineer", "", False),
        ("Junior Software Engineer", "", False),
        ("Senior Software Engineer", "", True),
        ("Student Helper AI test", "", True),
        ("Studentische Hilfskraft", "", True),
        ("Student Management System Developer", "", False),
        ("Professor in Aerospace Policy", "", True),
        ("Juniorprofessorin Robotik", "", True),
        ("Researcher at the Professorship of Robotics", "", False),
        ("Product Engineer II - 3D Reality Mapping (m/f/d)", "", True),
        ("Software Developer III", "", True),
        ("Software Engineer I", "", False),
        ("Engineer, Phase II Studies", "", False),
        ("Developer 3D Graphics", "", False),
    ],
)
def test_is_entry_level_blocked(title, desc, expected):
    assert is_entry_level_blocked(title, desc) is expected


# --- permit_phrase ---
@pytest.mark.parametrize(
    "text",
    [
        "Valid work permit required",
        "Unrestricted work permit",
        "Gültige Arbeitserlaubnis erforderlich",
        "Unbeschränkte Arbeitserlaubnis",
        "valid EU work permit",
    ],
)
def test_permit_phrase_detected(text):
    assert permit_phrase(text) is not None


def test_permit_phrase_none():
    assert permit_phrase("No visa sponsorship available") is None
    assert permit_phrase("") is None


@pytest.mark.parametrize(
    "loc",
    [
        "Berlin",
        "Berlin, DE",
        "Frankfurt am Main",
        "Dorsten, Nordrhein-Westfalen, Deutschland",
        "Germany",
        "",
        "Beckingen",
        "DE-Berlin",
        "Bad Homburg vor der Höhe",
    ],
)
def test_in_germany_keeps_german_and_unknown(loc):
    assert in_location(loc, "Germany") is True


@pytest.mark.parametrize(
    "loc",
    [
        "Amsterdam",
        "France (Remote)",
        "Basel, Basel-Stadt, Switzerland",
        "London, UK",
        "Frankfurt am Main, Allemagne X, Netherlands",
        "Remote / UK",
        "London | Hybrid",
        "London; Remote",
        "Remote or London",
        "Spain/Portugal/Remote",
        "US",
        "Detroit, MI - Hybrid",
        "Linköping",
        "Manila",
        "CH-Bronschhofen",
        "JP-Tokio",
    ],
)
def test_in_germany_drops_foreign(loc):
    assert in_location(loc, "Germany") is False


@pytest.mark.parametrize(
    "loc,wanted",
    [
        ("München, Bayern", "Munich"),
        ("Munich, Germany", "München"),
        ("Köln", "Cologne"),
        ("Nuremberg", "Nürnberg"),
    ],
)
def test_in_city_in_either_spelling(loc, wanted):
    assert in_location(loc, wanted) is True


@pytest.mark.parametrize("loc", ["Munich or London", "London / Berlin", "Amsterdam; Hamburg"])
def test_in_germany_keeps_a_job_open_in_germany_or_abroad(loc):
    assert in_location(loc, "Germany") is True


def test_in_city():
    assert in_location("Berlin, Germany", "berlin") is True
    assert in_location("Hamburg", "Berlin") is False
