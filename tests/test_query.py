import pytest

from germany_jobs_mcp.sources.common import alternatives, matches_query, title_match

GERMAN = "Wir suchen für unser Team eine Person mit Freude an der Arbeit und der Entwicklung von Software."


@pytest.mark.parametrize(
    ("text", "query", "expected"),
    [
        ("Test Engineer", "test", True),
        ("Use the latest tools", "test", False),
        ("C++ developer", "c++", True),
        ("We use C# daily", "c#", True),
        ("We use ASP.NET", ".net", True),
        ("Objective-C only", "c++", False),
        ("QA Engineer", "QA OR test automation", True),
        ("Test Automation Engineer", "QA OR test automation", True),
        ("Test Engineer", "QA OR test automation", False),
        ("Anything", "", True),
    ],
)
def test_matches_query(text, query, expected):
    assert matches_query(text, "", query) is expected


def test_long_words_match_inside_german_compounds_in_german_ads():
    assert matches_query("Softwareentwickler", GERMAN, "software")


def test_title_match_ignores_empty_query():
    assert title_match("QA Engineer", "qa")
    assert not title_match("QA Engineer", "")


def test_alternatives_splits_on_capital_or_only():
    assert alternatives("QA OR test automation") == ["QA", "test automation"]
    assert alternatives("research or development") == ["research or development"]
    assert alternatives("") == [""]
