import datetime as dt

import pytest

from app.analytics.prices import (
    ChartPeriod,
    PriceBar,
    PriceInterval,
    resample_bars,
    resolve_date_window,
)
from app.domain.market_data import DailyBar


def _bar(
    day: dt.date,
    *,
    open: float | None = 100.0,
    high: float | None = 105.0,
    low: float | None = 95.0,
    close: float | None = 102.0,
    adj_close: float | None = 101.0,
    volume: int | None = 1000,
) -> DailyBar:
    return DailyBar(
        date=day,
        open=open,
        high=high,
        low=low,
        close=close,
        adj_close=adj_close,
        volume=volume,
    )


# resolve_date_window ----------------------------------------------------------------------


def test_empty_history_returns_empty_window() -> None:
    window = resolve_date_window(None, None)
    assert window.period == ChartPeriod.ONE_YEAR
    assert window.effective_start is None
    assert window.effective_end is None
    assert window.truncated is False


@pytest.mark.parametrize(
    ("period", "expected_start"),
    [
        (ChartPeriod.ONE_WEEK, dt.date(2026, 12, 10)),
        (ChartPeriod.ONE_MONTH, dt.date(2026, 11, 17)),
        (ChartPeriod.THREE_MONTHS, dt.date(2026, 9, 17)),
        (ChartPeriod.SIX_MONTHS, dt.date(2026, 6, 17)),
        (ChartPeriod.ONE_YEAR, dt.date(2025, 12, 17)),
        (ChartPeriod.THREE_YEARS, dt.date(2023, 12, 17)),
        (ChartPeriod.FIVE_YEARS, dt.date(2021, 12, 17)),
        (ChartPeriod.TEN_YEARS, dt.date(2016, 12, 17)),
        (ChartPeriod.MAX, dt.date(2010, 1, 4)),
    ],
)
def test_preset_periods_anchor_to_latest_bar(period: ChartPeriod, expected_start: dt.date) -> None:
    first = dt.date(2010, 1, 4)
    last = dt.date(2026, 12, 17)

    window = resolve_date_window(first, last, period=period)

    assert window.period == period
    assert window.requested_start == expected_start
    assert window.requested_end == last
    assert window.effective_start == expected_start
    assert window.effective_end == last
    assert window.truncated is False


def test_leap_day_anchor_handles_one_year_offset() -> None:
    window = resolve_date_window(
        dt.date(2020, 1, 1),
        dt.date(2024, 2, 29),
        period=ChartPeriod.ONE_YEAR,
    )
    assert window.requested_start == dt.date(2023, 2, 28)
    assert window.effective_start == dt.date(2023, 2, 28)
    assert window.truncated is False


def test_short_history_marks_longer_period_as_truncated() -> None:
    first = dt.date(2026, 10, 1)
    last = dt.date(2026, 12, 17)

    window = resolve_date_window(first, last, period=ChartPeriod.ONE_YEAR)

    assert window.requested_start == dt.date(2025, 12, 17)
    assert window.effective_start == first
    assert window.effective_end == last
    assert window.truncated is True


def test_custom_range_clamps_and_flags_truncation() -> None:
    first = dt.date(2024, 1, 1)
    last = dt.date(2026, 12, 17)

    in_bounds = resolve_date_window(
        first, last, start=dt.date(2025, 1, 1), end=dt.date(2025, 6, 30)
    )
    assert in_bounds.period == ChartPeriod.CUSTOM
    assert in_bounds.effective_start == dt.date(2025, 1, 1)
    assert in_bounds.effective_end == dt.date(2025, 6, 30)
    assert in_bounds.truncated is False

    too_early = resolve_date_window(
        first, last, period=ChartPeriod.CUSTOM, start=dt.date(2020, 1, 1)
    )
    assert too_early.effective_start == first
    assert too_early.effective_end == last
    assert too_early.truncated is True

    disjoint = resolve_date_window(
        first, last, start=dt.date(2020, 1, 1), end=dt.date(2020, 12, 31)
    )
    assert disjoint.effective_start is None
    assert disjoint.effective_end is None
    assert disjoint.truncated is True


