"""Market data as it flows from a provider into the database.

Every value that a provider did not supply is None (never NaN, never zero).
"""

import datetime as dt
from dataclasses import dataclass

from app.models.enums import CorporateActionType, Exchange, PeriodType, StatementType


@dataclass(frozen=True, slots=True)
class ListingRef:
    """Identifies a listing independently of any provider: exchange plus the exchange's symbol."""

    exchange: Exchange
    symbol: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", self.symbol.strip().upper())

    def __str__(self) -> str:
        return f"{self.exchange}:{self.symbol}"


@dataclass(frozen=True, slots=True)
class DailyBar:
    """One trading day. `close` is split-adjusted; `adj_close` also adjusts for dividends."""

    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


@dataclass(frozen=True, slots=True)
class CorporateActionIn:
    """A split (value = new shares per old share, 2.0 for 2:1) or dividend (₹ per share)."""

    ex_date: dt.date
    action_type: CorporateActionType
    value: float


@dataclass(frozen=True, slots=True)
class LineItem:
    """A raw statement value; `line_item` is the provider's own label, `value` absolute units."""

    statement: StatementType
    period_type: PeriodType
    period_end: dt.date
    line_item: str
    value: float | None
    currency: str = "INR"
    missing_reason: str | None = None


@dataclass(frozen=True, slots=True)
class CompanyProfile:
    name: str
    isin: str | None = None
    sector: str | None = None
    industry: str | None = None
    # Currency of the financial statements (normally INR for Indian companies).
    currency: str = "INR"
