import datetime as dt
import math

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.domain.market_data import LineItem
from app.models import Company, PeriodType, StatementType
from app.repositories import CompanyRepository, FinancialsRepository, MetricValue
from app.repositories._values import NOT_REPORTED

FY24, FY25 = dt.date(2024, 3, 31), dt.date(2025, 3, 31)


def _revenue(period_end: dt.date, value: float | None) -> LineItem:
    return LineItem(StatementType.INCOME, PeriodType.ANNUAL, period_end, "Total Revenue", value)


def test_line_items_upsert_and_filter(session: Session, company: Company) -> None:
    repo = FinancialsRepository(session)
    items = [
        _revenue(FY24, 9.0e12),
        _revenue(FY25, 9.6e12),
        LineItem(StatementType.BALANCE_SHEET, PeriodType.ANNUAL, FY25, "Total Assets", 1.9e13),
    ]
    assert repo.upsert_line_items(company.id, items, provider="test", fetched_at=utcnow()) == 3
    repo.upsert_line_items(
        company.id, [_revenue(FY25, 9.7e12)], provider="test", fetched_at=utcnow()
    )

    income = repo.get_line_items(company.id, statement=StatementType.INCOME)
    assert [(i.period_end, i.value) for i in income] == [(FY24, 9.0e12), (FY25, 9.7e12)]
    assert len(repo.get_line_items(company.id)) == 3
    assert repo.get_line_items(company.id, period_type=PeriodType.QUARTERLY) == []


def test_missing_line_item_is_null_with_a_reason(session: Session, company: Company) -> None:
    repo = FinancialsRepository(session)
    repo.upsert_line_items(
        company.id,
        [
            _revenue(FY24, math.nan),
            LineItem(
                StatementType.INCOME,
                PeriodType.ANNUAL,
                FY25,
                "EBITDA",
                None,
                missing_reason="restated",
            ),
        ],
        provider="test",
        fetched_at=utcnow(),
    )

    rows = {i.line_item: i for i in repo.get_line_items(company.id)}
    assert (rows["Total Revenue"].value, rows["Total Revenue"].missing_reason) == (
        None,
        NOT_REPORTED,
    )
    assert (rows["EBITDA"].value, rows["EBITDA"].missing_reason) == (None, "restated")


def test_database_rejects_null_without_a_reason(session: Session, company: Company) -> None:
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO statement_line_items (company_id, statement, period_type, period_end, "
                "line_item, value, missing_reason, currency, provider, fetched_at) VALUES "
                "(:cid, 'income', 'annual', '2025-03-31', 'X', NULL, NULL, 'INR', 't', "
                "'2025-04-01')"
            ),
            {"cid": company.id},
        )


def _metric(
    period_end: dt.date, fy: int, value: float | None, reason: str | None = None
) -> MetricValue:
    return MetricValue("roe", PeriodType.ANNUAL, period_end, fy, None, value, reason)


def test_metrics_upsert_and_latest_value_per_company(session: Session, company: Company) -> None:
    repo = FinancialsRepository(session)
    other = CompanyRepository(session).add("Infosys Ltd")
    repo.upsert_metrics(
        company.id, [_metric(FY24, 2024, 0.09), _metric(FY25, 2025, 0.08)], computed_at=utcnow()
    )
    repo.upsert_metrics(
        other.id, [_metric(FY24, 2024, None, "negative_equity")], computed_at=utcnow()
    )
    repo.upsert_metrics(company.id, [_metric(FY25, 2025, 0.085)], computed_at=utcnow())

    latest = {m.company_id: m for m in repo.latest_metric_values("roe", PeriodType.ANNUAL)}
    assert (latest[company.id].period_end, latest[company.id].value) == (FY25, 0.085)
    assert (latest[other.id].value, latest[other.id].missing_reason) == (None, "negative_equity")
    assert repo.latest_metric_values("roe", PeriodType.TTM) == []
    assert len(repo.get_metrics(company.id, period_type=PeriodType.ANNUAL)) == 2


def test_metric_without_value_or_reason_is_refused(session: Session, company: Company) -> None:
    with pytest.raises(ValueError, match="no value and no missing_reason"):
        FinancialsRepository(session).upsert_metrics(
            company.id, [_metric(FY25, 2025, math.nan)], computed_at=utcnow()
        )


def test_fiscal_quarter_must_be_1_to_4(session: Session, company: Company) -> None:
    bad = MetricValue("roe", PeriodType.QUARTERLY, FY25, 2025, 5, 0.1)
    with pytest.raises(IntegrityError):
        FinancialsRepository(session).upsert_metrics(company.id, [bad], computed_at=utcnow())
