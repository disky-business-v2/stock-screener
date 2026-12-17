from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.models.enums import Exchange, str_enum


class Company(Base):
    """A company. Fundamentals belong here; it may be listed on NSE, BSE or both."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    sector: Mapped[str | None] = mapped_column(String(128))
    industry: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    listings: Mapped[list[Listing]] = relationship(
        back_populates="company", cascade="all, delete-orphan", passive_deletes=True
    )


class Listing(Base):
    """A company's listing on one exchange. Prices, coverage and watchlist items attach here.

    `symbol` is the listing's trading symbol (e.g. RELIANCE on both NSE and BSE); providers map
    it to their own ticker format (RELIANCE.NS / RELIANCE.BO for yfinance). Use BSE trading
    symbols, not numeric BSE scrip codes: Yahoo does not know 500325.BO.
    """

    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("exchange", "symbol"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    exchange: Mapped[Exchange] = mapped_column(str_enum(Exchange, "exchange"))
    symbol: Mapped[str] = mapped_column(String(32))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    company: Mapped[Company] = relationship(back_populates="listings")
