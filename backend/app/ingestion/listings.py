"""Adding listings to the database from provider profiles."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session, sessionmaker

from app.domain.market_data import ListingRef
from app.models import Company
from app.providers import MarketDataProvider, ProviderError
from app.repositories import CompanyRepository, ListingRepository


@dataclass(frozen=True, slots=True)
class AddResult:
    ref: ListingRef
    outcome: Literal["added", "exists", "failed"]
    detail: str


def add_listings(
    session_factory: sessionmaker[Session],
    provider: MarketDataProvider,
    refs: Iterable[ListingRef],
) -> list[AddResult]:
    """Create a company and listing for each ref, using the provider's profile.

    A listing whose ISIN matches an existing company is attached to that company, so NSE and
    BSE listings of one company share fundamentals. Without an ISIN a new company is created.
    """
    results = []
    for ref in dict.fromkeys(refs):  # de-duplicate, keep order
        with session_factory() as session:
            listings = ListingRepository(session)
            existing = listings.get_by_symbol(ref.exchange, ref.symbol)
            if existing is not None:
                results.append(AddResult(ref, "exists", existing.company.name))
                continue
            try:
                profile = provider.get_profile(ref)
            except ProviderError as exc:
                results.append(AddResult(ref, "failed", str(exc)))
                continue

            companies = CompanyRepository(session)
            company: Company | None = companies.get_by_isin(profile.isin) if profile.isin else None
            if company is None:
                company = companies.add(
                    profile.name,
                    isin=profile.isin,
                    sector=profile.sector,
                    industry=profile.industry,
                )
            listings.add(company, ref.exchange, ref.symbol)
            session.commit()
            results.append(AddResult(ref, "added", profile.name))
    return results


def read_listing_file(lines: Iterable[str]) -> list[ListingRef]:
    """One listing per line ("NSE:RELIANCE", "BSE:RELIANCE" or "RELIANCE"); # starts a comment."""
    refs = []
    for number, raw in enumerate(lines, start=1):
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        try:
            refs.append(ListingRef.parse(text))
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}") from None
    return refs
