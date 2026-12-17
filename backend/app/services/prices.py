import datetime as dt

from sqlalchemy.orm import Session

from app.analytics import ChartPeriod, PriceInterval, resample_bars, resolve_date_window
from app.models import Exchange, Listing, PriceCoverage
from app.repositories import ListingRepository, PriceRepository
from app.schemas import (
    CorporateActionResponse,
    ListingCorporateActionsResponse,
    ListingPricesResponse,
    ListingSearchItem,
    ListingSearchResponse,
    ListingSummary,
    PriceBarResponse,
    PriceCoverageSummary,
    PriceRangeMetadata,
)


class ListingNotFoundError(LookupError):
    """Raised when an exchange + symbol pair does not match a stored listing."""


class InvalidPriceQueryError(ValueError):
    """Raised when requested price window parameters are inconsistent."""


class PriceService:
    def __init__(self, session: Session) -> None:
        self.listings = ListingRepository(session)
        self.prices = PriceRepository(session)

    def search_listings(self, query: str, *, limit: int = 20) -> ListingSearchResponse:
        rows = self.listings.search(query, limit=limit)
        return ListingSearchResponse(
            items=[
                ListingSearchItem(
                    id=listing.id,
                    company_id=listing.company_id,
                    exchange=listing.exchange,
                    symbol=listing.symbol,
                    company_name=listing.company.name,
                    sector=listing.company.sector,
                    industry=listing.company.industry,
                    currency=listing.currency,
                    is_active=listing.is_active,
                )
                for listing in rows
            ]
        )

    def get_prices(
        self,
        exchange: Exchange,
        symbol: str,
        *,
        period: ChartPeriod | None = None,
        interval: PriceInterval = PriceInterval.DAILY,
        start: dt.date | None = None,
        end: dt.date | None = None,
    ) -> ListingPricesResponse:
        listing = self._require_listing(exchange, symbol)
        coverage = self.prices.get_coverage(listing.id)
        first_date = coverage.first_date if coverage is not None else None
        last_date = coverage.last_date if coverage is not None else None

        try:
            window = resolve_date_window(
                first_date,
                last_date,
                period=period,
                start=start,
                end=end,
            )
        except ValueError as exc:
            raise InvalidPriceQueryError(str(exc)) from exc

        if window.effective_start is not None and window.effective_end is not None:
            daily_bars = self.prices.get_daily_bars(
                listing.id,
                start=window.effective_start,
                end=window.effective_end,
            )
            bars = resample_bars(daily_bars, interval)
        else:
            bars = []

        return ListingPricesResponse(
            listing=_listing_summary(listing),
            coverage=coverage_summary(coverage),
            range=PriceRangeMetadata(
                period=window.period,
                interval=interval,
                requested_start=window.requested_start,
                requested_end=window.requested_end,
                effective_start=window.effective_start,
                effective_end=window.effective_end,
                truncated=window.truncated,
            ),
            bars=[
                PriceBarResponse(
                    date=bar.date,
                    open=bar.open,
                    high=bar.high,
                    low=bar.low,
                    close=bar.close,
                    adj_close=bar.adj_close,
                    volume=bar.volume,
                )
                for bar in bars
            ],
        )

    def get_corporate_actions(
        self, exchange: Exchange, symbol: str
    ) -> ListingCorporateActionsResponse:
        listing = self._require_listing(exchange, symbol)
        actions = self.prices.list_corporate_actions(listing.id)
        return ListingCorporateActionsResponse(
            listing=_listing_summary(listing),
            actions=[
                CorporateActionResponse(
                    ex_date=action.ex_date,
                    action_type=action.action_type,
                    value=action.value,
                )
                for action in actions
            ],
        )

    def _require_listing(self, exchange: Exchange, symbol: str) -> Listing:
        listing = self.listings.get_by_symbol(exchange, symbol)
        if listing is None:
            raise ListingNotFoundError(f"Listing {exchange}:{symbol.strip().upper()} not found")
        return listing


def _listing_summary(listing: Listing) -> ListingSummary:
    return ListingSummary(
        id=listing.id,
        company_id=listing.company_id,
        exchange=listing.exchange,
        symbol=listing.symbol,
        company_name=listing.company.name,
        currency=listing.currency,
        is_active=listing.is_active,
    )


def coverage_summary(coverage: PriceCoverage | None) -> PriceCoverageSummary:
    if coverage is None:
        return PriceCoverageSummary(
            first_date=None,
            last_date=None,
            bar_count=0,
            last_fetched_at=None,
            adjusted_through=None,
            needs_backfill=False,
        )
    return PriceCoverageSummary(
        first_date=coverage.first_date,
        last_date=coverage.last_date,
        bar_count=coverage.bar_count,
        last_fetched_at=coverage.last_fetched_at,
        adjusted_through=coverage.adjusted_through,
        needs_backfill=coverage.needs_backfill,
    )