def test_invalid_window_combinations_raise_value_error() -> None:
    first, last = dt.date(2024, 1, 1), dt.date(2026, 12, 17)

    with pytest.raises(ValueError, match="Cannot combine"):
        resolve_date_window(first, last, period=ChartPeriod.ONE_YEAR, start=dt.date(2025, 1, 1))

    with pytest.raises(ValueError, match="on or before"):
        resolve_date_window(first, last, start=dt.date(2026, 1, 1), end=dt.date(2025, 1, 1))

    with pytest.raises(ValueError, match="Custom period requires"):
        resolve_date_window(first, last, period=ChartPeriod.CUSTOM)


# resample_bars ----------------------------------------------------------------------------


def test_resample_empty_returns_empty() -> None:
    assert resample_bars([], PriceInterval.DAILY) == []
    assert resample_bars([], PriceInterval.WEEKLY) == []
    assert resample_bars([], PriceInterval.MONTHLY) == []


def test_daily_passthrough_sorts_and_preserves_none() -> None:
    d1, d2 = dt.date(2026, 12, 14), dt.date(2026, 12, 15)
    bars = resample_bars(
        [_bar(d2, close=110.0, volume=None), _bar(d1, open=None, close=105.0, volume=500)],
        PriceInterval.DAILY,
    )
    assert bars == [
        PriceBar(d1, open=None, high=105.0, low=95.0, close=105.0, adj_close=101.0, volume=500),
        PriceBar(d2, open=100.0, high=105.0, low=95.0, close=110.0, adj_close=101.0, volume=None),
    ]


def test_weekly_resampling_uses_last_trading_day_and_preserves_nulls() -> None:
    # Week 1: Mon Dec 7 - Thu Dec 10 (Fri Dec 11 omitted as holiday)
    # Week 2: skipped (no bars)
    # Week 3: Mon Dec 21 - Tue Dec 22, all volumes None
    raw = [
        _bar(
            dt.date(2026, 12, 10),
            open=108.0,
            high=112.0,
            low=106.0,
            close=111.0,
            adj_close=110.0,
            volume=200,
        ),
        _bar(
            dt.date(2026, 12, 7),
            open=100.0,
            high=105.0,
            low=98.0,
            close=104.0,
            adj_close=103.0,
            volume=100,
        ),
        _bar(
            dt.date(2026, 12, 8),
            open=104.0,
            high=115.0,
            low=94.0,
            close=107.0,
            adj_close=106.0,
            volume=None,
        ),
        _bar(
            dt.date(2026, 12, 21),
            open=None,
            high=120.0,
            low=115.0,
            close=118.0,
            adj_close=118.0,
            volume=None,
        ),
        _bar(
            dt.date(2026, 12, 22),
            open=119.0,
            high=122.0,
            low=117.0,
            close=None,
            adj_close=None,
            volume=None,
        ),
    ]

    weekly = resample_bars(raw, PriceInterval.WEEKLY)

    assert weekly == [
        PriceBar(
            date=dt.date(2026, 12, 10),
            open=100.0,
            high=115.0,
            low=94.0,
            close=111.0,
            adj_close=110.0,
            volume=300,
        ),
        PriceBar(
            date=dt.date(2026, 12, 22),
            open=119.0,
            high=122.0,
            low=115.0,
            close=118.0,
            adj_close=118.0,
            volume=None,
        ),
    ]


def test_monthly_resampling_aggregates_months_and_skips_empty_months() -> None:
    raw = [
        _bar(
            dt.date(2026, 10, 1),
            open=200.0,
            high=210.0,
            low=195.0,
            close=205.0,
            adj_close=202.0,
            volume=1000,
        ),
        _bar(
            dt.date(2026, 10, 30),
            open=206.0,
            high=225.0,
            low=201.0,
            close=220.0,
            adj_close=218.0,
            volume=1500,
        ),
        # November omitted intentionally
        _bar(
            dt.date(2026, 12, 17),
            open=221.0,
            high=230.0,
            low=219.0,
            close=228.0,
            adj_close=228.0,
            volume=None,
        ),
    ]

    monthly = resample_bars(raw, PriceInterval.MONTHLY)

    assert monthly == [
        PriceBar(
            date=dt.date(2026, 10, 30),
            open=200.0,
            high=225.0,
            low=195.0,
            close=220.0,
            adj_close=218.0,
            volume=2500,
        ),
        PriceBar(
            date=dt.date(2026, 12, 17),
            open=221.0,
            high=230.0,
            low=219.0,
            close=228.0,
            adj_close=228.0,
            volume=None,
        ),
    ]
