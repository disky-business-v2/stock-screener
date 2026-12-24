import datetime as dt
import logging
import threading
from dataclasses import asdict

from sqlalchemy.orm import Session, sessionmaker

from app.analytics import (
    ChartPeriod,
    PriceBasis,
    PriceInterval,
    compute_technical_analysis,
    resample_bars,
    resolve_date_window,
)
from app.core.config import Settings, get_settings
from app.ingestion.clock import IST, latest_trading_day
from app.ingestion.prices import PriceIngestionConfig, PriceIngestor
from app.models import Exchange, Listing, PriceCoverage
from app.providers import MarketDataProvider, create_provider
from app.repositories import ListingRepository, PriceRepository
from app.schemas import (
    CorporateActionResponse,
    ListingCorporateActionsResponse,
    ListingPricesResponse,
    ListingSearchItem,
    ListingSearchResponse,
    ListingSummary,
    ListingTechnicalsResponse,
    MovingAverageStatusResponse,
    PriceBarResponse,
    PriceCoverageSummary,
    PriceRangeMetadata,
    TechnicalBarResponse,
    TechnicalSummaryResponse,
)

logger = logging.getLogger(__name__)

_LISTING_LOCKS_GUARD = threading.Lock()
_LISTING_LOCKS: dict[int, threading.Lock] = {}


def _get_listing_lock(listing_id: int) -> threading.Lock:
    with _LISTING_LOCKS_GUARD:
        lock = _LISTING_LOCKS.get(listing_id)
        if lock is None:
            lock = threading.Lock()
            _LISTING_LOCKS[listing_id] = lock
        return lock


def is_price_coverage_fresh(
    coverage: PriceCoverage | None, *, as_of: dt.date | None = None
) -> bool:
    """Return True if stored price history is already up to date for `as_of` trading day."""
    if coverage is None or coverage.bar_count <= 0 or coverage.last_date is None:
        return False
    if coverage.needs_backfill:
        return False
    target_day = as_of or latest_trading_day()
    if coverage.last_date >= target_day:
        return True
    if coverage.last_fetched_at is not None:
        if coverage.last_fetched_at.astimezone(IST).date() >= target_day:
            return True
    return False


class ListingNotFoundError(LookupError):
    """Raised when an exchange + symbol pair does not match a stored listing."""


class InvalidPriceQueryError(ValueError):
    """Raised when requested price window parameters are inconsistent."""


class PriceService:
    def __init__(
        self,
        session: Session,
        *,
        provider: MarketDataProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.session = session
        self.listings = ListingRepository(session)
        self.prices = PriceRepository(session)
        self._provider = provider
        self._settings = settings

    def sync_listing_prices_if_stale(
        self, listing_id: int, *, as_of: dt.date | None = None
    ) -> bool:
        """Fetch full or incremental price history if missing or behind the latest trading day."""
        target_day = as_of or latest_trading_day()
        if is_price_coverage_fresh(self.prices.get_coverage(listing_id), as_of=target_day):
            return False

        lock = _get_listing_lock(listing_id)
        with lock:
            # Release any SQLite shared read lock before PriceIngestor opens a write session.
            self.session.rollback()
            if is_price_coverage_fresh(self.prices.get_coverage(listing_id), as_of=target_day):
                return False

            settings = self._settings or get_settings()
            provider = self._provider or create_provider(settings)
            session_factory = sessionmaker(bind=self.session.get_bind(), expire_on_commit=False)
            config = PriceIngestionConfig(
                request_delay_seconds=0.0,
                max_attempts=min(2, settings.ingest_max_attempts),
                retry_backoff_seconds=min(1.0, settings.ingest_retry_backoff_seconds),
                overlap_days=settings.price_overlap_days,
            )
            ingestor = PriceIngestor(
                session_factory,
                provider,
                config,
                today=lambda: target_day,
            )
            try:
                summary = ingestor.run([listing_id])
                if summary.failed:
                    logger.warning(
                        "Dynamic price sync failed for listing %s: %s",
                        listing_id,
                        summary.failed[0].error,
                    )
                    return False
                return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("Dynamic price sync errored for listing %s: %s", listing_id, exc)
                return False
            finally:
                self.session.rollback()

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

    def _resolve_listing_window(
        self,
        exchange: Exchange,
        symbol: str,
        *,
        period: ChartPeriod | None,
        start: dt.date | None,
        end: dt.date | None,
        auto_sync: bool,
    ):
        listing = self._require_listing(exchange, symbol)
        if auto_sync:
            self.sync_listing_prices_if_stale(listing.id)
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
        return listing, coverage, window

    def get_prices(
        self,
        exchange: Exchange,
        symbol: str,
        *,
        period: ChartPeriod | None = None,
        interval: PriceInterval = PriceInterval.DAILY,
        start: dt.date | None = None,
        end: dt.date | None = None,
        auto_sync: bool = False,
    ) -> ListingPricesResponse:
        listing, coverage, window = self._resolve_listing_window(
            exchange,
            symbol,
            period=period,
            start=start,
            end=end,
            auto_sync=auto_sync,
        )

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

    def get_technicals(
        self,
        exchange: Exchange,
        symbol: str,
        *,
        period: ChartPeriod | None = None,
        interval: PriceInterval = PriceInterval.DAILY,
        price_basis: PriceBasis = PriceBasis.ADJ_CLOSE,
        start: dt.date | None = None,
        end: dt.date | None = None,
        auto_sync: bool = False,
    ) -> ListingTechnicalsResponse:
        listing, coverage, window = self._resolve_listing_window(
            exchange,
            symbol,
            period=period,
            start=start,
            end=end,
            auto_sync=auto_sync,
        )

        if window.effective_start is not None and window.effective_end is not None:
            # Load full history up to effective_end so 200-bar MAs, 52W levels, and ATH drawdown
            # have full warm-up context before slicing the returned series to effective_start.
            daily_bars = self.prices.get_daily_bars(listing.id, end=window.effective_end)
            analysis = compute_technical_analysis(
                daily_bars,
                interval=interval,
                price_basis=price_basis,
                display_start=window.effective_start,
                display_end=window.effective_end,
            )
        else:
            analysis = compute_technical_analysis([], interval=interval, price_basis=price_basis)

        summary_dict = asdict(analysis.summary)
        ma_rows = summary_dict.pop("moving_averages")
        return ListingTechnicalsResponse(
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
            price_basis=price_basis,
            summary=TechnicalSummaryResponse(
                **summary_dict,
                moving_averages=[MovingAverageStatusResponse(**row) for row in ma_rows],
            ),
            bars=[TechnicalBarResponse(**asdict(bar)) for bar in analysis.bars],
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
