import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.db import Base
from app.db.base import utcnow
from app.domain.market_data import DailyBar, LineItem
from app.ingestion.statements import recompute_company_metrics
from app.models import Exchange, PeriodType, StatementType
from app.repositories import (
    CompanyRepository,
    FinancialsRepository,
    ListingRepository,
    PriceRepository,
)


@pytest.fixture
def company_client(client: TestClient) -> tuple[TestClient, int]:
    engine = client.app.state.engine  # type: ignore[attr-defined]
    Base.metadata.create_all(engine)
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    fetched = utcnow()

    with sf() as session:
        companies = CompanyRepository(session)
        listings = ListingRepository(session)
        prices = PriceRepository(session)
        financials = FinancialsRepository(session)

        rel = companies.add(
            "Reliance Industries Ltd",
            isin="INE002A01018",
            sector="Energy",
            industry="Oil & Gas",
        )
        nse = listings.add(rel, Exchange.NSE, "RELIANCE")
        listings.add(rel, Exchange.BSE, "RELIANCE")

        prices.upsert_daily_bars(
            nse.id,
            [DailyBar(dt.date(2026, 3, 31), 1400.0, 1450.0, 1390.0, 1440.0, 1440.0, 10000)],
            provider="fixture",
            fetched_at=fetched,
        )
        prices.refresh_coverage(nse.id, fetched_at=fetched)

        items = [
            LineItem(
                StatementType.INCOME,
                PeriodType.ANNUAL,
                dt.date(2024, 3, 31),
                "TotalRevenue",
                8000.0,
            ),
            LineItem(
                StatementType.INCOME,
                PeriodType.ANNUAL,
                dt.date(2025, 3, 31),
                "TotalRevenue",
                9000.0,
            ),
            LineItem(
                StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "NetIncome", 900.0
            ),
            LineItem(StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "EBITDA", None),
            LineItem(
                StatementType.BALANCE_SHEET,
                PeriodType.ANNUAL,
                dt.date(2025, 3, 31),
                "StockholdersEquity",
                4500.0,
            ),
            LineItem(
                StatementType.BALANCE_SHEET,
                PeriodType.ANNUAL,
                dt.date(2025, 3, 31),
                "OrdinarySharesNumber",
                100.0,
            ),
        ]
        for q in (
            dt.date(2025, 6, 30),
            dt.date(2025, 9, 30),
            dt.date(2025, 12, 31),
            dt.date(2026, 3, 31),
        ):
            items.extend(
                [
                    LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "TotalRevenue", 2500.0),
                    LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "NetIncome", 250.0),
                    LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "EBITDA", 400.0),
                    LineItem(
                        StatementType.BALANCE_SHEET,
                        PeriodType.QUARTERLY,
                        q,
                        "StockholdersEquity",
                        5000.0,
                    ),
                    LineItem(
                        StatementType.BALANCE_SHEET,
                        PeriodType.QUARTERLY,
                        q,
                        "OrdinarySharesNumber",
                        100.0,
                    ),
                ]
            )
        financials.upsert_line_items(rel.id, items, provider="fixture", fetched_at=fetched)
        recompute_company_metrics(session, rel.id, computed_at=fetched)
        session.commit()
        cid = rel.id

    return client, cid


def test_get_company_detail_and_404(company_client: tuple[TestClient, int]) -> None:
    client, cid = company_client

    resp = client.get(f"/api/v1/companies/{cid}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Reliance Industries Ltd"
    assert [item["exchange"] for item in body["listings"]] == ["NSE", "BSE"]
    assert body["listings"][0]["latest_close"] == 1440.0
    assert body["listings"][1]["latest_close"] is None

    # TTM metrics preferred over annual, while annual-only growth is still present
    assert body["latest_metrics"]["revenue"]["period_type"] == "ttm"
    assert body["latest_metrics"]["revenue"]["value"] == 10000.0
    assert body["latest_metrics"]["revenue"]["period_label"] == "Q4 FY2026"
    assert body["latest_metrics"]["revenue_growth_yoy"]["period_type"] == "annual"
    assert body["latest_metrics"]["revenue_growth_yoy"]["period_label"] == "FY2025"

    assert client.get("/api/v1/companies/99999").status_code == 404


def test_get_company_statements_filters_and_missing_values(
    company_client: tuple[TestClient, int],
) -> None:
    client, cid = company_client

    resp = client.get(f"/api/v1/companies/{cid}/statements?statement=income&period_type=annual")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["tables"]) == 1
    table = body["tables"][0]
    assert table["statement"] == "income"
    assert table["period_type"] == "annual"
    assert [p["period_label"] for p in table["periods"]] == ["FY2025", "FY2024"]

    rows = {r["line_item"]: r["cells"] for r in table["rows"]}
    assert rows["EBITDA"]["2025-03-31"]["value"] is None
    assert rows["EBITDA"]["2025-03-31"]["missing_reason"] == "not_reported"
    assert rows["TotalRevenue"]["2025-03-31"]["value"] == 9000.0

    assert client.get(f"/api/v1/companies/{cid}/statements?period_type=ttm").status_code == 422


def test_get_company_metrics_filters_by_period_type(
    company_client: tuple[TestClient, int],
) -> None:
    client, cid = company_client

    ttm = client.get(f"/api/v1/companies/{cid}/metrics?period_type=ttm")
    assert ttm.status_code == 200
    metrics = {m["metric"]: m for m in ttm.json()["metrics"]}
    assert metrics["pe_ratio"]["value"] == pytest.approx(144000.0 / 1000.0)
    assert metrics["roe"]["value"] == pytest.approx(1000.0 / 5000.0)
