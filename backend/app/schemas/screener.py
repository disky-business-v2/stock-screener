import datetime as dt
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models import Exchange, PeriodType


class FilterOperator(StrEnum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"
    BETWEEN = "between"


class MetricFormat(StrEnum):
    CURRENCY_INR = "currency_inr"
    PERCENT = "percent"
    RATIO = "ratio"
    NUMBER = "number"


class ScreenerMetricCatalogItem(BaseModel):
    key: str
    label: str
    category: str
    format: MetricFormat
    period_types: list[PeriodType]
    description: str


class ScreenerMetricCatalogResponse(BaseModel):
    items: list[ScreenerMetricCatalogItem]


class ScreenerFilter(BaseModel):
    metric: str = Field(min_length=1, max_length=64)
    op: FilterOperator
    value: float
    value_to: float | None = None
    period_type: PeriodType = PeriodType.TTM

    @model_validator(mode="after")
    def _validate_bounds(self) -> "ScreenerFilter":
        if self.op == FilterOperator.BETWEEN:
            if self.value_to is None:
                raise ValueError("'value_to' is required when op is 'between'")
            if self.value > self.value_to:
                raise ValueError("'value' must be <= 'value_to' when op is 'between'")
        return self


class ScreenerQueryRequest(BaseModel):
    filters: list[ScreenerFilter] = Field(default_factory=list)
    sector: str | None = None
    exchange: Exchange | None = None
    query: str | None = None
    columns: list[str] | None = None
    sort_by: str = "market_cap"
    sort_period_type: PeriodType = PeriodType.TTM
    sort_dir: Literal["asc", "desc"] = "desc"
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class ScreenerCellValue(BaseModel):
    value: float | None
    missing_reason: str | None
    period_type: PeriodType | None = None
    period_end: dt.date | None = None


class ScreenerRow(BaseModel):
    company_id: int
    name: str
    sector: str | None
    industry: str | None
    exchange: Exchange | None
    symbol: str | None
    latest_close: float | None
    latest_price_date: dt.date | None
    metrics: dict[str, ScreenerCellValue]


class ScreenerQueryResponse(BaseModel):
    total: int
    limit: int
    offset: int
    columns: list[str]
    rows: list[ScreenerRow]
    latest_trading_day: dt.date | None = None
