"""Tests for the englishjobs.de source (synthetic markdown, no network)."""

import datetime as dt
from unittest.mock import patch

import pytest

from germany_jobs_mcp.http import HttpError, fetch
from germany_jobs_mcp.sources import englishjobs

TODAY = dt.date.today()
LLMS = "## Allowed Locations\nCities:\n- `muenchen` # Munich\n- `koeln` # Cologne\n\n## Allowed Languages\n- `german`\n"


def block(key, title="Python *Developer*", day=TODAY, extra="", snippet="We are looking for a developer."):
    return (
        f"[### {title}](/clickout/{key}?ql=q&sig=abc)\n\n* Acme *Tools* GmbH\n* Ulm\n* {day:%B} {day.day}\n{extra}\n"
        f"{snippet}\n\nreport problem\n\n"
    )


def page(*blocks):
    return "# 3 python jobs\n\nsorted by: newest\n\n" + "".join(blocks)


def serve(*pages, urls=None):
    def fake(url, **kw):
        if url.endswith("llms.txt"):
            return LLMS
        if urls is not None:
            urls.append(url)
        n = int(url.rsplit("=", 1)[1])
        return pages[n - 1] if n <= len(pages) else page()

    return patch.object(englishjobs, "fetch", fake)


def test_parses_a_result():
    with serve(page(block("a1b2", extra="* part-time\n"))):
        (job,) = englishjobs.search("python", entry_level=False).jobs
    assert job.id == "englishjobs:acme-tools-gmbh:a1b2"
    assert job.title == "Python Developer"
    assert job.company == "Acme Tools GmbH"
    assert job.location == "Ulm"
    assert job.posted == TODAY
    assert job.date_origin == "aggregator"
    assert job.url == "https://englishjobs.de/clickout/a1b2?ql=q&sig=abc"
    assert job.german_required is None  # a snippet that says nothing proves nothing
    assert job.years_asked is None


@pytest.mark.parametrize("name", ["Telekommunikation Karriere", "IT & Internet Karriere"])
def test_category_is_not_passed_off_as_the_company(name):
    body = page(block("a1").replace("Acme *Tools* GmbH", name))
    with serve(body):
        (job,) = englishjobs.search("python", entry_level=False).jobs
    assert job.company == f"Unknown (listed as {name})"


def test_requirement_in_snippet_is_flagged():
    snippet = "Fluent German is required. 5+ years of experience."
    with serve(page(block("a1", snippet=snippet))):
        (job,) = englishjobs.search("python", english_only=False, entry_level=False).jobs
    assert job.german_required is True
    assert job.years_asked == 5


def test_date_in_the_future_belongs_to_last_year():
    tomorrow = TODAY + dt.timedelta(days=1)
    rows = englishjobs.parse(page(block("a1", day=tomorrow)), TODAY)
    assert rows[0]["posted"].year == tomorrow.year - 1


def test_alternative_jobs_are_not_results():
    body = "# x jobs\n\nNo jobs currently available\n\nAlternative jobs in Germany\n\n" + block("a1")
    assert englishjobs.parse(body, TODAY) == []


def test_filters_old_and_senior():
    old = TODAY - dt.timedelta(days=30)
    with serve(page(block("a1", title="Senior Python Developer"), block("a2"), block("a3", title="Tester", day=old))):
        result = englishjobs.search("python")
    assert [j.id.split(":")[-1] for j in result.jobs] == ["a2"]
    assert result.dropped == {"entry_level": 1, "date": 1}
    assert result.fetched_count == 3


def test_repeated_ad_is_kept_once():
    with serve(page(block("a1"), block("a2"))):
        assert len(englishjobs.search("python").jobs) == 1


def in_town(key, town, **kw):
    return block(key, **kw).replace("* Ulm", f"* {town}")


def test_one_ad_listed_for_several_towns_is_one_job():
    with serve(page(block("a1"), in_town("a2", "Dachau"), in_town("a3", "Germering"))):
        (job,) = englishjobs.search("python").jobs
    assert (job.location, job.also_in) == ("Ulm", ["Dachau", "Germering"])


def test_towns_found_by_another_role_are_added():
    def fake(url, **kw):
        town = "Dachau" if "/tester?" in url else "Ulm"
        return page(in_town(town, town, snippet="QA and tester duties.")) if url.endswith("page=1") else page()

    with patch.object(englishjobs, "fetch", fake):
        (job,) = englishjobs.search("qa OR tester", entry_level=False).jobs
    assert (job.location, job.also_in) == ("Ulm", ["Dachau"])


@pytest.mark.parametrize(
    "second",
    [
        in_town("a2", "Dachau", day=TODAY - dt.timedelta(days=1)),
        in_town("a2", "Dachau", title="Java Python Developer"),
    ],
)
def test_another_day_or_title_stays_a_second_job(second):
    with serve(page(block("a1"), second)):
        assert len(englishjobs.search("python").jobs) == 2


def test_unnamed_companies_in_two_towns_stay_two_jobs():
    unnamed = "IT & Internet Karriere"
    body = page(block("a1"), in_town("a2", "Dachau")).replace("Acme *Tools* GmbH", unnamed)
    with serve(body):
        assert len(englishjobs.search("python").jobs) == 2


