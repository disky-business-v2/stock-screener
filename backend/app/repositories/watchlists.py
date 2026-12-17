from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Listing, Watchlist, WatchlistItem


class WatchlistRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_all(self) -> Sequence[Watchlist]:
        return self.session.scalars(select(Watchlist).order_by(Watchlist.name)).all()

    def list_with_items(self) -> Sequence[Watchlist]:
        """All watchlists ordered by name, with items eagerly loaded."""
        stmt = (
            select(Watchlist)
            .options(selectinload(Watchlist.items))
            .order_by(Watchlist.name)
        )
        return self.session.scalars(stmt).all()

    def get(self, watchlist_id: int) -> Watchlist | None:
        return self.session.get(Watchlist, watchlist_id)

    def get_by_name(self, name: str) -> Watchlist | None:
        stmt = select(Watchlist).where(Watchlist.name == name.strip())
        return self.session.scalars(stmt).one_or_none()

    def create(self, name: str) -> Watchlist:
        """Create a watchlist. A duplicate name raises IntegrityError on flush."""
        watchlist = Watchlist(name=_clean_name(name))
        self.session.add(watchlist)
        self.session.flush()
        return watchlist

    def rename(self, watchlist: Watchlist, name: str) -> Watchlist:
        watchlist.name = _clean_name(name)
        self.session.flush()
        return watchlist

    def delete(self, watchlist: Watchlist) -> None:
        self.session.delete(watchlist)
        self.session.flush()

    def get_item(self, watchlist_id: int, listing_id: int) -> WatchlistItem | None:
        return self.session.get(WatchlistItem, (watchlist_id, listing_id))

    def get_or_add_listing(
        self, watchlist_id: int, listing_id: int
    ) -> tuple[WatchlistItem, bool]:
        """Add a listing if missing; returns ``(item, created)``."""
        item = self.get_item(watchlist_id, listing_id)
        if item is not None:
            return item, False
        item = WatchlistItem(watchlist_id=watchlist_id, listing_id=listing_id)
        self.session.add(item)
        self.session.flush()
        return item, True

    def add_listing(self, watchlist_id: int, listing_id: int) -> WatchlistItem:
        """Add a listing; adding one that is already there returns the existing item."""
        item, _ = self.get_or_add_listing(watchlist_id, listing_id)
        return item

    def remove_listing(self, watchlist_id: int, listing_id: int) -> bool:
        item = self.session.get(WatchlistItem, (watchlist_id, listing_id))
        if item is None:
            return False
        self.session.delete(item)
        self.session.flush()
        return True

    def items(self, watchlist_id: int) -> Sequence[WatchlistItem]:
        """Items in the order they were added, with listing and company loaded."""
        stmt = (
            select(WatchlistItem)
            .where(WatchlistItem.watchlist_id == watchlist_id)
            .options(selectinload(WatchlistItem.listing).selectinload(Listing.company))
            .order_by(WatchlistItem.added_at, WatchlistItem.listing_id)
        )
        return self.session.scalars(stmt).all()


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Watchlist name must not be empty")
    return cleaned
