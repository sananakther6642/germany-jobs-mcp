"""Ad text is written by strangers: it must not stall or crash the filters."""

import time

import pytest

from germany_jobs_mcp.filters.german import german_required
from germany_jobs_mcp.filters.other import years_asked


@pytest.mark.parametrize("gap", [" " * 50_000, "\n" * 50_000, "\u2003\t" * 25_000])
def test_long_whitespace_does_not_stall_the_detector(gap):
    start = time.perf_counter()
    german_required(f"deutsch{gap}x")
    assert time.perf_counter() - start < 1


def test_requirement_split_by_long_whitespace_is_still_found():
    assert german_required("Fluent" + " " * 500 + "German is required.") is not None


def test_huge_number_is_ignored():
    assert years_asked("9" * 6000 + " years. At least 4 years.") == 4
