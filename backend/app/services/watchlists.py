import datetime as dt
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import DailyPriceBar, Listing, PeriodType, Watchlist, WatchlistItem
from app.repositories import ListingRepository, WatchlistRepository
from app.schemas import (
    ScreenerCellValue,
    WatchlistAddItemRequest,
    WatchlistDetailResponse,
    WatchlistItemResponse,
    WatchlistListResponse,
    WatchlistSummary,
)
from app.services.prices import ListingNotFoundError
from app.services.screener import DEFAULT_SCREENER_COLUMNS, select_latest_metric_cells


class WatchlistNotFoundError(LookupError):
    """Raised when a watchlist_id does not exist."""


class WatchlistConflictError(Exception):
    """Raised when a watchlist name conflicts with an existing watchlist."""


class WatchlistItemNotFoundError(LookupError):
    """Raised when a listing is not present in the specified watchlist."""


class WatchlistService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.watchlists = WatchlistRepository(session)
        self.listings = ListingRepository(session)

    def list_watchlists(self) -> WatchlistListResponse:
        rows = self.watchlists.list_with_items()
        return WatchlistListResponse(
            items=[_watchlist_summary(watchlist, watchlist.items) for watchlist in rows]
        )

    def create_watchlist(self, name: str) -> WatchlistSummary:
        cleaned = name.strip()
        if self.watchlists.get_by_name(cleaned) is not None:
            raise WatchlistConflictError(f"Watchlist '{cleaned}' already exists")
        try:
            watchlist = self.watchlists.create(cleaned)
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise WatchlistConflictError(f"Watchlist '{cleaned}' already exists") from exc
        return _watchlist_summary(watchlist, ())

    def get_watchlist(self, watchlist_id: int) -> WatchlistDetailResponse:
        watchlist = self._require_watchlist(watchlist_id)
        items = self.watchlists.items(watchlist_id)
        return WatchlistDetailResponse(
            id=watchlist.id,
            name=watchlist.name,
            created_at=watchlist.created_at,
            items=self._build_item_responses(items),
        )

    def rename_watchlist(self, watchlist_id: int, name: str) -> WatchlistSummary:
        watchlist = self._require_watchlist(watchlist_id)
        cleaned = name.strip()
        existing = self.watchlists.get_by_name(cleaned)
        if existing is not None and existing.id != watchlist.id:
            raise WatchlistConflictError(f"Watchlist '{cleaned}' already exists")
        try:
            self.watchlists.rename(watchlist, cleaned)
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise WatchlistConflictError(f"Watchlist '{cleaned}' already exists") from exc
        items = self.watchlists.items(watchlist.id)
        return _watchlist_summary(watchlist, items)

    def delete_watchlist(self, watchlist_id: int) -> None:
        watchlist = self._require_watchlist(watchlist_id)
        self.watchlists.delete(watchlist)
        self.session.commit()

    def add_item(
        self, watchlist_id: int, request: WatchlistAddItemRequest
    ) -> tuple[WatchlistItemResponse, bool]:
        self._require_watchlist(watchlist_id)
        listing = self._resolve_listing(request)
        try:
            item, created = self.watchlists.get_or_add_listing(watchlist_id, listing.id)
            item.listing = listing
            if created:
                self.session.commit()
        except IntegrityError:
            self.session.rollback()
            existing = self.watchlists.get_item(watchlist_id, listing.id)
            if existing is None:
                raise
            item, created = existing, False
            item.listing = listing
        return self._build_item_responses([item])[0], created

    def remove_item(self, watchlist_id: int, listing_id: int) -> None:
        self._require_watchlist(watchlist_id)
        removed = self.watchlists.remove_listing(watchlist_id, listing_id)
        if not removed:
            raise WatchlistItemNotFoundError(
                f"Listing {listing_id} is not in watchlist {watchlist_id}"
            )
        self.session.commit()

    def _require_watchlist(self, watchlist_id: int) -> Watchlist:
        watchlist = self.watchlists.get(watchlist_id)
        if watchlist is None:
            raise WatchlistNotFoundError(f"Watchlist {watchlist_id} not found")
        return watchlist

    def _resolve_listing(self, request: WatchlistAddItemRequest) -> Listing:
        if request.listing_id is not None:
            stmt = (
                select(Listing)
                .options(joinedload(Listing.company))
                .where(Listing.id == request.listing_id)
            )
            listing = self.session.scalars(stmt).one_or_none()
            if listing is None:
                raise ListingNotFoundError(f"Listing {request.listing_id} not found")
            return listing

        assert request.exchange is not None and request.symbol is not None
        listing = self.listings.get_by_symbol(request.exchange, request.symbol)
        if listing is None:
            raise ListingNotFoundError(f"Listing {request.exchange}:{request.symbol} not found")
        return listing

    def _build_item_responses(self, items: Sequence[WatchlistItem]) -> list[WatchlistItemResponse]:
        if not items:
            return []
        listing_ids = [item.listing_id for item in items]
        company_ids = list({item.listing.company_id for item in items})

        price_snapshots = self._latest_price_snapshots(listing_ids)
        metric_cells = select_latest_metric_cells(
            self.session,
            company_ids,
            DEFAULT_SCREENER_COLUMNS,
            preferred_period=PeriodType.TTM,
        )

        responses: list[WatchlistItemResponse] = []
        for item in items:
            listing = item.listing
            company = listing.company
            latest_close, latest_date, prev_close, change, change_pct = price_snapshots.get(
                listing.id, (None, None, None, None, None)
            )
            cells = metric_cells.get(company.id, {})
            row_metrics = {
                col: cells.get(col, ScreenerCellValue(value=None, missing_reason="not_computed"))
                for col in DEFAULT_SCREENER_COLUMNS
            }
            responses.append(
                WatchlistItemResponse(
                    listing_id=listing.id,
                    company_id=company.id,
                    exchange=listing.exchange,
                    symbol=listing.symbol,
                    company_name=company.name,
                    sector=company.sector,
                    industry=company.industry,
                    currency=listing.currency,
                    is_active=listing.is_active,
                    added_at=item.added_at,
                    latest_close=latest_close,
                    latest_price_date=latest_date,
                    previous_close=prev_close,
                    change=change,
                    change_pct=change_pct,
                    metrics=row_metrics,
                )
            )
        return responses

    def _latest_price_snapshots(
        self, listing_ids: list[int]
    ) -> dict[int, tuple[float | None, dt.date | None, float | None, float | None, float | None]]:
        if not listing_ids:
            return {}
        ranked = (
            select(
                DailyPriceBar.listing_id.label("listing_id"),
                DailyPriceBar.date.label("date"),
                DailyPriceBar.close.label("close"),
                func.row_number()
                .over(
                    partition_by=DailyPriceBar.listing_id,
                    order_by=DailyPriceBar.date.desc(),
                )
                .label("rn"),
            )
            .where(DailyPriceBar.listing_id.in_(listing_ids), DailyPriceBar.close.is_not(None))
            .subquery()
        )
        stmt = (
            select(ranked.c.listing_id, ranked.c.date, ranked.c.close)
            .where(ranked.c.rn <= 2)
            .order_by(ranked.c.listing_id, ranked.c.rn)
        )
        by_listing: dict[int, list[tuple[dt.date, float]]] = defaultdict(list)
        for listing_id, bar_date, close in self.session.execute(stmt):
            by_listing[listing_id].append((bar_date, float(close)))

        snapshots: dict[
            int, tuple[float | None, dt.date | None, float | None, float | None, float | None]
        ] = {}
        for listing_id, bars in by_listing.items():
            latest_date, latest_close = bars[0]
            if len(bars) >= 2:
                prev_close = bars[1][1]
                change = latest_close - prev_close
                change_pct = (change / prev_close) if prev_close != 0 else None
            else:
                prev_close = None
                change = None
                change_pct = None
            snapshots[listing_id] = (latest_close, latest_date, prev_close, change, change_pct)
        return snapshots


def _watchlist_summary(watchlist: Watchlist, items: Sequence[WatchlistItem]) -> WatchlistSummary:
    ordered = sorted(items, key=lambda i: (i.added_at, i.listing_id))
    return WatchlistSummary(
        id=watchlist.id,
        name=watchlist.name,
        created_at=watchlist.created_at,
        item_count=len(ordered),
        listing_ids=[item.listing_id for item in ordered],
    )
