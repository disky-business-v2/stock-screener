import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import and_, delete, func, select
from sqlalchemy.orm import Session

from app.db.upsert import upsert
from app.domain.market_data import LineItem
from app.models import Metric, PeriodType, StatementLineItem, StatementType
from app.repositories._values import NOT_REPORTED, clean_float


@dataclass(frozen=True, slots=True)
class MetricValue:
    """A computed metric. If `value` is missing, `missing_reason` must say why."""

    metric: str
    period_type: PeriodType
    period_end: dt.date
    fiscal_year: int
    fiscal_quarter: int | None
    value: float | None
    missing_reason: str | None = None


class FinancialsRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # Raw statement line items -------------------------------------------------------------

    def upsert_line_items(
        self,
        company_id: int,
        items: Iterable[LineItem],
        *,
        provider: str,
        fetched_at: dt.datetime,
    ) -> int:
        rows = []
        for item in items:
            value = clean_float(item.value)
            rows.append(
                {
                    "company_id": company_id,
                    "statement": item.statement,
                    "period_type": item.period_type,
                    "period_end": item.period_end,
                    "line_item": item.line_item,
                    "value": value,
                    "missing_reason": None
                    if value is not None
                    else (item.missing_reason or NOT_REPORTED),
                    "currency": item.currency,
                    "provider": provider,
                    "fetched_at": fetched_at,
                }
            )
        return upsert(
            self.session,
            StatementLineItem,
            rows,
            key=("company_id", "statement", "period_type", "period_end", "line_item", "provider"),
            update=("value", "missing_reason", "currency", "fetched_at"),
        )

    def get_line_items(
        self,
        company_id: int,
        *,
        statement: StatementType | None = None,
        period_type: PeriodType | None = None,
    ) -> Sequence[StatementLineItem]:
        stmt = select(StatementLineItem).where(StatementLineItem.company_id == company_id)
        if statement is not None:
            stmt = stmt.where(StatementLineItem.statement == statement)
        if period_type is not None:
            stmt = stmt.where(StatementLineItem.period_type == period_type)
        stmt = stmt.order_by(
            StatementLineItem.statement,
            StatementLineItem.period_type,
            StatementLineItem.period_end,
            StatementLineItem.line_item,
        )
        return self.session.scalars(stmt).all()

    # Derived metrics ----------------------------------------------------------------------

    def upsert_metrics(
        self, company_id: int, values: Iterable[MetricValue], *, computed_at: dt.datetime
    ) -> int:
        rows = []
        for item in values:
            value = clean_float(item.value)
            if value is None and not item.missing_reason:
                raise ValueError(
                    f"Metric {item.metric!r} for {item.period_end} has no value and no "
                    "missing_reason"
                )
            rows.append(
                {
                    "company_id": company_id,
                    "metric": item.metric,
                    "period_type": item.period_type,
                    "period_end": item.period_end,
                    "fiscal_year": item.fiscal_year,
                    "fiscal_quarter": item.fiscal_quarter,
                    "value": value,
                    "missing_reason": None if value is not None else item.missing_reason,
                    "computed_at": computed_at,
                }
            )
        return upsert(
            self.session,
            Metric,
            rows,
            key=("company_id", "metric", "period_type", "period_end"),
            update=("fiscal_year", "fiscal_quarter", "value", "missing_reason", "computed_at"),
        )

    def get_metrics(
        self, company_id: int, *, period_type: PeriodType | None = None
    ) -> Sequence[Metric]:
        stmt = select(Metric).where(Metric.company_id == company_id)
        if period_type is not None:
            stmt = stmt.where(Metric.period_type == period_type)
        return self.session.scalars(
            stmt.order_by(Metric.metric, Metric.period_type, Metric.period_end)
        ).all()

    def delete_metrics(self, company_id: int) -> int:
        """Remove derived metrics for a company before recomputation."""
        result = self.session.execute(delete(Metric).where(Metric.company_id == company_id))
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def latest_metric_values(self, metric: str, period_type: PeriodType) -> Sequence[Metric]:
        """Each company's most recent value of one metric (the basis of a screen)."""
        latest = (
            select(Metric.company_id, func.max(Metric.period_end).label("period_end"))
            .where(Metric.metric == metric, Metric.period_type == period_type)
            .group_by(Metric.company_id)
            .subquery()
        )
        stmt = (
            select(Metric)
            .join(
                latest,
                and_(
                    Metric.company_id == latest.c.company_id,
                    Metric.period_end == latest.c.period_end,
                ),
            )
            .where(Metric.metric == metric, Metric.period_type == period_type)
            .order_by(Metric.company_id)
        )
        return self.session.scalars(stmt).all()
