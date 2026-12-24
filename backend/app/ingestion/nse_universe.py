"""Sync the full list of NSE-registered equities into the local database."""

import csv
import io
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Company, Exchange, Listing

NSE_EQUITY_LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/csv,*/*",
}


@dataclass(frozen=True, slots=True)
class NseEquityRow:
    symbol: str
    name: str
    series: str
    isin: str | None


@dataclass(frozen=True, slots=True)
class NseSyncSummary:
    total_rows: int
    added: int
    existing: int
    isins_updated: int


def fetch_nse_equity_csv(url: str = NSE_EQUITY_LIST_URL, *, timeout: float = 30.0) -> str:
    """Download NSE's official equity master CSV."""
    request = urllib.request.Request(url, headers=_DEFAULT_HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read()
    return raw.decode("utf-8-sig", errors="replace")


def parse_nse_equity_csv(
    csv_text: str, *, include_all_series: bool = False
) -> list[NseEquityRow]:
    """Parse NSE EQUITY_L.csv rows (handles leading whitespace in column headers)."""
    reader = csv.DictReader(io.StringIO(csv_text))
    rows: list[NseEquityRow] = []
    seen_symbols: set[str] = set()

    for raw_row in reader:
        normalized = {
            (key or "").strip().upper(): (value or "").strip() for key, value in raw_row.items()
        }
        symbol = normalized.get("SYMBOL", "").upper()
        name = normalized.get("NAME OF COMPANY", "").strip()
        series = normalized.get("SERIES", "").upper()
        isin_raw = normalized.get("ISIN NUMBER", "").upper()
        isin = isin_raw if len(isin_raw) == 12 else None

        if not symbol or not name:
            continue
        if not include_all_series and series != "EQ":
            continue
        if symbol in seen_symbols:
            continue
        seen_symbols.add(symbol)
        rows.append(NseEquityRow(symbol=symbol, name=name, series=series, isin=isin))

    return rows


def sync_nse_universe(
    session_factory: sessionmaker[Session],
    rows: Iterable[NseEquityRow],
) -> NseSyncSummary:
    """Bulk-insert NSE equity listings without making per-stock network calls.

    Existing NSE listings are preserved; missing ISINs are backfilled when safe.
    """
    row_list = list(rows)
    added = 0
    existing = 0
    isins_updated = 0

    with session_factory() as session:
        existing_listings: dict[str, Listing] = {
            listing.symbol: listing
            for listing in session.scalars(
                select(Listing).where(Listing.exchange == Exchange.NSE)
            ).all()
        }
        companies_by_isin: dict[str, Company] = {
            company.isin: company
            for company in session.scalars(
                select(Company).where(Company.isin.is_not(None))
            ).all()
            if company.isin
        }

        for row in row_list:
            listing = existing_listings.get(row.symbol)
            if listing is not None:
                existing += 1
                company = listing.company
                if (
                    row.isin
                    and company.isin is None
                    and row.isin not in companies_by_isin
                ):
                    company.isin = row.isin
                    companies_by_isin[row.isin] = company
                    isins_updated += 1
                continue

            company = companies_by_isin.get(row.isin) if row.isin else None
            if company is None:
                company = Company(name=row.name, isin=row.isin)
                session.add(company)
                session.flush()
                if row.isin:
                    companies_by_isin[row.isin] = company

            new_listing = Listing(
                company_id=company.id,
                exchange=Exchange.NSE,
                symbol=row.symbol,
                currency="INR",
            )
            session.add(new_listing)
            existing_listings[row.symbol] = new_listing
            added += 1

        session.commit()

    return NseSyncSummary(
        total_rows=len(row_list),
        added=added,
        existing=existing,
        isins_updated=isins_updated,
    )
