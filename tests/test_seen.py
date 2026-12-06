import datetime as dt

from germany_jobs_mcp import seen
from germany_jobs_mcp.models import Job, SearchResult


def job(key, title="QA Engineer", company="Acme"):
    return Job(
        id=f"boards:acme:{key}",
        title=title,
        company=company,
        location="Berlin",
        posted=dt.date.today(),
        date_origin="company",
        source="boards",
        url="https://example.org",
        ad_language="en",
        german_required=False,
        german_phrase=None,
        years_asked=None,
        seniority="unknown",
        permit_phrase=None,
    )


def run(jobs, new_only=False, limit=25):
    return seen.search(lambda most: SearchResult(jobs=list(jobs)[:most]), limit, new_only)


def test_a_job_is_new_only_the_first_time():
    assert [j.new for j in run([job(1)]).jobs] == [True]
    assert [j.new for j in run([job(1)]).jobs] == [False]


def test_new_only_looks_past_the_limit_and_counts_what_it_hid():
    first, second = job(1, "A"), job(2, "B")
    run([first], limit=1)
    result = run([first, second], new_only=True, limit=1)
    assert [j.title for j in result.jobs] == ["B"]
    assert result.dropped["seen"] == 1


def test_jobs_cut_by_the_limit_stay_new():
    run([job(1, "A"), job(2, "B")], limit=1)
    assert [j.new for j in run([job(2, "B")]).jobs] == [True]


def test_the_same_ad_under_another_id_is_not_new():
    run([job(1)])
    assert [j.new for j in run([job(99)]).jobs] == [False]


def test_a_broken_history_file_is_ignored():
    run([job(1)])
    seen.path().write_text("not json", encoding="utf-8")
    assert [j.new for j in run([job(1)]).jobs] == [True]
