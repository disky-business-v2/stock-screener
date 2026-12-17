import datetime as dt

from pydantic import BaseModel

from app.analytics import ChartPeriod, PriceInterval
from app.models import CorporateActionType, Exchange


class ListingSummary(BaseModel):
    id: int
    company_id: int
    exchange: Exchange
    symbol: str
    company_name: str
    currency: str
    is_active: bool


class ListingSearchItem(ListingSummary):
    sector: str | None
    industry: str | None


class ListingSearchResponse(BaseModel):
    items: list[ListingSearchItem]


class PriceCoverageSummary(BaseModel):
    first_date: dt.date | None
    last_date: dt.date | None
    bar_count: int
    last_fetched_at: dt.datetime | None
    adjusted_through: dt.date | None
    needs_backfill: bool


class PriceRangeMetadata(BaseModel):
    period: ChartPeriod
    interval: PriceInterval
    requested_start: dt.date | None
    requested_end: dt.date | None
    effective_start: dt.date | None
    effective_end: dt.date | None
    truncated: bool


class PriceBarResponse(BaseModel):
    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


class ListingPricesResponse(BaseModel):
    listing: ListingSummary
    coverage: PriceCoverageSummary
    range: PriceRangeMetadata
    bars: list[PriceBarResponse]


class CorporateActionResponse(BaseModel):
    ex_date: dt.date
    action_type: CorporateActionType
    value: float


class ListingCorporateActionsResponse(BaseModel):
    listing: ListingSummary
    actions: list[CorporateActionResponse]
