import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Company, Exchange, Listing
from app.repositories import CompanyRepository, ListingRepository


def test_company_lookup_by_isin_is_case_insensitive(session: Session, company: Company) -> None:
    repo = CompanyRepository(session)
    assert repo.get_by_isin("ine002a01018") is company
    assert repo.get(company.id) is company
    assert repo.get_by_isin("INE000000000") is None


def test_listing_symbols_are_normalised_and_unique_per_exchange(
    session: Session, company: Company, listing: Listing
) -> None:
    repo = ListingRepository(session)
    assert listing.symbol == "RELIANCE"
    assert repo.get_by_symbol(Exchange.NSE, " reliance ") is listing
    assert repo.get_by_symbol(Exchange.BSE, "RELIANCE") is None

    bse = repo.add(company, Exchange.BSE, "RELIANCE")
    assert {item.exchange for item in company.listings} == {Exchange.NSE, Exchange.BSE}
    assert bse.currency == "INR"

    with pytest.raises(IntegrityError):
        repo.add(company, Exchange.NSE, "RELIANCE")


def test_search_matches_symbol_prefix_or_company_name(session: Session, listing: Listing) -> None:
    companies, listings = CompanyRepository(session), ListingRepository(session)
    relaxo = listings.add(companies.add("Relaxo Footwears Ltd"), Exchange.NSE, "RELAXO")
    tcs = listings.add(companies.add("Tata Consultancy Services Ltd"), Exchange.NSE, "TCS")
    listings.add(companies.add("Reliance Power Ltd"), Exchange.NSE, "RPOWER").is_active = False
    session.flush()

    assert [item.symbol for item in listings.search("rel")] == ["RELAXO", "RELIANCE"]
    assert listings.search("consultancy") == [tcs]
    assert listings.search("reliance") == [listing]  # inactive RPOWER is excluded
    assert listings.search("RELAXO") == [relaxo]
    assert listings.search("   ") == []
    assert listings.search("%") == []  # LIKE wildcards in the query are literal


def test_exact_symbol_match_comes_first(session: Session, listing: Listing) -> None:
    companies, listings = CompanyRepository(session), ListingRepository(session)
    listings.add(companies.add("ABB India Ltd"), Exchange.NSE, "ABB")
    listings.add(companies.add("Aarti Industries"), Exchange.NSE, "AARTIIND")
    listings.add(companies.add("Abbott India Ltd"), Exchange.NSE, "ABBOTINDIA")

    assert [item.symbol for item in listings.search("abb")] == ["ABB", "ABBOTINDIA"]


def test_search_prefers_nse_over_bse_for_same_symbol(
    session: Session, company: Company, listing: Listing
) -> None:
    listings = ListingRepository(session)
    bse = listings.add(company, Exchange.BSE, "RELIANCE")
    session.flush()

    assert listings.search("reliance") == [listing, bse]


def test_list_active_excludes_inactive(session: Session, listing: Listing) -> None:
    repo = ListingRepository(session)
    assert repo.list_active() == [listing]
    listing.is_active = False
    assert repo.list_active() == []
