import datetime as dt
import math

from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.domain.market_data import CorporateActionIn, DailyBar
from app.models import CorporateActionType, Listing
from app.repositories import PriceRepository

D1, D2, D3 = dt.date(2025, 1, 1), dt.date(2025, 1, 2), dt.date(2025, 1, 3)


def _bar(day: dt.date, close: float | None, volume: int | None = 1000) -> DailyBar:
    return DailyBar(
        day, open=close, high=close, low=close, close=close, adj_close=close, volume=volume
    )


def test_bars_are_upserted_by_date_and_returned_in_order(
    session: Session, listing: Listing
) -> None:
    repo = PriceRepository(session)
    fetched = utcnow()
    repo.upsert_daily_bars(
        listing.id, [_bar(D2, 101.0), _bar(D1, 100.0)], provider="test", fetched_at=fetched
    )
    repo.upsert_daily_bars(
        listing.id, [_bar(D2, 102.5), _bar(D3, 103.0)], provider="test", fetched_at=fetched
    )

    bars = repo.get_daily_bars(listing.id)
    assert [(b.date, b.close) for b in bars] == [(D1, 100.0), (D2, 102.5), (D3, 103.0)]
    assert [b.date for b in repo.get_daily_bars(listing.id, start=D2)] == [D2, D3]
    assert [b.date for b in repo.get_daily_bars(listing.id, end=D2)] == [D1, D2]
    assert [b.date for b in repo.get_daily_bars(listing.id, start=D2, end=D2)] == [D2]


def test_missing_values_are_stored_as_null_never_zero(session: Session, listing: Listing) -> None:
    repo = PriceRepository(session)
    repo.upsert_daily_bars(
        listing.id,
        [_bar(D1, math.nan, volume=None), _bar(D2, None, volume=math.nan)],  # type: ignore[arg-type]
        provider="test",
        fetched_at=utcnow(),
    )

    for bar in repo.get_daily_bars(listing.id):
        assert (bar.open, bar.high, bar.low, bar.close, bar.adj_close, bar.volume) == (None,) * 6


def test_coverage_is_recomputed_from_bars(session: Session, listing: Listing) -> None:
    repo = PriceRepository(session)
    assert repo.get_coverage(listing.id) is None

    empty = repo.refresh_coverage(listing.id)
    assert (empty.first_date, empty.last_date, empty.bar_count) == (None, None, 0)

    fetched = utcnow()
    repo.upsert_daily_bars(
        listing.id, [_bar(D1, 1.0), _bar(D3, 3.0)], provider="test", fetched_at=fetched
    )
    coverage = repo.refresh_coverage(listing.id, fetched_at=fetched)

    assert (coverage.first_date, coverage.last_date, coverage.bar_count) == (D1, D3, 2)
    assert coverage.last_fetched_at == fetched
    assert coverage.needs_backfill is False


def test_delete_bars_for_rebackfill(session: Session, listing: Listing) -> None:
    repo = PriceRepository(session)
    repo.upsert_daily_bars(
        listing.id, [_bar(D1, 1.0), _bar(D2, 2.0)], provider="test", fetched_at=utcnow()
    )
    repo.set_needs_backfill(listing.id)
    assert repo.get_coverage(listing.id).needs_backfill is True  # type: ignore[union-attr]

    assert repo.delete_daily_bars(listing.id) == 2
    assert repo.get_daily_bars(listing.id) == []
    assert repo.refresh_coverage(listing.id).bar_count == 0


def test_corporate_actions_report_only_new_ones(session: Session, listing: Listing) -> None:
    repo = PriceRepository(session)
    split = CorporateActionIn(dt.date(2024, 10, 28), CorporateActionType.SPLIT, 2.0)
    dividend = CorporateActionIn(dt.date(2024, 8, 19), CorporateActionType.DIVIDEND, 10.0)

    first = repo.upsert_corporate_actions(
        listing.id, [split, dividend], provider="test", fetched_at=utcnow()
    )
    assert len(first) == 2

    revised = CorporateActionIn(dividend.ex_date, CorporateActionType.DIVIDEND, 10.5)
    again = repo.upsert_corporate_actions(
        listing.id, [split, revised], provider="test", fetched_at=utcnow()
    )
    assert again == []

    actions = repo.list_corporate_actions(listing.id)
    assert [(a.action_type, a.value) for a in actions] == [
        (CorporateActionType.DIVIDEND, 10.5),
        (CorporateActionType.SPLIT, 2.0),
    ]


def test_deleting_a_listing_cascades_to_prices(session: Session, listing: Listing) -> None:
    repo = PriceRepository(session)
    repo.upsert_daily_bars(listing.id, [_bar(D1, 1.0)], provider="test", fetched_at=utcnow())
    repo.refresh_coverage(listing.id)
    listing_id = listing.id

    session.delete(listing)
    session.flush()
    session.expire_all()

    assert repo.get_daily_bars(listing_id) == []
    assert repo.get_coverage(listing_id) is None
