import datetime as dt
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.models import Exchange
from app.schemas.screener import ScreenerCellValue


def _strip_text(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _normalize_upper(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


WatchlistName = Annotated[str, BeforeValidator(_strip_text), Field(min_length=1, max_length=100)]


class WatchlistCreateRequest(BaseModel):
    name: WatchlistName


class WatchlistRenameRequest(BaseModel):
    name: WatchlistName


class WatchlistAddItemRequest(BaseModel):
    listing_id: int | None = Field(default=None, ge=1)
    exchange: Annotated[Exchange | None, BeforeValidator(_normalize_upper)] = None
    symbol: Annotated[str | None, BeforeValidator(_normalize_upper)] = None

    @model_validator(mode="after")
    def _validate_target(self) -> "WatchlistAddItemRequest":
        has_id = self.listing_id is not None
        has_pair = self.exchange is not None or self.symbol is not None
        if has_id and has_pair:
            raise ValueError("Provide either 'listing_id' or ('exchange' and 'symbol'), not both.")
        if not has_id and not has_pair:
            raise ValueError("Provide either 'listing_id' or ('exchange' and 'symbol').")
        if has_pair and (self.exchange is None or not self.symbol):
            raise ValueError(
                "Both 'exchange' and non-empty 'symbol' are required when 'listing_id' is omitted."
            )
        return self


class WatchlistSummary(BaseModel):
    id: int
    name: str
    created_at: dt.datetime
    item_count: int
    listing_ids: list[int]


class WatchlistListResponse(BaseModel):
    items: list[WatchlistSummary]


class WatchlistItemResponse(BaseModel):
    listing_id: int
    company_id: int
    exchange: Exchange
    symbol: str
    company_name: str
    sector: str | None
    industry: str | None
    currency: str
    is_active: bool
    added_at: dt.datetime
    latest_close: float | None
    latest_price_date: dt.date | None
    previous_close: float | None
    change: float | None
    change_pct: float | None
    metrics: dict[str, ScreenerCellValue]


class WatchlistDetailResponse(BaseModel):
    id: int
    name: str
    created_at: dt.datetime
    items: list[WatchlistItemResponse]
