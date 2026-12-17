"""Price series analytics: chart period date windows and OHLCV resampling.

All functions here are pure and database-free so they can be tested and reused independently
of SQLAlchemy models.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import pandas as pd

from app.repositories._values import clean_float, clean_int


class PriceInterval(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class ChartPeriod(StrEnum):
    MAX = "MAX"
    TEN_YEARS = "10Y"
    FIVE_YEARS = "5Y"
    THREE_YEARS = "3Y"
    ONE_YEAR = "1Y"
    SIX_MONTHS = "6M"
    THREE_MONTHS = "3M"
    ONE_MONTH = "1M"
    ONE_WEEK = "1W"
    CUSTOM = "custom"


_PERIOD_OFFSETS: dict[ChartPeriod, pd.DateOffset] = {
    ChartPeriod.TEN_YEARS: pd.DateOffset(years=10),
    ChartPeriod.FIVE_YEARS: pd.DateOffset(years=5),
    ChartPeriod.THREE_YEARS: pd.DateOffset(years=3),
    ChartPeriod.ONE_YEAR: pd.DateOffset(years=1),
    ChartPeriod.SIX_MONTHS: pd.DateOffset(months=6),
    ChartPeriod.THREE_MONTHS: pd.DateOffset(months=3),
    ChartPeriod.ONE_MONTH: pd.DateOffset(months=1),
    ChartPeriod.ONE_WEEK: pd.DateOffset(weeks=1),
}

_RESAMPLE_RULES: dict[PriceInterval, str] = {
    PriceInterval.WEEKLY: "W-FRI",
    PriceInterval.MONTHLY: "ME",
}

_NUMERIC_COLUMNS = ("open", "high", "low", "close", "adj_close", "volume")


class PriceBarLike(Protocol):
    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


@dataclass(frozen=True, slots=True)
class PriceBar:
    """One daily, weekly or monthly OHLCV bar. Missing values stay None, never zero."""

    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


@dataclass(frozen=True, slots=True)
class DateRangeWindow:
    """Resolved inclusive [effective_start, effective_end] window anchored to latest history."""

    period: ChartPeriod
    requested_start: dt.date | None
    requested_end: dt.date | None
    effective_start: dt.date | None
    effective_end: dt.date | None
    truncated: bool


def resolve_date_window(
    first_date: dt.date | None,
    last_date: dt.date | None,
    *,
    period: ChartPeriod | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> DateRangeWindow:
    """Resolve a preset chart period or custom [start, end] range against available history.

    Preset periods are anchored to `last_date` (the stock's latest stored bar) rather than
    wall-clock today. When the requested start precedes `first_date`, `truncated` is True and
    `effective_start` clamps to `first_date`.
    """
    if start is not None or end is not None:
        if period is not None and period != ChartPeriod.CUSTOM:
            raise ValueError(
                "Cannot combine a preset 'period' with 'start' or 'end'; "
                "omit 'period' or pass period='custom'."
            )
        if start is not None and end is not None and start > end:
            raise ValueError("'start' must be on or before 'end'.")
        resolved_period = ChartPeriod.CUSTOM
    else:
        if period == ChartPeriod.CUSTOM:
            raise ValueError("Custom period requires at least 'start' or 'end'.")
        resolved_period = period or ChartPeriod.ONE_YEAR

    if first_date is None or last_date is None:
        return DateRangeWindow(
            period=resolved_period,
            requested_start=start,
            requested_end=end,
            effective_start=None,
            effective_end=None,
            truncated=False,
        )

    if resolved_period == ChartPeriod.CUSTOM:
        req_start = start if start is not None else first_date
        req_end = end if end is not None else last_date
        truncated = req_start < first_date
        eff_start = max(req_start, first_date)
        eff_end = min(req_end, last_date)
        if eff_start > eff_end:
            return DateRangeWindow(
                period=resolved_period,
                requested_start=req_start,
                requested_end=req_end,
                effective_start=None,
                effective_end=None,
                truncated=truncated,
            )
        return DateRangeWindow(
            period=resolved_period,
            requested_start=req_start,
            requested_end=req_end,
            effective_start=eff_start,
            effective_end=eff_end,
            truncated=truncated,
        )

    if resolved_period == ChartPeriod.MAX:
        return DateRangeWindow(
            period=resolved_period,
            requested_start=first_date,
            requested_end=last_date,
            effective_start=first_date,
            effective_end=last_date,
            truncated=False,
        )

    offset = _PERIOD_OFFSETS[resolved_period]
    req_start = (pd.Timestamp(last_date) - offset).date()
    req_end = last_date
    return DateRangeWindow(
        period=resolved_period,
        requested_start=req_start,
        requested_end=req_end,
        effective_start=max(req_start, first_date),
        effective_end=last_date,
        truncated=req_start < first_date,
    )


def resample_bars(bars: Sequence[PriceBarLike], interval: PriceInterval) -> list[PriceBar]:
    """Return daily bars as-is or resample them into weekly/monthly OHLCV bars.

    Resampled bars are labeled by the last actual trading date inside each bucket and drop
    buckets with no trading days. Volume sums with min_count=1 so an all-NULL bucket stays None.
    """
    if not bars:
        return []

    ordered = sorted(bars, key=lambda bar: bar.date)
    if interval == PriceInterval.DAILY:
        return [
            PriceBar(
                date=bar.date,
                open=clean_float(bar.open),
                high=clean_float(bar.high),
                low=clean_float(bar.low),
                close=clean_float(bar.close),
                adj_close=clean_float(bar.adj_close),
                volume=clean_int(bar.volume),
            )
            for bar in ordered
        ]

    frame = pd.DataFrame(
        {
            "trading_date": [bar.date for bar in ordered],
            "open": [bar.open for bar in ordered],
            "high": [bar.high for bar in ordered],
            "low": [bar.low for bar in ordered],
            "close": [bar.close for bar in ordered],
            "adj_close": [bar.adj_close for bar in ordered],
            "volume": [bar.volume for bar in ordered],
        },
        index=pd.DatetimeIndex([bar.date for bar in ordered]),
    )
    for col in _NUMERIC_COLUMNS:
        frame[col] = pd.to_numeric(frame[col], errors="coerce").astype("float64")

    resampler = frame.resample(_RESAMPLE_RULES[interval])
    grouped = resampler.agg(
        {
            "trading_date": "last",
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "adj_close": "last",
            "volume": lambda s: s.sum(min_count=1),
        }
    )
    grouped = grouped.dropna(subset=["trading_date"])

    return [
        PriceBar(
            date=row.trading_date,
            open=clean_float(row.open),
            high=clean_float(row.high),
            low=clean_float(row.low),
            close=clean_float(row.close),
            adj_close=clean_float(row.adj_close),
            volume=clean_int(row.volume),
        )
        for row in grouped.itertuples(index=False)
    ]
