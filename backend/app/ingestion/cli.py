"""Command line for ingestion jobs: python -m app.ingestion {add,prices,status} --help"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db import create_db_engine, create_session_factory
from app.domain.market_data import ListingRef
from app.ingestion.clock import india_today
from app.ingestion.listings import add_listings, read_listing_file
from app.ingestion.nse_universe import (
    NSE_EQUITY_LIST_URL,
    fetch_nse_equity_csv,
    parse_nse_equity_csv,
    sync_nse_universe,
)
from app.ingestion.prices import PriceIngestionConfig, PriceIngestor
from app.ingestion.snapshots import TOP_NSE_SYMBOLS, get_all_nse_symbols, ingest_snapshots
from app.ingestion.statements import StatementIngestionConfig, StatementIngestor
from app.models import IngestionRun, Listing, PriceCoverage, RunStatus
from app.providers import MarketDataProvider, create_provider
from app.repositories import ListingRepository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion", description="Load market data into the database."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="add listings (fetches each company's profile)")
    add.add_argument(
        "listings", nargs="*", metavar="LISTING", help="e.g. NSE:RELIANCE, BSE:RELIANCE, TCS"
    )
    add.add_argument("--file", type=Path, help="file with one listing per line (# for comments)")

    prices = commands.add_parser("prices", help="download or update daily prices")
    prices.add_argument(
        "listings", nargs="*", metavar="LISTING", help="default: all active listings"
    )
    prices.add_argument("--full", action="store_true", help="re-download the full history")

    statements = commands.add_parser(
        "statements", help="download financial statements and compute metrics"
    )
    statements.add_argument(
        "listings", nargs="*", metavar="LISTING", help="default: all active companies"
    )

    recompute = commands.add_parser(
        "recompute", help="recompute metrics from stored statements and prices"
    )
    recompute.add_argument(
        "listings", nargs="*", metavar="LISTING", help="default: all active companies"
    )

    sync_nse = commands.add_parser(
        "sync-nse",
        help="bulk-load all NSE-registered equity companies from NSE's EQUITY_L.csv",
    )
    sync_nse.add_argument(
        "--file",
        type=Path,
        help="local EQUITY_L.csv file (default: download from nsearchives.nseindia.com)",
    )
    sync_nse.add_argument(
        "--url",
        default=NSE_EQUITY_LIST_URL,
        help="override CSV download URL",
    )
    sync_nse.add_argument(
        "--all-series",
        action="store_true",
        help="include non-EQ series as well (default: EQ only)",
    )

    snapshots = commands.add_parser(
        "snapshots",
        help="quickly fetch Price and all 24 screener KPIs in parallel",
    )
    snapshots.add_argument(
        "symbols", nargs="*", metavar="SYMBOL", help="NSE symbols (default: --top large-caps)"
    )
    snapshots.add_argument(
        "--top",
        action="store_true",
        help="fetch top liquid NSE large-caps so page 1 is populated immediately",
    )
    snapshots.add_argument(
        "--all",
        action="store_true",
        help="fetch all active NSE companies in the database",
    )
    snapshots.add_argument(
        "--force",
        action="store_true",
        help="refresh even symbols already up-to-date for the current trading day",
    )
    snapshots.add_argument(
        "--workers",
        type=int,
        default=6,
        help="parallel worker threads (default: 6)",
    )

    commands.add_parser("status", help="show price coverage and recent runs")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    provider: MarketDataProvider | None = None,
    out: TextIO = sys.stdout,
) -> int:
    """Entry point; returns the process exit code. Tests inject settings and a provider."""
    args = build_parser().parse_args(argv)
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(levelname)s %(message)s")

    engine = create_db_engine(settings.database_url)
    try:
        session_factory = create_session_factory(engine)
        if args.command == "status":
            return _status(session_factory, out)
        if args.command == "sync-nse":
            return _sync_nse(session_factory, args, out)
        if args.command == "snapshots":
            return _snapshots(session_factory, args, out)
        if args.command == "recompute":
            return _statements(session_factory, None, settings, args, out, fetch=False)
        provider = provider or create_provider(settings)
        if args.command == "add":
            return _add(session_factory, provider, args, out)
        if args.command == "statements":
            return _statements(session_factory, provider, settings, args, out, fetch=True)
        return _prices(session_factory, provider, settings, args, out)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return 2
    finally:
        engine.dispose()


def _add(
    session_factory: sessionmaker[Session],
    provider: MarketDataProvider,
    args: argparse.Namespace,
    out: TextIO,
) -> int:
    refs = [ListingRef.parse(text) for text in args.listings]
    if args.file is not None:
        refs += read_listing_file(args.file.read_text(encoding="utf-8").splitlines())
    if not refs:
        raise ValueError("give at least one listing or --file")

    results = add_listings(session_factory, provider, refs)
    for result in results:
        print(f"{str(result.ref):<20} {result.outcome:<7} {result.detail}", file=out)
    added = sum(r.outcome == "added" for r in results)
    failed = sum(r.outcome == "failed" for r in results)
    print(
        f"{added} added, {len(results) - added - failed} already present, {failed} failed", file=out
    )
    if added:
        print("Next: python -m app.ingestion prices", file=out)
    return 1 if failed else 0


def _prices(
    session_factory: sessionmaker[Session],
    provider: MarketDataProvider,
    settings: Settings,
    args: argparse.Namespace,
    out: TextIO,
) -> int:
    listing_ids: list[int] | None = None
    if args.listings:
        with session_factory() as session:
            repo = ListingRepository(session)
            listing_ids = []
            for text in args.listings:
                ref = ListingRef.parse(text)
                listing = repo.get_by_symbol(ref.exchange, ref.symbol)
                if listing is None:
                    raise ValueError(f"{ref} is not in the database; add it first")
                listing_ids.append(listing.id)

    config = PriceIngestionConfig(
        request_delay_seconds=settings.ingest_request_delay_seconds,
        max_attempts=settings.ingest_max_attempts,
        retry_backoff_seconds=settings.ingest_retry_backoff_seconds,
        overlap_days=settings.price_overlap_days,
    )
    ingestor = PriceIngestor(session_factory, provider, config, today=india_today)
    summary = ingestor.run(listing_ids, full=args.full)

    for o in summary.outcomes:
        if o.ok:
            note = f" ({o.reason})" if o.reason else ""
            print(f"{str(o.ref):<20} {o.mode:<8} {o.bars_written:>6} bars{note}", file=out)
        else:
            print(f"{str(o.ref):<20} FAILED   {o.error}", file=out)
    failed = len(summary.failed)
    print(
        f"Run #{summary.run_id} {summary.status}: "
        f"{len(summary.outcomes) - failed} succeeded, {failed} failed",
        file=out,
    )
    return 0 if summary.status == RunStatus.SUCCEEDED else 1


def _statements(
    session_factory: sessionmaker[Session],
    provider: MarketDataProvider | None,
    settings: Settings,
    args: argparse.Namespace,
    out: TextIO,
    *,
    fetch: bool,
) -> int:
    company_ids: list[int] | None = None
    if args.listings:
        with session_factory() as session:
            repo = ListingRepository(session)
            seen: set[int] = set()
            company_ids = []
            for text in args.listings:
                ref = ListingRef.parse(text)
                listing = repo.get_by_symbol(ref.exchange, ref.symbol)
                if listing is None:
                    raise ValueError(f"{ref} is not in the database; add it first")
                if listing.company_id not in seen:
                    seen.add(listing.company_id)
                    company_ids.append(listing.company_id)

    config = StatementIngestionConfig(
        request_delay_seconds=settings.ingest_request_delay_seconds,
        max_attempts=settings.ingest_max_attempts,
        retry_backoff_seconds=settings.ingest_retry_backoff_seconds,
    )
    ingestor = StatementIngestor(session_factory, provider, config)
    summary = ingestor.run(company_ids) if fetch else ingestor.recompute(company_ids)

    for o in summary.outcomes:
        if o.ok:
            if fetch:
                print(
                    f"{str(o.ref):<20} {o.items_written:>6} items, {o.metrics_written:>4} metrics",
                    file=out,
                )
            else:
                print(f"{str(o.ref):<20} {o.metrics_written:>4} metrics", file=out)
        else:
            print(f"{str(o.ref):<20} FAILED   {o.error}", file=out)
    failed = len(summary.failed)
    print(
        f"Run #{summary.run_id} {summary.status}: "
        f"{len(summary.outcomes) - failed} succeeded, {failed} failed",
        file=out,
    )
    return 0 if summary.status == RunStatus.SUCCEEDED else 1


def _sync_nse(
    session_factory: sessionmaker[Session],
    args: argparse.Namespace,
    out: TextIO,
) -> int:
    if args.file is not None:
        csv_text = args.file.read_text(encoding="utf-8-sig")
    else:
        csv_text = fetch_nse_equity_csv(args.url)
    rows = parse_nse_equity_csv(csv_text, include_all_series=args.all_series)
    if not rows:
        raise ValueError("no equity rows found in NSE CSV")
    summary = sync_nse_universe(session_factory, rows)
    print(
        f"NSE universe synced: {summary.total_rows} parsed, "
        f"{summary.added} added, {summary.existing} already present, "
        f"{summary.isins_updated} ISINs backfilled",
        file=out,
    )
    return 0


def _snapshots(
    session_factory: sessionmaker[Session],
    args: argparse.Namespace,
    out: TextIO,
) -> int:
    if args.all:
        with session_factory() as session:
            symbols = get_all_nse_symbols(session)
    else:
        symbols = [s.split(":", 1)[-1].upper() for s in args.symbols]
        if not symbols:
            symbols = list(TOP_NSE_SYMBOLS)

    def on_progress(done: int, total: int, ok: int, err: int) -> None:
        if total > 50:
            print(f"  [{done}/{total}] {ok} succeeded, {err} failed", file=out, flush=True)

    summary = ingest_snapshots(
        session_factory,
        symbols,
        max_workers=max(1, args.workers),
        only_stale=not args.force,
        progress_callback=on_progress,
    )
    print(
        f"Snapshots updated: {summary.succeeded}/{summary.total} succeeded, "
        f"{summary.failed} failed ({summary.skipped_fresh} fresh skipped)",
        file=out,
    )
    return 0 if summary.succeeded > 0 or summary.total == 0 else 1


def _status(session_factory: sessionmaker[Session], out: TextIO) -> int:
    with session_factory() as session:
        rows = session.execute(
            select(Listing, PriceCoverage)
            .outerjoin(PriceCoverage, PriceCoverage.listing_id == Listing.id)
            .order_by(Listing.exchange, Listing.symbol)
        ).all()
        runs = session.scalars(select(IngestionRun).order_by(IngestionRun.id.desc()).limit(5)).all()

        if not rows:
            print("No listings yet. Add some: python -m app.ingestion add NSE:RELIANCE", file=out)
            return 0
        print(f"{'LISTING':<20} {'FIRST':<10} {'LAST':<10} {'BARS':>6}  NOTE", file=out)
        for listing, coverage in rows:
            ref = f"{listing.exchange}:{listing.symbol}"
            if coverage is None or coverage.bar_count == 0:
                print(f"{ref:<20} {'-':<10} {'-':<10} {0:>6}  no prices yet", file=out)
                continue
            notes = [
                n
                for n, on in (
                    ("inactive", not listing.is_active),
                    ("needs backfill", coverage.needs_backfill),
                )
                if on
            ]
            print(
                f"{ref:<20} {coverage.first_date!s:<10} {coverage.last_date!s:<10} "
                f"{coverage.bar_count:>6}  {', '.join(notes)}",
                file=out,
            )
        if runs:
            print("\nRecent runs:", file=out)
            for run in runs:
                started = run.started_at.astimezone().strftime("%Y-%m-%d %H:%M")
                print(
                    f"  #{run.id:<4} {run.job:<8} {started}  {run.status:<9} "
                    f"{run.succeeded}/{run.total} ok",
                    file=out,
                )
    return 0
