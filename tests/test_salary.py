import time

import pytest

from germany_jobs_mcp.filters.other import salary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Salary: €55,000 - €70,000 plus bonus", "€55,000 - €70,000"),
        ("Jahresgehalt 55.000 € – 65.000 € brutto", "55.000 € – 65.000 €"),
        ("We pay EUR 60,000 per year.", "EUR 60,000"),
        ("Compensation: 60-70k € depending on experience", "60-70k €"),
        ("Gehalt: 50.000 bis 60.000 Euro", "50.000 bis 60.000 Euro"),
        ("annual salary of €65k", "€65k"),
        ("We raised €50,000,000 last year.", None),
        ("Our annual revenue is €200 million.", None),
        ("A learning budget of €2,000 per year.", None),
        ("We manage budgets of €100,000 for clients.", None),
        ("Salary: 15 € per hour", None),
        ("Salary band is $157,000 OTE + 54,000 EUR in equity", None),
        ("", None),
    ],
)
def test_salary(text, expected):
    assert salary(text) == expected


def test_long_hostile_text_is_quick():
    start = time.monotonic()
    salary("salary " + "1." * 100_000 + " " * 100_000 + "€ " * 20_000)
    assert time.monotonic() - start < 2
