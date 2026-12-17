import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Exchange, Listing
from app.repositories import CompanyRepository, ListingRepository, WatchlistRepository


def test_create_rename_and_list_watchlists(session: Session) -> None:
    repo = WatchlistRepository(session)
    banks = repo.create("  Banks ")
    repo.create("IT")

    assert banks.name == "Banks"
    assert [w.name for w in repo.list_all()] == ["Banks", "IT"]
    assert repo.get_by_name("Banks") is banks

    repo.rename(banks, "PSU Banks")
    assert repo.get(banks.id).name == "PSU Banks"  # type: ignore[union-attr]


def test_watchlist_names_must_be_unique_and_non_empty(session: Session) -> None:
    repo = WatchlistRepository(session)
    repo.create("Core")
    with pytest.raises(ValueError):
        repo.create("   ")
    with pytest.raises(IntegrityError):
        repo.create("Core")


def test_add_and_remove_listings(session: Session, listing: Listing) -> None:
    repo = WatchlistRepository(session)
    other = ListingRepository(session).add(
        CompanyRepository(session).add("TCS"), Exchange.NSE, "TCS"
    )
    watchlist = repo.create("Core")

    first, created = repo.get_or_add_listing(watchlist.id, listing.id)
    assert created is True
    again, created_again = repo.get_or_add_listing(watchlist.id, listing.id)
    assert again is first
    assert created_again is False
    assert repo.add_listing(watchlist.id, listing.id) is first  # idempotent
    repo.add_listing(watchlist.id, other.id)

    listed = repo.list_with_items()
    assert len(listed) == 1
    assert [item.listing_id for item in listed[0].items] == [listing.id, other.id]

    items = repo.items(watchlist.id)
    assert {item.listing.symbol for item in items} == {"RELIANCE", "TCS"}
    assert items[0].listing.company.name  # listing and company are loaded

    assert repo.remove_listing(watchlist.id, other.id) is True
    assert repo.remove_listing(watchlist.id, other.id) is False
    assert [item.listing_id for item in repo.items(watchlist.id)] == [listing.id]


def test_deleting_a_watchlist_or_listing_removes_its_items(
    session: Session, listing: Listing
) -> None:
    repo = WatchlistRepository(session)
    keep, drop = repo.create("Keep"), repo.create("Drop")
    repo.add_listing(keep.id, listing.id)
    repo.add_listing(drop.id, listing.id)

    repo.delete(drop)
    assert repo.items(keep.id)[0].listing_id == listing.id

    session.delete(listing)
    session.flush()
    session.expire_all()
    assert repo.items(keep.id) == []
