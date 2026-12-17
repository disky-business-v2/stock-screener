import datetime as dt

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PeriodType, StatementType, str_enum

# A value may be NULL only when the row says why. Missing data is never stored as zero.
_VALUE_OR_REASON = "value IS NOT NULL OR missing_reason IS NOT NULL"


class StatementLineItem(Base):
    """One raw financial statement line (e.g. "Total Revenue") for one period, as received.

    `line_item` keeps the provider's own label; mapping labels to metrics happens in analytics.
    Values are in absolute units of `currency` (rupees, not lakh or crore).
    """

    __tablename__ = "statement_line_items"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "statement",
            "period_type",
            "period_end",
            "line_item",
            "provider",
            name="uq_statement_line_items_key",
        ),
        CheckConstraint(_VALUE_OR_REASON, name="value_or_reason"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    statement: Mapped[StatementType] = mapped_column(str_enum(StatementType, "statement_type"))
    period_type: Mapped[PeriodType] = mapped_column(str_enum(PeriodType, "period_type"))
    period_end: Mapped[dt.date]
    line_item: Mapped[str] = mapped_column(String(128))
    value: Mapped[float | None]
    missing_reason: Mapped[str | None] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    provider: Mapped[str] = mapped_column(String(32))
    fetched_at: Mapped[dt.datetime]


class Metric(Base):
    """A derived metric (ratio, growth rate, ...) for one company and period. Recomputable.

    Fiscal year follows the Indian convention: the year ending 31 March 2025 is FY2025 and
    Q1 is April to June.
    """

    __tablename__ = "metrics"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "metric", "period_type", "period_end", name="uq_metrics_key"
        ),
        CheckConstraint(_VALUE_OR_REASON, name="value_or_reason"),
        CheckConstraint("fiscal_quarter BETWEEN 1 AND 4", name="fiscal_quarter_range"),
        # Screening reads one metric across all companies.
        Index("ix_metrics_metric_period", "metric", "period_type", "period_end"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String(64))
    period_type: Mapped[PeriodType] = mapped_column(str_enum(PeriodType, "period_type"))
    period_end: Mapped[dt.date]
    fiscal_year: Mapped[int]
    fiscal_quarter: Mapped[int | None]
    value: Mapped[float | None]
    missing_reason: Mapped[str | None] = mapped_column(String(64))
    computed_at: Mapped[dt.datetime]
