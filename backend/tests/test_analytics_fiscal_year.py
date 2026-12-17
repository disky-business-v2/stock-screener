import datetime as dt

import pytest

from app.analytics.fiscal_year import (
    FiscalPeriod,
    fiscal_period,
    fiscal_quarter,
    fiscal_year,
    format_fq,
    format_fy,
)


@pytest.mark.parametrize(
    ("day", "expected_fy", "expected_q"),
    [
        (dt.date(2025, 3, 31), 2025, 4),
        (dt.date(2025, 4, 1), 2026, 1),
        (dt.date(2025, 6, 30), 2026, 1),
        (dt.date(2025, 7, 1), 2026, 2),
        (dt.date(2025, 9, 30), 2026, 2),
        (dt.date(2025, 10, 1), 2026, 3),
        (dt.date(2025, 12, 31), 2026, 3),
        (dt.date(2026, 1, 1), 2026, 4),
        (dt.date(2026, 3, 31), 2026, 4),
    ],
)
def test_indian_fiscal_year_and_quarter_boundaries(
    day: dt.date, expected_fy: int, expected_q: int
) -> None:
    assert fiscal_year(day) == expected_fy
    assert fiscal_quarter(day) == expected_q
    fp = fiscal_period(day)
    assert fp == FiscalPeriod(expected_fy, expected_q)


def test_fiscal_period_stepping_and_formatting() -> None:
    q4 = FiscalPeriod(2025, 4)
    assert q4.next_quarter() == FiscalPeriod(2026, 1)
    assert FiscalPeriod(2026, 1).prev_quarter() == q4
    assert q4.format_fy() == "FY2025"
    assert q4.format_fq() == "Q4 FY2025"
    assert format_fy(2026) == "FY2026"
    assert format_fq(2026, 2) == "Q2 FY2026"


def test_invalid_quarter_raises() -> None:
    with pytest.raises(ValueError, match="between 1 and 4"):
        FiscalPeriod(2025, 5)
    with pytest.raises(ValueError, match="between 1 and 4"):
        format_fq(2025, 0)
