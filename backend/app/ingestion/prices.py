"""Daily price ingestion: full backfill or incremental update per listing.

Each listing is processed in its own transaction, so a failure leaves its stored data untouched
and the run moves on. See docs/architecture.md ("Price ingestion") for the rules.
"""

import datetime as dt
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utcnow
from app.domain.market_data import DailyBar, ListingRef
from app.models import (
    CorporateAction,
    DailyPriceBar,
    IngestionRun,
    Listing,
    PriceCoverage,
    RunStatus,
)
from app.providers import MarketDataProvider, ProviderError, ProviderUnavailableError
from app.repositories import PriceRepository

logger = logging.getLogger(__name__)

JOB_NAME = "prices"
# Overlapping bars that differ by more than this (relative) mean the history was re-adjusted.
MISMATCH_TOLERANCE = 1e-3


@dataclass(frozen=True, slots=True)
class PriceIngestionConfig:
    request_delay_seconds: float = 0.5
    max_attempts: int = 3
    retry_backoff_seconds: float = 2.0
    overlap_days: int = 7


@dataclass(frozen=True, slots=True)
class ListingOutcome:
    ref: ListingRef
    mode: Literal["backfill", "update"] | None  # None when the listing failed
    bars_written: int = 0
    reason: str | None = None  # why a backfill was done
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True, slots=True)
class RunSummary:
    run_id: int
    status: RunStatus
    outcomes: list[ListingOutcome]

    @property
    def failed(self) -> list[ListingOutcome]:
        return [o for o in self.outcomes if not o.ok]


