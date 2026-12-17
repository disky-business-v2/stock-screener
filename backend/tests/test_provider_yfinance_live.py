"""Live checks against Yahoo Finance. Skipped by default; run with: pytest -m network

They catch changes in yfinance or Yahoo's data that the fake-ticker tests cannot.
"""

import datetime as dt

import pytest

from app.domain.market_data import ListingRef
from app.models import Exchange, StatementType
from app.providers import SymbolNotFoundError, YFinanceProvider

pytestmark = pytest.mark.network

RELIANCE = ListingRef(Exchange.NSE, "RELIANCE")


@pytest.fixture(scope="module")
def provider() -> YFinanceProvider:
    return YFinanceProvider()


def test_daily_bars_for_a_known_week(provider: YFinanceProvider) -> None:
    bars = provider.get_daily_bars(RELIANCE, start=dt.date(2024, 10, 21), end=dt.date(2024, 10, 25))
    assert [bar.date.weekday() for bar in bars] == [0, 1, 2, 3, 4]
    assert all(bar.close and bar.close > 0 for bar in bars)


def test_weekend_range_is_empty(provider: YFinanceProvider) -> None:
    assert (
        provider.get_daily_bars(RELIANCE, start=dt.date(2024, 11, 2), end=dt.date(2024, 11, 3))
        == []
    )


def test_profile_actions_and_statements(provider: YFinanceProvider) -> None:
    assert "Reliance" in provider.get_profile(RELIANCE).name
    assert any(a.ex_date == dt.date(2024, 10, 28) for a in provider.get_corporate_actions(RELIANCE))
    statements = {item.statement for item in provider.get_statements(RELIANCE)}
    assert StatementType.INCOME in statements


def test_unknown_symbol(provider: YFinanceProvider) -> None:
    with pytest.raises(SymbolNotFoundError):
        provider.get_daily_bars(ListingRef(Exchange.NSE, "NOSUCHTICKERXYZ"))
