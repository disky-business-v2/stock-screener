import datetime as dt

from sqlalchemy import BigInteger, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.models.enums import CorporateActionType, str_enum


class DailyPriceBar(Base):
    """One daily OHLCV bar exactly as received from a provider. Missing values are NULL."""

    __tablename__ = "price_bars_daily"

    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[dt.date] = mapped_column(primary_key=True)
    open: Mapped[float | None]
    high: Mapped[float | None]
    low: Mapped[float | None]
    close: Mapped[float | None]
    adj_close: Mapped[float | None]
    volume: Mapped[int | None] = mapped_column(BigInteger)
    provider: Mapped[str] = mapped_column(String(32))
    fetched_at: Mapped[dt.datetime]


class PriceCoverage(Base):
    """Summary of the stored daily history of one listing, recomputed from its bars."""

    __tablename__ = "price_coverage"

    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True
    )
    first_date: Mapped[dt.date | None]
    last_date: Mapped[dt.date | None]
    bar_count: Mapped[int] = mapped_column(default=0)
    last_fetched_at: Mapped[dt.datetime | None]
    # Set to force a full re-download (e.g. by `prices --full` or a failed consistency check).
    needs_backfill: Mapped[bool] = mapped_column(default=False)
    # Latest split/dividend ex-date already reflected in the stored (adjusted) history. A known
    # action dated after this, and on or before today, means the history must be re-downloaded.
    adjusted_through: Mapped[dt.date | None]
    updated_at: Mapped[dt.datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CorporateAction(Base):
    """A split (value = new shares per old share, e.g. 2.0 for 2:1) or dividend (₹ per share)."""

    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("listing_id", "ex_date", "action_type", name="uq_corporate_actions_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), index=True
    )
    ex_date: Mapped[dt.date]
    action_type: Mapped[CorporateActionType] = mapped_column(
        str_enum(CorporateActionType, "action_type")
    )
    value: Mapped[float]
    provider: Mapped[str] = mapped_column(String(32))
    fetched_at: Mapped[dt.datetime]
