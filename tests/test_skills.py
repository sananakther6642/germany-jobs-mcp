"""Skills named in an ad, split by the profile, and the two sort orders."""

import datetime as dt
from unittest.mock import patch

import pytest

from germany_jobs_mcp.filters import skills
from germany_jobs_mcp.models import SearchResult
from germany_jobs_mcp.sources import combined
from germany_jobs_mcp.sources.common import build_job

PROFILE = 'skills = ["Python (primary)", "Docker", "CI/CD pipeline design", "C++ (CMake)"]\n'


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "profile.toml"
    path.write_text(PROFILE)
    monkeypatch.setenv(skills.ENV, str(path))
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


def missing(text):
    return skills.compare("Software Engineer", text)["missing"]


def run(jobs, **kw):
    empty = SearchResult()
    with (
        patch.object(combined.boards, "search", return_value=SearchResult(jobs=jobs)) as boards,
        patch.object(combined.arbeitnow, "search", return_value=empty),
        patch.object(combined.englishjobs, "search", return_value=empty),
    ):
        return combined.search(**kw), boards


def test_without_a_profile_there_are_no_skill_lists(monkeypatch):
    monkeypatch.delenv(skills.ENV, raising=False)
    assert job().skills is None


def test_the_ads_skills_are_split_by_the_profile(profile):
    assert job().skills == {"matched": ["docker", "python"], "missing": ["kubernetes"]}


def test_settings_from_the_old_score_are_ignored(profile):
    profile.write_text(PROFILE + 'german = "A2"\nyears = 0\nroles = ["test"]\navoid = ["SAP"]\n')
    assert job().skills["matched"] == ["docker", "python"]


def test_other_spellings_count_and_part_words_do_not(profile):
    found = job("Analyst", "Experience with continuous integration, CPP and JavaScript. Go to our site.").skills
    assert found["matched"] == ["c++", "ci/cd"]
    assert found["missing"] == ["javascript"]  # not java, and "go" alone is not the language


def test_a_broken_profile_is_reported_and_the_search_still_works(profile):
    profile.write_text("skills = [")
    result, _ = run([job()])
    assert result.jobs[0].skills is None
    assert result.failures[0].source == "profile"


@pytest.mark.parametrize("line", ['skills = "Python, Docker"', "skills = [1]"])
def test_a_skills_value_of_the_wrong_type_is_refused(profile, line):
    profile.write_text(line)
    with pytest.raises(ValueError):
        skills.profile()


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
    assert missing(text) == []


def test_the_same_words_written_as_technologies_still_count(profile):
    assert len(missing("C, Spring, React, REST, Express, Embedded, Security, Assembly and Windows.")) == 9


def test_a_letter_that_grows_when_lowercased_does_not_hide_later_skills(profile):
    text = "We use React and REST."
    assert missing(f"Office in İstanbul. {text}") == missing(text)


def test_sort_newest_ignores_title_matches():
    old = job("Python Developer", key="1")
    old.posted -= dt.timedelta(days=3)
    new = job("Analyst", "Python.", "2")
    assert [j.id for j in run([old, new], query="python", sort="newest")[0].jobs] == [new.id, old.id]
    assert [j.id for j in run([old, new], query="python")[0].jobs] == [old.id, new.id]


def test_sort_newest_looks_at_every_ad():
    _, boards = run([], sort="newest", limit=5)
    assert boards.call_args.args[5] == combined.MOST
