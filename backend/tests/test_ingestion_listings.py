from sqlalchemy import Engine

from app.db import create_session_factory
from app.domain.market_data import CompanyProfile, ListingRef
from app.ingestion.listings import add_listings
from app.models import Exchange
from app.providers import FixtureListing, FixtureProvider
from app.repositories import ListingRepository

NSE = ListingRef(Exchange.NSE, "RELIANCE")
BSE = ListingRef(Exchange.BSE, "RELIANCE")


def test_listings_with_the_same_isin_share_a_company(engine: Engine) -> None:
    profile = CompanyProfile("Reliance Industries Ltd", isin="INE002A01018", sector="Energy")
    provider = FixtureProvider({NSE: FixtureListing(profile), BSE: FixtureListing(profile)})
    factory = create_session_factory(engine)

    results = add_listings(factory, provider, [NSE, BSE, NSE])

    assert [(r.ref, r.outcome) for r in results] == [(NSE, "added"), (BSE, "added")]
    with factory() as session:
        repo = ListingRepository(session)
        nse = repo.get_by_symbol(Exchange.NSE, "RELIANCE")
        bse = repo.get_by_symbol(Exchange.BSE, "RELIANCE")
        assert nse is not None and bse is not None
        assert nse.company_id == bse.company_id
        assert nse.company.sector == "Energy"


def test_listings_without_isin_get_separate_companies(engine: Engine) -> None:
    profile = CompanyProfile("Reliance Industries Ltd")
    provider = FixtureProvider({NSE: FixtureListing(profile), BSE: FixtureListing(profile)})
    factory = create_session_factory(engine)

    add_listings(factory, provider, [NSE, BSE])

    with factory() as session:
        repo = ListingRepository(session)
        nse = repo.get_by_symbol(Exchange.NSE, "RELIANCE")
        bse = repo.get_by_symbol(Exchange.BSE, "RELIANCE")
        assert nse is not None and bse is not None
        assert nse.company_id != bse.company_id
