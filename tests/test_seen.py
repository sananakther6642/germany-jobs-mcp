import datetime as dt

from germany_jobs_mcp import seen
from germany_jobs_mcp.models import Job, SearchResult
from germany_jobs_mcp.sources import boards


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


def test_a_merged_ad_is_not_new_when_another_of_its_towns_comes_first():
    first, again = job(1), job(2)
    first.location, first.also_in = "Ulm", ["Dachau"]
    again.location, again.also_in = "Dachau", ["Ulm"]
    run([first])
    assert run([again], new_only=True).jobs == []


def test_a_broken_history_file_is_ignored():
    run([job(1)])
    seen.path().write_text("not json", encoding="utf-8")
    assert [j.new for j in run([job(1)]).jobs] == [True]


def long_link(number):
    ad = job(number, title=f"Tester {number}")
    ad.source, ad.url = "englishjobs", "https://englishjobs.de/clickout/" + "x" * 1_968  # 2,000 characters
    return ad


def test_only_so_many_long_links_go_in_one_answer():
    ads = [long_link(n) for n in range(15)] + [job(99, "Other")]
    result = run(ads)
    assert [j.title for j in result.jobs] == [f"Tester {n}" for n in range(10)] + ["Other"]
    assert result.failures[0].source == "englishjobs"
    assert result.failures[0].reason.startswith("5 more jobs left out")
    # the ones left out were not remembered, so they come next
    assert [j.title for j in run(ads, new_only=True).jobs] == [f"Tester {n}" for n in range(10, 15)]


def test_a_short_answer_leaves_nothing_out():
    result = run([long_link(n) for n in range(10)])
    assert (len(result.jobs), result.failures) == (10, [])


def test_a_long_link_listed_as_a_second_link_is_not_sent():
    ad = job(1)
    ad.also_on = [
        {"source": "arbeitnow", "url": "https://example.org/2"},
        {"source": "englishjobs", "url": "x" * 2_000},
    ]
    (result,) = run([ad]).jobs
    assert result.also_on == [{"source": "arbeitnow", "url": "https://example.org/2"}, {"source": "englishjobs"}]


def test_new_only_looks_past_the_first_fifty_matches(monkeypatch):
    today = dt.date.today()
    ads = [
        {
            "key": n,
            "title": f"Developer {n}",
            "location": "Berlin",
            "posted": today,
            "url": f"https://example.org/{n}",
            "description": "Build things.",
        }
        for n in range(120)
    ]
    monkeypatch.setattr(boards, "fetch_board", lambda company: ads)
    monkeypatch.setattr(boards, "cache_age", lambda url: 0)
    companies = [{"name": "Acme", "ats": "personio", "slug": "acme"}]

    def search(most):
        return boards.search(limit=most, companies=companies)

    returned = []
    for _ in range(3):
        returned += [job.title for job in seen.search(search, 50, True).jobs]
    assert len(returned) == len(set(returned)) == 120
