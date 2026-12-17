import datetime as dt

from pydantic import BaseModel

from app.models import Exchange, PeriodType, StatementType
from app.schemas.prices import PriceCoverageSummary


class CompanyListingItem(BaseModel):
    id: int
    exchange: Exchange
    symbol: str
    currency: str
    is_active: bool
    latest_close: float | None
    latest_price_date: dt.date | None
    coverage: PriceCoverageSummary


class MetricPointResponse(BaseModel):
    metric: str
    period_type: PeriodType
    period_end: dt.date
    fiscal_year: int
    fiscal_quarter: int | None
    period_label: str
    value: float | None
    missing_reason: str | None


class CompanyDetailResponse(BaseModel):
    id: int
    name: str
    isin: str | None
    sector: str | None
    industry: str | None
    listings: list[CompanyListingItem]
    latest_metrics: dict[str, MetricPointResponse]


class StatementPeriodResponse(BaseModel):
    period_end: dt.date
    fiscal_year: int
    fiscal_quarter: int | None
    period_label: str


class StatementCellResponse(BaseModel):
    value: float | None
    missing_reason: str | None
    provider: str


class StatementRowResponse(BaseModel):
    line_item: str
    cells: dict[str, StatementCellResponse]


class StatementTableResponse(BaseModel):
    statement: StatementType
    period_type: PeriodType
    currency: str
    periods: list[StatementPeriodResponse]
    rows: list[StatementRowResponse]


class CompanyStatementsResponse(BaseModel):
    company_id: int
    company_name: str
    tables: list[StatementTableResponse]


class CompanyMetricsResponse(BaseModel):
    company_id: int
    company_name: str
    metrics: list[MetricPointResponse]
