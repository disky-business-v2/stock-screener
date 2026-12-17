import datetime as dt
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.domain.market_data import CompanyProfile, ListingRef
from app.models import CorporateActionType, Exchange, PeriodType, StatementType
from app.providers import (
    FixtureListing,
    FixtureProvider,
    ProviderUnavailableError,
    SymbolNotFoundError,
    YFinanceProvider,
    create_provider,
)

FIXTURES = Path(__file__).parent / "fixtures" / "market_data"
DEMO = ListingRef(Exchange.NSE, "DEMO")


@pytest.fixture
def provider() -> FixtureProvider:
    return FixtureProvider.from_directory(FIXTURES)


def test_loads_profile_bars_actions_and_statements(provider: FixtureProvider) -> None:
    assert provider.get_profile(DEMO).name.startswith("Demo Industries")

    bars = provider.get_daily_bars(DEMO)
    assert [bar.date for bar in bars] == [
        dt.date(2025, 1, 1),
        dt.date(2025, 1, 2),
        dt.date(2025, 1, 3),
        dt.date(2025, 1, 6),
    ]
    assert (bars[2].close, bars[2].volume) == (None, None)

    actions = provider.get_corporate_actions(DEMO)
    assert [a.action_type for a in actions] == [
        CorporateActionType.DIVIDEND,
        CorporateActionType.SPLIT,
    ]

    statements = provider.get_statements(DEMO)
    assert {(s.statement, s.period_type) for s in statements} == {
        (StatementType.INCOME, PeriodType.ANNUAL)
    }
    assert [s.value for s in statements if s.line_item == "NetIncome"] == [None]
    assert all(s.currency == "INR" for s in statements)


def test_date_range_is_inclusive_and_may_be_empty(provider: FixtureProvider) -> None:
    bars = provider.get_daily_bars(DEMO, start=dt.date(2025, 1, 2), end=dt.date(2025, 1, 3))
    assert [bar.date for bar in bars] == [dt.date(2025, 1, 2), dt.date(2025, 1, 3)]
    assert provider.get_daily_bars(DEMO, start=dt.date(2025, 1, 4), end=dt.date(2025, 1, 5)) == []


def test_unknown_listing_raises_symbol_not_found(provider: FixtureProvider) -> None:
    with pytest.raises(SymbolNotFoundError):
        provider.get_daily_bars(ListingRef(Exchange.BSE, "DEMO"))
    with pytest.raises(SymbolNotFoundError):
        provider.get_profile(ListingRef(Exchange.NSE, "NOPE"))


def test_listing_without_bars_has_no_history() -> None:
    provider = FixtureProvider({DEMO: FixtureListing(CompanyProfile(name="Empty"))})
    with pytest.raises(SymbolNotFoundError):
        provider.get_daily_bars(DEMO)


def test_configured_errors_are_raised() -> None:
    provider = FixtureProvider(
        {DEMO: FixtureListing(CompanyProfile(name="Demo"))},
        errors={DEMO: ProviderUnavailableError("timeout")},
    )
    with pytest.raises(ProviderUnavailableError, match="timeout"):
        provider.get_statements(DEMO)


def test_invalid_fixture_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "NSE_BAD.json").write_text('{"profile": {"name": "Bad"}, "bars": [{"date": "x"}]}')
    with pytest.raises(ValidationError):
        FixtureProvider.from_directory(tmp_path)


def test_create_provider_from_settings() -> None:
    base = {"_env_file": None}
    assert isinstance(create_provider(Settings(**base)), YFinanceProvider)

    fixture = create_provider(
        Settings(**base, market_data_provider="fixture", fixture_data_dir=str(FIXTURES))
    )
    assert isinstance(fixture, FixtureProvider)
    assert DEMO in fixture.listings

    with pytest.raises(ValueError, match="FIXTURE_DATA_DIR"):
        create_provider(Settings(**base, market_data_provider="fixture"))