def distinct(number):
    """A page of 20 ads that are all different and do not match the query."""
    return page(*(block(f"p{number}n{i}", title=f"Welder {number}-{i}", snippet="Weld pipes.") for i in range(20)))


def copies(number):
    """A page filled by one ad, listed for 20 towns."""
    return page(*(in_town(f"p{number}n{i}", f"Town{number}x{i}", title="Cook", snippet="Cook.") for i in range(20)))


def numbers(urls):
    return [int(url.rsplit("=", 1)[1]) for url in urls]


@pytest.mark.parametrize(
    "pages,read,why",
    [
        ([distinct(n) for n in range(12)], [1, 2, 3, 4, 5], "stopped after 100 different ads"),
        (
            [copies(n) for n in range(3)] + [distinct(n) for n in range(9)],
            [1, 2, 3, 5, 6, 7, 8, 9],
            "stopped after 101 different ads",
        ),
        ([copies(n) for n in range(30)], [1, 2, 3, 5, 9, 13, 17, 21, 25, 29], "page cap 10 reached"),
    ],
    ids=["all different", "copies first", "only copies"],
)
def test_copies_do_not_use_up_the_pages(pages, read, why):
    urls = []
    with serve(*pages, urls=urls):
        result = englishjobs.search("python")
    assert numbers(urls) == read
    assert result.failures[-1].reason == f"{why}; older ads not checked"


@pytest.mark.parametrize("roles,each", [(2, 10), (3, 8), (5, 5)])
def test_several_roles_share_the_requests(roles, each):
    urls = []
    with serve(*(copies(n) for n in range(40)), urls=urls):
        englishjobs.search(" OR ".join(f"role{n}" for n in range(roles)))
    assert len(urls) == roles * each


def test_ads_after_a_long_run_of_copies_are_found_and_the_gap_is_reported():
    pages = [copies(n) for n in range(19)] + [page(block("hit"))] * 6
    with serve(*pages):
        result = englishjobs.search("python")
    assert [job.title for job in result.jobs] == ["Python Developer"]
    assert "skipped" in result.failures[0].reason


@pytest.mark.parametrize(
    "query,location,path",
    [
        ("c++ developer", "Germany", "/jobs/c%2B%2B%20developer?"),
        ("a/b", "", "/jobs/a%2Fb?"),
        ("python", "Munich", "/in/muenchen/python?"),
        ("", "Cologne", "/in/koeln?"),
        ("python", "koeln", "/in/koeln/python?"),
    ],
)
def test_urls(query, location, path):
    urls = []
    with serve(page(), urls=urls):
        englishjobs.search(query, location)
    assert path in urls[0]
    assert "format=md" in urls[0]


@pytest.mark.parametrize("query,location,word", [("", "Germany", "query"), ("python", "Atlantis", "location")])
def test_unsupported_search_is_reported(query, location, word):
    urls = []
    with serve(page(), urls=urls):
        result = englishjobs.search(query, location)
    assert urls == []
    assert word in result.failures[0].reason


def test_failure_is_reported():
    with patch.object(englishjobs, "fetch", side_effect=HttpError("boom")):
        assert englishjobs.search("python").failures[0].source == "englishjobs"


def test_changed_page_is_reported_not_empty():
    with serve("<html>new design</html>"):
        assert "layout" in englishjobs.search("python").failures[0].reason


@pytest.mark.parametrize(
    "path", ["clickout/1", "clickout_alt/1", "subredirect/1", "clickredirect/1", "inboud/1", "_debug/1", "_verify/1"]
)
def test_paths_blocked_by_robots_are_never_fetched(path):
    with pytest.raises(HttpError, match="blocked path"):
        fetch(f"https://englishjobs.de/{path}")


def test_each_role_is_searched_and_results_are_not_repeated():
    urls = []
    with serve(page(block("a1", snippet="QA and tester duties.")), urls=urls):
        result = englishjobs.search("qa OR tester", entry_level=False)
    assert {u.split("/jobs/")[1].split("?")[0] for u in urls} == {"qa", "tester"}
    assert len(result.jobs) == 1


def test_result_without_the_query_in_title_or_snippet_is_dropped():
    body = page(
        block("a1", title="Orbital Welder", snippet="Weld pipes."),
        block("a2", title="QA Engineer", snippet="Check releases."),
        block("a3", title="Engineer", snippet="You will own QA for our app."),
    )
    with serve(body):
        result = englishjobs.search("qa", entry_level=False)
    assert [job.title for job in result.jobs] == ["QA Engineer", "Engineer"]
    assert result.dropped["query"] == 1


def test_words_far_apart_in_the_snippet_are_not_enough():
    body = page(
        block("a1", title="Metallurgist", snippet="Analyze test results and explore automation."),
        block("a2", title="Engineer", snippet="You will build test automation."),
        block("a3", title="Automation Test Engineer", snippet="Join us."),
    )
    with serve(body):
        result = englishjobs.search("test automation", entry_level=False)
    assert [job.title for job in result.jobs] == ["Engineer", "Automation Test Engineer"]
