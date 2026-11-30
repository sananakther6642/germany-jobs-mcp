"""Calls the real services. Run with: uv run pytest -m live -s"""

import pytest

from germany_jobs_mcp.sources import arbeitnow, boards, englishjobs

pytestmark = pytest.mark.live


@pytest.mark.parametrize(
    "search,kwargs",
    [(boards.search, {}), (arbeitnow.search, {"days": 2}), (englishjobs.search, {"query": "software engineer"})],
    ids=["boards", "arbeitnow", "englishjobs"],
)
def test_source_answers_and_parses(search, kwargs):
    result = search(**kwargs)
    print(f"read {result.fetched_count}, kept {len(result.jobs)}, failures {[f.reason for f in result.failures]}")
    # zero kept jobs is possible and is reported above; reading nothing means the source or its format changed
    assert result.fetched_count > 0
    assert all(j.title and j.company and j.url.startswith("https://") for j in result.jobs)
