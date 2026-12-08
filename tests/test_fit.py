"""Fit scoring against a profile."""

import datetime as dt
from unittest.mock import patch

import pytest

from germany_jobs_mcp.filters import fit
from germany_jobs_mcp.models import SearchResult
from germany_jobs_mcp.sources import combined
from germany_jobs_mcp.sources.common import build_job

PROFILE = """
skills = ["Python (primary)", "Docker", "CI/CD pipeline design", "C++ (CMake)"]
german = "A2"
years = 0
roles = ["test", "software engineer"]
avoid = ["SAP"]
"""


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "profile.toml"
    path.write_text(PROFILE)
    monkeypatch.setenv(fit.ENV, str(path))
    return path


def job(title="Software Engineer", text="We use Python, Docker and Kubernetes.", key="1"):
    return build_job(
        id=f"boards:acme:{key}",
        title=title,
        company="Acme",
        location="Berlin",
        posted=dt.date.today(),
        date_origin="company",
        source="boards",
        url=f"https://example.org/{key}",
        description=text,
    )


def test_without_a_profile_there_is_no_score(monkeypatch):
    monkeypatch.delenv(fit.ENV, raising=False)
    assert job().fit is None


def test_skill_coverage_and_role_in_the_title(profile):
    scored = job().fit
    assert scored["matched"] == ["docker", "python"] and scored["missing"] == ["kubernetes"]
    assert scored["rules"] == scored["score"] == 65  # 60 * 2/3 for the skills, 25 for the role
    assert scored["penalties"] == [] and scored["semantic"] is None


def test_other_spellings_count_and_part_words_do_not(profile):
    scored = job("Analyst", "Experience with continuous integration, CPP and JavaScript. Go to our site.").fit
    assert scored["matched"] == ["c++", "ci/cd"]
    assert scored["missing"] == ["javascript"]  # not java, and "go" alone is not the language


@pytest.mark.parametrize(
    ("title", "text", "penalty"),
    [
        ("Software Engineer", "Python. Fluent German is required.", "German required"),
        ("Software Engineer", "Python. At least 5 years of experience.", "asks for 5 years"),
        ("Senior Software Engineer", "Python.", "senior title"),
        ("Software Engineer", "Python and SAP.", "avoid: SAP"),
    ],
)
def test_each_penalty(profile, title, text, penalty):
    assert any(penalty in p for p in job(title, text).fit["penalties"])


def test_the_score_stays_between_0_and_100(profile):
    assert job("Senior SAP Lead", "Fluent German is required. 10 years of experience.").fit["score"] == 0


def test_german_is_no_penalty_from_b2(profile):
    profile.write_text(PROFILE.replace('"A2"', '"B2"'))
    assert job(text="Fluent German is required.").fit["penalties"] == []


def run(jobs, **kw):
    empty = SearchResult()
    with (
        patch.object(combined.boards, "search", return_value=SearchResult(jobs=jobs)) as boards,
        patch.object(combined.arbeitnow, "search", return_value=empty),
        patch.object(combined.englishjobs, "search", return_value=empty),
    ):
        return combined.search(**kw), boards


def test_sort_fit_puts_the_best_match_first_and_looks_at_every_ad(profile):
    weak = job("Analyst", "We use Kubernetes.", "1")
    strong = job("Software Engineer", "Python and Docker.", "2")
    result, boards = run([weak, strong], sort="fit", limit=1)
    assert [j.id for j in result.jobs] == ["boards:acme:2"]
    assert boards.call_args.args[5] == combined.MOST


def test_sort_fit_without_a_profile_says_so(monkeypatch):
    monkeypatch.delenv(fit.ENV, raising=False)
    result, _ = run([job()], sort="fit")
    assert result.jobs and fit.ENV in result.failures[0].reason


def test_a_broken_profile_is_reported_and_the_search_still_works(profile):
    profile.write_text("skills = [")
    result, _ = run([job()])
    assert result.jobs[0].fit is None
    assert result.failures[0].source == "profile"


def test_sort_newest_ignores_title_matches():
    old = job("Python Developer", key="1")
    old.posted -= dt.timedelta(days=3)
    new = job("Analyst", "Python.", "2")
    assert [j.id for j in run([old, new], query="python", sort="newest")[0].jobs] == [new.id, old.id]
    assert [j.id for j in run([old, new], query="python")[0].jobs] == [old.id, new.id]


def test_semantic_score_is_mixed_in_when_switched_on(profile, monkeypatch):
    monkeypatch.setenv("GERMAN_JOBS_SEMANTIC", "1")
    # the profile points one way; the first ad points the same way, the second at a right angle

    def vectors(texts):
        return [[0.0, 1.0] if "Kubernetes only" in text else [1.0, 0.0] for text in texts]

    with patch.object(fit, "_embed", vectors):
        result, _ = run([job(key="1"), job("Analyst", "Kubernetes only.", "2")], sort="fit")
    first, second = (j.fit for j in result.jobs)
    assert first["semantic"] == 100 and first["score"] == round(0.7 * first["rules"] + 30)
    assert second["semantic"] == 0 and second["score"] == round(0.7 * second["rules"])


def test_a_missing_semantic_extra_is_reported(profile, monkeypatch):
    monkeypatch.setenv("GERMAN_JOBS_SEMANTIC", "1")

    def missing(texts):
        raise ImportError("No module named 'fastembed'")

    with patch.object(fit, "_embed", missing):
        result, _ = run([job()])
    assert result.jobs[0].fit["semantic"] is None
    assert "germany-jobs-mcp[semantic]" in result.failures[0].reason


def test_sort_newest_also_looks_at_every_ad():
    _, boards = run([], sort="newest", limit=5)
    assert boards.call_args.args[5] == combined.MOST


@pytest.mark.parametrize(
    "line", ['skills = "Python, Docker"', 'roles = "test"', 'avoid = "sales"', "roles = [1]", "years = true"]
)
def test_a_profile_value_of_the_wrong_type_is_refused(profile, line):
    profile.write_text(line)
    with pytest.raises(ValueError):
        fit.profile()


@pytest.mark.parametrize(
    "text",
    [
        "AI is embedded in our everyday work.",
        "You react quickly and help the rest of the team.",
        "We care about reliability, performance and security.",
        "We raised our Series C. Start in Spring 2027.",
        "Express your ideas near the assembly line, with a view out of the windows.",
    ],
)
def test_everyday_words_in_an_ad_are_not_skills(profile, text):
    assert fit.score(job(), text)["missing"] == []


def test_the_same_words_written_as_technologies_still_count(profile):
    text = "C, Spring, React, REST, Express, Embedded, Security, Assembly and Windows."
    assert len(fit.score(job(), text)["missing"]) == 9


def test_a_letter_that_grows_when_lowercased_does_not_hide_later_skills(profile):
    text = "We use React and REST."
    assert fit.score(job(), f"Office in İstanbul. {text}")["missing"] == fit.score(job(), text)["missing"]
