"""YFinanceProvider against a fake Ticker: no network. See test_provider_yfinance_live.py."""

import datetime as dt
from typing import Any

import pandas as pd
import pytest
from yfinance.exceptions import (
    YFDataException,
    YFPricesMissingError,
    YFRateLimitError,
    YFTzMissingError,
)

from app.domain.market_data import ListingRef
from app.models import CorporateActionType, Exchange, PeriodType, StatementType
from app.providers import (
    ProviderError,
    ProviderUnavailableError,
    SymbolNotFoundError,
    YFinanceProvider,
)
from app.providers.yfinance_provider import yahoo_ticker

NAN = float("nan")
REF = ListingRef(Exchange.NSE, "RELIANCE")


class FakeTicker:
    """Mimics the parts of yfinance.Ticker the provider uses. Values may be exceptions."""

    def __init__(self, **attrs: Any) -> None:
        self.attrs = attrs
        self.history_calls: list[dict[str, Any]] = []
        self.statement_calls: list[tuple[str, str]] = []

    def _get(self, name: str) -> Any:
        value = self.attrs.get(name)
        if isinstance(value, BaseException):
            raise value
        return value

    def history(self, **kwargs: Any) -> Any:
        self.history_calls.append(kwargs)
        return self._get("history")

    @property
    def splits(self) -> Any:
        return self._get("splits")

    @property
    def dividends(self) -> Any:
        return self._get("dividends")

    @property
    def info(self) -> Any:
        return self._get("info")

    @property
    def isin(self) -> Any:
        return self._get("isin")

    def _statement(self, name: str, freq: str) -> Any:
        self.statement_calls.append((name, freq))
        return self.attrs.get(name, {}).get(freq, pd.DataFrame())

    def get_income_stmt(self, freq: str, pretty: bool) -> Any:
        return self._statement("income", freq)

    def get_balance_sheet(self, freq: str, pretty: bool) -> Any:
        return self._statement("balance", freq)

    def get_cashflow(self, freq: str, pretty: bool) -> Any:
        return self._statement("cashflow", freq)


def provider_for(ticker: FakeTicker) -> tuple[YFinanceProvider, list[str]]:
    requested: list[str] = []

    def factory(symbol: str) -> FakeTicker:
        requested.append(symbol)
        return ticker

    return YFinanceProvider(ticker_factory=factory), requested


def history_frame(rows: dict[str, list[float]]) -> pd.DataFrame:
    """A history() frame indexed by midnight Asia/Kolkata timestamps, like yfinance returns."""
    index = pd.DatetimeIndex(pd.to_datetime(list(rows)), name="Date").tz_localize("Asia/Kolkata")
    columns = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
    return pd.DataFrame(list(rows.values()), index=index, columns=columns)


def test_yahoo_ticker_suffixes() -> None:
    assert yahoo_ticker(REF) == "RELIANCE.NS"
    assert yahoo_ticker(ListingRef(Exchange.BSE, "RELIANCE")) == "RELIANCE.BO"


def test_full_history_converts_rows_and_keeps_missing_values_as_none() -> None:
    frame = history_frame(
        {
            "2025-01-02": [10.0, 11.0, 9.5, 10.5, 10.2, 1000.0],
            "2025-01-01": [9.0, 10.0, 8.5, 9.5, 9.2, 2000.0],
            "2025-01-03": [NAN, NAN, NAN, NAN, NAN, NAN],
        }
    )
    ticker = FakeTicker(history=frame)
    provider, requested = provider_for(ticker)

    bars = provider.get_daily_bars(REF)

    assert requested == ["RELIANCE.NS"]
    assert ticker.history_calls == [
        {"interval": "1d", "auto_adjust": False, "actions": False, "period": "max"}
    ]
    assert [bar.date for bar in bars] == [
        dt.date(2025, 1, 1),
        dt.date(2025, 1, 2),
        dt.date(2025, 1, 3),
    ]
    assert (bars[0].open, bars[0].close, bars[0].adj_close, bars[0].volume) == (9.0, 9.5, 9.2, 2000)
    assert isinstance(bars[0].volume, int)
    last = bars[2]
    assert (last.open, last.high, last.low, last.close, last.adj_close, last.volume) == (None,) * 6


def test_range_request_makes_end_inclusive() -> None:
    frame = history_frame({"2025-01-02": [1, 1, 1, 1, 1, 1], "2025-01-03": [2, 2, 2, 2, 2, 2]})
    ticker = FakeTicker(history=frame)
    provider, _ = provider_for(ticker)

    bars = provider.get_daily_bars(REF, start=dt.date(2025, 1, 2), end=dt.date(2025, 1, 2))

    assert ticker.history_calls[0]["start"] == dt.date(2025, 1, 2)
    assert ticker.history_calls[0]["end"] == dt.date(2025, 1, 3)
    assert [bar.date for bar in bars] == [dt.date(2025, 1, 2)]  # extra rows are trimmed


def test_empty_range_returns_no_bars_but_empty_history_is_not_found() -> None:
    missing = YFPricesMissingError("RELIANCE.NS", "1d 2024-11-02 -> 2024-11-04")
    provider, _ = provider_for(FakeTicker(history=missing))

    assert provider.get_daily_bars(REF, start=dt.date(2024, 11, 2)) == []
    with pytest.raises(SymbolNotFoundError):
        provider.get_daily_bars(REF)


