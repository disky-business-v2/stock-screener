"""Market data providers behind one interface. The API never calls them per request."""

from pathlib import Path

from app.core.config import Settings
from app.providers.base import (
    MarketDataProvider,
    ProviderError,
    ProviderUnavailableError,
    SymbolNotFoundError,
)
from app.providers.fixture import FixtureListing, FixtureProvider
from app.providers.yfinance_provider import YFinanceProvider


def create_provider(settings: Settings) -> MarketDataProvider:
    """The provider selected by MARKET_DATA_PROVIDER."""
    if settings.market_data_provider == "fixture":
        if settings.fixture_data_dir is None:
            raise ValueError("FIXTURE_DATA_DIR must be set when MARKET_DATA_PROVIDER=fixture")
        return FixtureProvider.from_directory(Path(settings.fixture_data_dir))
    return YFinanceProvider()


__all__ = [
    "FixtureListing",
    "FixtureProvider",
    "MarketDataProvider",
    "ProviderError",
    "ProviderUnavailableError",
    "SymbolNotFoundError",
    "YFinanceProvider",
    "create_provider",
]
