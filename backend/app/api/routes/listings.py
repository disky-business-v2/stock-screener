import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BeforeValidator

from app.analytics import ChartPeriod, PriceInterval
from app.api.deps import SessionDep
from app.models import Exchange
from app.schemas import (
    ListingCorporateActionsResponse,
    ListingPricesResponse,
    ListingSearchResponse,
)
from app.services import InvalidPriceQueryError, ListingNotFoundError, PriceService

router = APIRouter(prefix="/listings", tags=["listings"])


def _normalize_upper(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def _normalize_lower(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


def _normalize_period(value: object) -> object:
    if not isinstance(value, str):
        return value
    cleaned = value.strip()
    return "custom" if cleaned.lower() == "custom" else cleaned.upper()


ExchangeParam = Annotated[Exchange, BeforeValidator(_normalize_upper)]
IntervalParam = Annotated[PriceInterval, BeforeValidator(_normalize_lower)]
PeriodParam = Annotated[ChartPeriod, BeforeValidator(_normalize_period)]


@router.get("/search", response_model=ListingSearchResponse)
def search_listings(
    session: SessionDep,
    q: Annotated[str, Query(description="Symbol prefix or company name substring")] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ListingSearchResponse:
    return PriceService(session).search_listings(q, limit=limit)


@router.get("/{exchange}/{symbol}/prices", response_model=ListingPricesResponse)
def get_listing_prices(
    exchange: ExchangeParam,
    symbol: str,
    session: SessionDep,
    period: Annotated[
        PeriodParam | None,
        Query(description="Preset chart period (default 1Y) or 'custom' when passing start/end."),
    ] = None,
    interval: Annotated[IntervalParam, Query()] = PriceInterval.DAILY,
    start: Annotated[dt.date | None, Query()] = None,
    end: Annotated[dt.date | None, Query()] = None,
) -> ListingPricesResponse:
    service = PriceService(session)
    try:
        return service.get_prices(
            exchange,
            symbol,
            period=period,
            interval=interval,
            start=start,
            end=end,
        )
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidPriceQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc


@router.get(
    "/{exchange}/{symbol}/corporate-actions",
    response_model=ListingCorporateActionsResponse,
)
def get_listing_corporate_actions(
    exchange: ExchangeParam,
    symbol: str,
    session: SessionDep,
) -> ListingCorporateActionsResponse:
    service = PriceService(session)
    try:
        return service.get_corporate_actions(exchange, symbol)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
