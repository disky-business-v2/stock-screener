import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.upsert import upsert
from app.models import CorporateAction, CorporateActionType, DailyPriceBar, PriceCoverage
from app.repositories._values import clean_float, clean_int


@dataclass(frozen=True, slots=True)
class DailyBar:
    """A daily bar from a provider. Any value may be None (or NaN, which is stored as NULL)."""

    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None
    volume: int | None


@dataclass(frozen=True, slots=True)
class CorporateActionIn:
    ex_date: dt.date
    action_type: CorporateActionType
    value: float


_BAR_VALUE_COLUMNS = ("open", "high", "low", "close", "adj_close", "volume")


class PriceRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # Daily bars ---------------------------------------------------------------------------

    def upsert_daily_bars(
        self,
        listing_id: int,
        bars: Iterable[DailyBar],
        *,
        provider: str,
        fetched_at: dt.datetime,
    ) -> int:
        """Insert or overwrite bars by date. Returns the number of distinct dates written."""
        rows = [
            {
                "listing_id": listing_id,
                "date": bar.date,
                "open": clean_float(bar.open),
                "high": clean_float(bar.high),
                "low": clean_float(bar.low),
                "close": clean_float(bar.close),
                "adj_close": clean_float(bar.adj_close),
                "volume": clean_int(bar.volume),
                "provider": provider,
                "fetched_at": fetched_at,
            }
            for bar in bars
        ]
        return upsert(
            self.session,
            DailyPriceBar,
            rows,
            key=("listing_id", "date"),
            update=(*_BAR_VALUE_COLUMNS, "provider", "fetched_at"),
        )

    def get_daily_bars(
        self, listing_id: int, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> Sequence[DailyPriceBar]:
        """Bars in date order, optionally limited to an inclusive [start, end] range."""
        stmt = select(DailyPriceBar).where(DailyPriceBar.listing_id == listing_id)
        if start is not None:
            stmt = stmt.where(DailyPriceBar.date >= start)
        if end is not None:
            stmt = stmt.where(DailyPriceBar.date <= end)
        return self.session.scalars(stmt.order_by(DailyPriceBar.date)).all()

    def delete_daily_bars(self, listing_id: int) -> int:
        """Remove a listing's whole history (before a re-backfill). Returns rows deleted."""
        result = self.session.execute(
            delete(DailyPriceBar).where(DailyPriceBar.listing_id == listing_id)
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    # Coverage -----------------------------------------------------------------------------

    def get_coverage(self, listing_id: int) -> PriceCoverage | None:
        return self.session.get(PriceCoverage, listing_id)

    def refresh_coverage(
        self, listing_id: int, *, fetched_at: dt.datetime | None = None
    ) -> PriceCoverage:
        """Recompute first/last date and bar count from the stored bars."""
        first, last, count = self.session.execute(
            select(func.min(DailyPriceBar.date), func.max(DailyPriceBar.date), func.count()).where(
                DailyPriceBar.listing_id == listing_id
            )
        ).one()
        coverage = self._coverage_row(listing_id)
        coverage.first_date, coverage.last_date, coverage.bar_count = first, last, count
        if fetched_at is not None:
            coverage.last_fetched_at = fetched_at
        self.session.flush()
        return coverage

    def set_needs_backfill(self, listing_id: int, needs_backfill: bool = True) -> PriceCoverage:
        coverage = self._coverage_row(listing_id)
        coverage.needs_backfill = needs_backfill
        self.session.flush()
        return coverage

    def _coverage_row(self, listing_id: int) -> PriceCoverage:
        coverage = self.get_coverage(listing_id)
        if coverage is None:
            coverage = PriceCoverage(listing_id=listing_id, bar_count=0, needs_backfill=False)
            self.session.add(coverage)
        return coverage

    # Corporate actions --------------------------------------------------------------------

    def list_corporate_actions(self, listing_id: int) -> Sequence[CorporateAction]:
        stmt = (
            select(CorporateAction)
            .where(CorporateAction.listing_id == listing_id)
            .order_by(CorporateAction.ex_date, CorporateAction.action_type)
        )
        return self.session.scalars(stmt).all()

    def upsert_corporate_actions(
        self,
        listing_id: int,
        actions: Iterable[CorporateActionIn],
        *,
        provider: str,
        fetched_at: dt.datetime,
    ) -> list[CorporateAction]:
        """Store actions keyed by (ex_date, type) and return the ones not seen before.

        A new split or dividend changes adjusted prices, so the caller uses the returned list
        to decide whether the listing needs a re-backfill.
        """
        existing = {(a.ex_date, a.action_type): a for a in self.list_corporate_actions(listing_id)}
        new: list[CorporateAction] = []
        for action in actions:
            key = (action.ex_date, action.action_type)
            row = existing.get(key)
            if row is None:
                row = CorporateAction(
                    listing_id=listing_id, ex_date=action.ex_date, action_type=action.action_type
                )
                self.session.add(row)
                existing[key] = row
                new.append(row)
            row.value = action.value
            row.provider = provider
            row.fetched_at = fetched_at
        self.session.flush()
        return new