class PriceIngestor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        provider: MarketDataProvider,
        config: PriceIngestionConfig | None = None,
        *,
        today: Callable[[], dt.date],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.session_factory = session_factory
        self.provider = provider
        self.config = config or PriceIngestionConfig()
        self.today = today
        self.sleep = sleep

    def run(self, listing_ids: Sequence[int] | None = None, *, full: bool = False) -> RunSummary:
        """Ingest the given listings (default: every active listing) and record the run."""
        with self.session_factory() as session:
            stmt = select(Listing.id).order_by(Listing.exchange, Listing.symbol)
            if listing_ids is None:
                stmt = stmt.where(Listing.is_active.is_(True))
            else:
                stmt = stmt.where(Listing.id.in_(listing_ids))
            ids = list(session.scalars(stmt))
            run = IngestionRun(job=JOB_NAME, status=RunStatus.RUNNING, total=len(ids))
            session.add(run)
            session.commit()
            run_id = run.id

        outcomes = []
        for index, listing_id in enumerate(ids):
            if index and self.config.request_delay_seconds:
                self.sleep(self.config.request_delay_seconds)
            outcome = self._ingest_with_retries(listing_id, full=full)
            if outcome.ok:
                logger.info("%s: %s, %d bars", outcome.ref, outcome.mode, outcome.bars_written)
            else:
                logger.warning("%s: failed: %s", outcome.ref, outcome.error)
            outcomes.append(outcome)

        failed = [o for o in outcomes if not o.ok]
        if not failed:
            status = RunStatus.SUCCEEDED
        elif len(failed) == len(outcomes):
            status = RunStatus.FAILED
        else:
            status = RunStatus.PARTIAL
        with self.session_factory() as session:
            run = session.get_one(IngestionRun, run_id)
            run.status = status
            run.finished_at = utcnow()
            run.succeeded = len(outcomes) - len(failed)
            run.failed = len(failed)
            run.errors = [{"listing": str(o.ref), "error": o.error} for o in failed] or None
            session.commit()
        return RunSummary(run_id, status, outcomes)

    # One listing ------------------------------------------------------------------------------

    def _ingest_with_retries(self, listing_id: int, *, full: bool) -> ListingOutcome:
        ref = self._ref(listing_id)
        for attempt in range(1, self.config.max_attempts + 1):
            try:
                return self._ingest(listing_id, ref, full=full)
            except ProviderUnavailableError as exc:
                if attempt == self.config.max_attempts:
                    return ListingOutcome(ref, None, error=f"{exc} (after {attempt} attempts)")
                wait = self.config.retry_backoff_seconds * 2 ** (attempt - 1)
                logger.info("%s: %s; retrying in %.1fs", ref, exc, wait)
                self.sleep(wait)
            except ProviderError as exc:
                return ListingOutcome(ref, None, error=str(exc))
        raise AssertionError("unreachable")  # pragma: no cover

    def _ref(self, listing_id: int) -> ListingRef:
        with self.session_factory() as session:
            listing = session.get_one(Listing, listing_id)
            return ListingRef(listing.exchange, listing.symbol)

    def _ingest(self, listing_id: int, ref: ListingRef, *, full: bool) -> ListingOutcome:
        today = self.today()
        with self.session_factory() as session:
            prices = PriceRepository(session)
            fetched_at = utcnow()

            new_actions = prices.upsert_corporate_actions(
                listing_id,
                self.provider.get_corporate_actions(ref),
                provider=self.provider.name,
                fetched_at=fetched_at,
            )
            actions = prices.list_corporate_actions(listing_id)
            coverage = prices.get_coverage(listing_id)

            reason = self._backfill_reason(coverage, actions, new_actions, today, full=full)
            if reason is None:
                assert coverage is not None and coverage.last_date is not None
                start = coverage.last_date - dt.timedelta(days=self.config.overlap_days)
                bars = _trading_bars(self.provider.get_daily_bars(ref, start=start))
                if self._history_changed(prices, listing_id, coverage.last_date, bars):
                    reason = "stored prices differ from the provider's"
                else:
                    written = prices.upsert_daily_bars(
                        listing_id, bars, provider=self.provider.name, fetched_at=fetched_at
                    )
                    # Remove any stale close-only snapshot placeholders (e.g. non-trading days)
                    # now that full provider OHLCV history covers this listing.
                    session.execute(
                        delete(DailyPriceBar).where(
                            DailyPriceBar.listing_id == listing_id,
                            DailyPriceBar.provider == "yfinance_snapshot",
                        )
                    )
                    prices.refresh_coverage(listing_id, fetched_at=fetched_at)
                    session.commit()
                    return ListingOutcome(ref, "update", written)

            bars = _trading_bars(self.provider.get_daily_bars(ref))
            prices.delete_daily_bars(listing_id)
            written = prices.upsert_daily_bars(
                listing_id, bars, provider=self.provider.name, fetched_at=fetched_at
            )
            coverage = prices.refresh_coverage(listing_id, fetched_at=fetched_at)
            coverage.needs_backfill = False
            coverage.adjusted_through = max(
                (a.ex_date for a in actions if a.ex_date <= today), default=None
            )
            session.commit()
            return ListingOutcome(ref, "backfill", written, reason=reason)

    @staticmethod
    def _backfill_reason(
        coverage: PriceCoverage | None,
        actions: Sequence[CorporateAction],
        new_actions: Sequence[CorporateAction],
        today: dt.date,
        *,
        full: bool,
    ) -> str | None:
        """Why the whole history must be (re)downloaded, or None for an incremental update."""
        if full:
            return "full refresh requested"
        if coverage is None or coverage.bar_count == 0 or coverage.last_date is None:
            return "no stored history"
        if coverage.needs_backfill:
            return "marked for backfill"
        new_keys = {(a.ex_date, a.action_type) for a in new_actions}
        for action in actions:
            if action.ex_date > today:
                continue  # announced but not yet effective
            unreflected = (
                coverage.adjusted_through is None or action.ex_date > coverage.adjusted_through
            )
            if (action.ex_date, action.action_type) in new_keys or unreflected:
                return f"{action.action_type} on {action.ex_date}"
        return None

    @staticmethod
    def _history_changed(
        prices: PriceRepository, listing_id: int, last_date: dt.date, bars: Sequence[DailyBar]
    ) -> bool:
        """Whether re-fetched overlap bars disagree with the stored ones.

        The newest stored bar is skipped: it may have been fetched mid-session.
        """
        fetched = {bar.date: bar for bar in bars if bar.date < last_date}
        if not fetched:
            return False
        stored = prices.get_daily_bars(listing_id, start=min(fetched), end=max(fetched))
        for old in stored:
            new = fetched.get(old.date)
            if new is None:
                continue
            for before, after in ((old.close, new.close), (old.adj_close, new.adj_close)):
                if before is not None and after is not None and _differs(before, after):
                    return True
        return False


def _differs(a: float, b: float) -> bool:
    return abs(a - b) > MISMATCH_TOLERANCE * max(abs(a), abs(b))


def _trading_bars(bars: Sequence[DailyBar]) -> list[DailyBar]:
    """Drop rows with no price at all (providers sometimes emit them for holidays)."""
    return [
        bar
        for bar in bars
        if any(v is not None for v in (bar.open, bar.high, bar.low, bar.close, bar.adj_close))
    ]
