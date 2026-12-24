"""Non-blocking database seeding on startup when the production database is empty."""

import logging
import threading

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.ingestion.nse_universe import fetch_nse_equity_csv, parse_nse_equity_csv, sync_nse_universe
from app.ingestion.snapshots import TOP_NSE_SYMBOLS, ingest_snapshots
from app.models import Listing

logger = logging.getLogger(__name__)


def _database_has_listings(session_factory: sessionmaker[Session]) -> bool:
    with session_factory() as session:
        return session.scalar(select(Listing.id).limit(1)) is not None


def seed_if_empty(session_factory: sessionmaker[Session]) -> bool:
    """Populate NSE listings and top large-cap snapshots if no listings exist yet."""
    try:
        if _database_has_listings(session_factory):
            return False
    except SQLAlchemyError:
        logger.warning("Skipping startup auto-seed: database is not ready yet.", exc_info=True)
        return False

    logger.info("Database has no listings; starting initial NSE universe + snapshot seed.")
    try:
        rows = parse_nse_equity_csv(fetch_nse_equity_csv())
        if not rows:
            logger.warning("NSE equity CSV returned no rows; skipping snapshot seed.")
            return False

        universe_summary = sync_nse_universe(session_factory, rows)
        logger.info(
            "Startup NSE universe seeded: %d added (%d parsed).",
            universe_summary.added,
            universe_summary.total_rows,
        )

        snapshot_summary = ingest_snapshots(
            session_factory,
            list(TOP_NSE_SYMBOLS),
            max_workers=4,
            only_stale=True,
        )
        logger.info(
            "Startup snapshots seeded: %d/%d succeeded, %d failed.",
            snapshot_summary.succeeded,
            snapshot_summary.total,
            snapshot_summary.failed,
        )
        return True
    except Exception:
        logger.exception("Startup auto-seed failed.")
        return False


def start_background_seed(session_factory: sessionmaker[Session]) -> threading.Thread:
    """Run ``seed_if_empty`` in a daemon thread so the HTTP server binds immediately."""
    thread = threading.Thread(
        target=seed_if_empty,
        args=(session_factory,),
        name="startup-auto-seed",
        daemon=True,
    )
    thread.start()
    return thread
