import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.upsert import BATCH_SIZE, upsert
from app.models import DailyPriceBar, Listing


def _row(listing_id: int, day: dt.date, close: float) -> dict[str, object]:
    return {
        "listing_id": listing_id,
        "date": day,
        "close": close,
        "provider": "test",
        "fetched_at": utcnow(),
    }


def test_upsert_inserts_then_updates_and_collapses_duplicates(
    session: Session, listing: Listing
) -> None:
    day = dt.date(2025, 1, 1)
    key, update = ("listing_id", "date"), ("close", "fetched_at")

    assert upsert(session, DailyPriceBar, [_row(listing.id, day, 1.0)], key=key, update=update) == 1
    written = upsert(
        session,
        DailyPriceBar,
        [_row(listing.id, day, 2.0), _row(listing.id, day, 3.0)],
        key=key,
        update=update,
    )

    assert written == 1
    assert session.scalars(select(DailyPriceBar.close)).all() == [3.0]


def test_upsert_handles_more_rows_than_one_batch(session: Session, listing: Listing) -> None:
    start = dt.date(2000, 1, 1)
    rows = [
        _row(listing.id, start + dt.timedelta(days=i), float(i)) for i in range(BATCH_SIZE * 2 + 7)
    ]

    assert upsert(
        session, DailyPriceBar, rows, key=("listing_id", "date"), update=("close",)
    ) == len(rows)
    assert len(session.scalars(select(DailyPriceBar)).all()) == len(rows)


def test_upsert_with_no_rows_does_nothing(session: Session) -> None:
    assert upsert(session, DailyPriceBar, [], key=("listing_id", "date"), update=("close",)) == 0
