"""A provider that serves fixed data, for tests and offline development."""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.domain.market_data import (
    CompanyProfile,
    CorporateActionIn,
    DailyBar,
    LineItem,
    ListingRef,
)
from app.models.enums import CorporateActionType, Exchange, PeriodType, StatementType
from app.providers.base import MarketDataProvider, ProviderError, SymbolNotFoundError


@dataclass
class FixtureListing:
    profile: CompanyProfile
    bars: list[DailyBar] = field(default_factory=list)
    corporate_actions: list[CorporateActionIn] = field(default_factory=list)
    statements: list[LineItem] = field(default_factory=list)


class FixtureProvider(MarketDataProvider):
    """Serves data from memory. `errors` makes every call for a listing raise, to test failures."""

    name = "fixture"

    def __init__(
        self,
        listings: Mapping[ListingRef, FixtureListing],
        *,
        errors: Mapping[ListingRef, ProviderError] | None = None,
    ) -> None:
        self.listings = dict(listings)
        self.errors = dict(errors or {})

    @classmethod
    def from_directory(cls, directory: Path) -> "FixtureProvider":
        """Load every `<EXCHANGE>_<SYMBOL>.json` file in `directory` (see tests/fixtures)."""
        listings: dict[ListingRef, FixtureListing] = {}
        for path in sorted(directory.glob("*.json")):
            exchange, _, symbol = path.stem.partition("_")
            ref = ListingRef(Exchange(exchange.upper()), symbol)
            listings[ref] = _FixtureFile.model_validate_json(path.read_bytes()).to_listing()
        return cls(listings)

    def get_daily_bars(
        self, ref: ListingRef, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> list[DailyBar]:
        listing = self._listing(ref)
        if not listing.bars:
            raise SymbolNotFoundError(f"{ref}: no price history")
        return sorted(
            (
                bar
                for bar in listing.bars
                if (start is None or bar.date >= start) and (end is None or bar.date <= end)
            ),
            key=lambda bar: bar.date,
        )

    def get_corporate_actions(self, ref: ListingRef) -> list[CorporateActionIn]:
        return sorted(self._listing(ref).corporate_actions, key=lambda a: a.ex_date)

    def get_profile(self, ref: ListingRef) -> CompanyProfile:
        return self._listing(ref).profile

    def get_statements(self, ref: ListingRef) -> list[LineItem]:
        return list(self._listing(ref).statements)

    def _listing(self, ref: ListingRef) -> FixtureListing:
        if ref in self.errors:
            raise self.errors[ref]
        try:
            return self.listings[ref]
        except KeyError:
            raise SymbolNotFoundError(f"{ref}: unknown listing") from None


# JSON file schema --------------------------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Profile(_Model):
    name: str
    isin: str | None = None
    sector: str | None = None
    industry: str | None = None
    currency: str = "INR"


class _Bar(_Model):
    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


class _Action(_Model):
    ex_date: dt.date
    type: CorporateActionType
    value: float


class _Statement(_Model):
    statement: StatementType
    period_type: PeriodType
    period_end: dt.date
    line_item: str
    value: float | None


class _FixtureFile(_Model):
    profile: _Profile
    bars: list[_Bar] = []
    corporate_actions: list[_Action] = []
    statements: list[_Statement] = []

    def to_listing(self) -> FixtureListing:
        profile = CompanyProfile(**self.profile.model_dump())
        return FixtureListing(
            profile=profile,
            bars=[DailyBar(**bar.model_dump()) for bar in self.bars],
            corporate_actions=[
                CorporateActionIn(a.ex_date, a.type, a.value) for a in self.corporate_actions
            ],
            statements=[
                LineItem(**s.model_dump(), currency=profile.currency) for s in self.statements
            ],
        )
