import pytest

from germany_jobs_mcp.sources import boards

OWN = '[[company]]\nname = "Mine"\nats = "personio"\nslug = "mine-gmbh"\n'


def write(tmp_path, monkeypatch, text):
    path = tmp_path / "mine.toml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(boards.ENV, str(path))


def test_every_packaged_company_is_valid():
    for company in boards.load_companies():
        boards.check_company(company)


def test_own_companies_come_first_and_are_added(tmp_path, monkeypatch):
    packaged = len(boards.load_companies())
    write(tmp_path, monkeypatch, OWN)
    companies = boards.load_companies()
    assert companies[0]["slug"] == "mine-gmbh"
    assert len(companies) == packaged + 1


def test_only_replaces_the_packaged_list(tmp_path, monkeypatch):
    write(tmp_path, monkeypatch, "only = true\n" + OWN)
    assert [c["slug"] for c in boards.load_companies()] == ["mine-gmbh"]


@pytest.mark.parametrize(
    "entry",
    [
        'name = "X"\nats = "workday"\nslug = "x"',
        'name = "X"\nats = "personio"\nslug = "evil.com/"',
        'name = "X"\nats = "greenhouse"\nslug = "../x"',
        'name = "X"\nats = "lever"\nhost = "us"\nslug = "x"',
        'ats = "lever"\nslug = "x"',
        'name = "X"\nats = "lever"\nslug = 5',
    ],
)
def test_bad_entries_are_refused(tmp_path, monkeypatch, entry):
    write(tmp_path, monkeypatch, f"[[company]]\n{entry}\n")
    with pytest.raises(ValueError):
        boards.load_companies()


def test_a_broken_file_is_reported_and_the_search_goes_on(tmp_path, monkeypatch):
    write(tmp_path, monkeypatch, "not toml [")
    monkeypatch.setattr(boards, "fetch_board", lambda company: [])
    monkeypatch.setattr(boards, "cache_age", lambda url: None)
    result = boards.search()
    assert [f.source for f in result.failures] == ["boards:own list"]