class FakeHTTPError(OSError):
    """Shaped like curl_cffi's HTTPError: carries a response with a status code."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP Error {status_code}")
        self.response = type("Response", (), {"status_code": status_code})()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (YFTzMissingError("NOPE.NS"), SymbolNotFoundError),
        (FakeHTTPError(404), SymbolNotFoundError),
        (FakeHTTPError(429), ProviderUnavailableError),
        (FakeHTTPError(503), ProviderUnavailableError),
        (FakeHTTPError(401), ProviderError),
        (YFRateLimitError(), ProviderUnavailableError),
        (ConnectionError("connection reset"), ProviderUnavailableError),
        (YFDataException("malformed"), ProviderError),
    ],
)
def test_errors_are_translated(error: Exception, expected: type[ProviderError]) -> None:
    provider, _ = provider_for(FakeTicker(history=error, info=error))

    with pytest.raises(expected) as raised:
        provider.get_daily_bars(REF)
    assert type(raised.value) is expected
    assert raised.value.__cause__ is error
    with pytest.raises(expected):
        provider.get_profile(REF)


def test_corporate_actions_are_dated_sorted_and_positive() -> None:
    def series(values: dict[str, float]) -> pd.Series:
        index = pd.DatetimeIndex(pd.to_datetime(list(values)) + pd.Timedelta(hours=9, minutes=15))
        return pd.Series(list(values.values()), index=index.tz_localize("Asia/Kolkata"))

    ticker = FakeTicker(
        splits=series({"2024-10-28": 2.0, "2017-09-07": 2.0, "2020-01-01": 0.0}),
        dividends=series({"2024-08-19": 10.0, "2023-08-21": NAN}),
    )
    provider, _ = provider_for(ticker)

    actions = provider.get_corporate_actions(REF)

    assert [(a.ex_date, a.action_type, a.value) for a in actions] == [
        (dt.date(2017, 9, 7), CorporateActionType.SPLIT, 2.0),
        (dt.date(2024, 8, 19), CorporateActionType.DIVIDEND, 10.0),
        (dt.date(2024, 10, 28), CorporateActionType.SPLIT, 2.0),
    ]


def test_profile_maps_info_and_validates_isin() -> None:
    info = {
        "longName": "Reliance Industries Limited",
        "shortName": "RELIANCE INDUSTRIES LTD",
        "sector": "Energy",
        "industry": "Oil & Gas Refining & Marketing",
        "financialCurrency": "INR",
        "isin": None,
    }
    provider, _ = provider_for(FakeTicker(info=info, isin="-"))
    profile = provider.get_profile(REF)
    assert (profile.name, profile.sector, profile.isin, profile.currency) == (
        "Reliance Industries Limited",
        "Energy",
        None,
        "INR",
    )

    provider, _ = provider_for(FakeTicker(info=info, isin="ine002a01018"))
    assert provider.get_profile(REF).isin == "INE002A01018"

    provider, _ = provider_for(FakeTicker(info=info, isin=ConnectionError("down")))
    assert provider.get_profile(REF).isin is None  # ISIN lookup is best effort

    short_only = {"shortName": "RELIANCE INDUSTRIES LTD", "sector": "  "}
    provider, _ = provider_for(FakeTicker(info=short_only, isin="-"))
    profile = provider.get_profile(REF)
    assert (profile.name, profile.sector, profile.currency) == (
        "RELIANCE INDUSTRIES LTD",
        None,
        "INR",
    )


def test_profile_without_a_name_is_not_found() -> None:
    provider, _ = provider_for(FakeTicker(info={"trailingPegRatio": None}))
    with pytest.raises(SymbolNotFoundError):
        provider.get_profile(REF)


def test_statements_cover_all_statements_and_frequencies() -> None:
    fy24, fy25 = pd.Timestamp("2024-03-31"), pd.Timestamp("2025-03-31")
    income = pd.DataFrame(
        {fy25: [9.6e12, NAN], fy24: [9.0e12, 7.0e11]}, index=["TotalRevenue", "NetIncome"]
    )
    quarterly_bs = pd.DataFrame({pd.Timestamp("2025-09-30"): [1.9e13]}, index=["TotalAssets"])
    ticker = FakeTicker(
        info={"financialCurrency": "INR"},
        income={"yearly": income},
        balance={"quarterly": quarterly_bs},
    )
    provider, _ = provider_for(ticker)

    items = provider.get_statements(REF)

    assert sorted(ticker.statement_calls) == sorted(
        (name, freq)
        for name in ("income", "balance", "cashflow")
        for freq in ("yearly", "quarterly")
    )
    by_key = {(i.statement, i.period_type, i.period_end, i.line_item): i for i in items}
    assert len(items) == 5
    assert (
        by_key[
            (StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "TotalRevenue")
        ].value
        == 9.6e12
    )
    assert (
        by_key[(StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "NetIncome")].value
        is None
    )
    bs = by_key[
        (StatementType.BALANCE_SHEET, PeriodType.QUARTERLY, dt.date(2025, 9, 30), "TotalAssets")
    ]
    assert (bs.value, bs.currency) == (1.9e13, "INR")
