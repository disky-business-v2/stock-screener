import datetime as dt
from abc import ABC, abstractmethod
from typing import ClassVar

from app.domain.market_data import (
    CompanyProfile,
    CorporateActionIn,
    DailyBar,
    LineItem,
    ListingRef,
)


class ProviderError(Exception):
    """A provider failed in a way that is not expected to fix itself."""


class SymbolNotFoundError(ProviderError):
    """The provider does not know this listing, or has no history at all for it."""


class ProviderUnavailableError(ProviderError):
    """A transient failure (network error, rate limit): retrying later may succeed."""


class MarketDataProvider(ABC):
    """Source of market data for listings. Implementations never return NaN or zero-fill:
    anything they do not have is None."""

    name: ClassVar[str]

    @abstractmethod
    def get_daily_bars(
        self, ref: ListingRef, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> list[DailyBar]:
        """Daily bars in date order for the inclusive range [start, end].

        `start=None` means the full available history. A range with no trading days returns [].
        Raises SymbolNotFoundError if the listing is unknown or has no history at all.
        """

    @abstractmethod
    def get_corporate_actions(self, ref: ListingRef) -> list[CorporateActionIn]:
        """All known splits and dividends, in ex-date order."""

    @abstractmethod
    def get_profile(self, ref: ListingRef) -> CompanyProfile:
        """Company name, sector, industry and (if known) ISIN."""

    @abstractmethod
    def get_statements(self, ref: ListingRef) -> list[LineItem]:
        """Annual and quarterly income statement, balance sheet and cash flow line items."""
