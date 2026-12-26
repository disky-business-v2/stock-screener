import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.db import Base
from app.db.base import utcnow
from app.domain.market_data import DailyBar
from app.models import Exchange, PeriodType
from app.repositories import (
    CompanyRepository,
    FinancialsRepository,
    ListingRepository,
    MetricValue,
    PriceRepository,
)


@pytest.fixture
def screener_client(client: TestClient) -> TestClient:
    engine = client.app.state.engine  # type: ignore[attr-defined]
    Base.metadata.create_all(engine)
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    now = utcnow()
    q_end = dt.date(2026, 3, 31)
    fy_end = dt.date(2025, 3, 31)

    with sf() as session:
        companies = CompanyRepository(session)
        listings = ListingRepository(session)
        prices = PriceRepository(session)
        financials = FinancialsRepository(session)

        # 1. Alpha IT: NSE, high ROE, moderate P/E
        alpha = companies.add("Alpha Tech Ltd", sector="IT")
        l_alpha = listings.add(alpha, Exchange.NSE, "ALPHA")
        prices.upsert_daily_bars(
            l_alpha.id,
            [DailyBar(q_end, 100.0, 102.0, 99.0, 100.0, 100.0, 1000)],
            provider="fixture",
            fetched_at=now,
        )
        financials.upsert_metrics(
            alpha.id,
            [
                MetricValue("market_cap", PeriodType.TTM, q_end, 2026, 4, 5000.0),
                MetricValue("pe_ratio", PeriodType.TTM, q_end, 2026, 4, 18.0),
                MetricValue("roe", PeriodType.TTM, q_end, 2026, 4, 0.25),
                MetricValue("revenue_growth_yoy", PeriodType.ANNUAL, fy_end, 2025, None, 0.15),
            ],
            computed_at=now,
        )

        # 2. Beta Energy: NSE & BSE, largest market cap, lower ROE
        beta = companies.add("Beta Energy Ltd", sector="Energy")
        l_beta = listings.add(beta, Exchange.NSE, "BETA")
        listings.add(beta, Exchange.BSE, "BETA")
        prices.upsert_daily_bars(
            l_beta.id,
            [DailyBar(q_end, 500.0, 510.0, 495.0, 505.0, 505.0, 5000)],
            provider="fixture",
            fetched_at=now,
        )
        financials.upsert_metrics(
            beta.id,
            [
                MetricValue("market_cap", PeriodType.TTM, q_end, 2026, 4, 20000.0),
                MetricValue("pe_ratio", PeriodType.TTM, q_end, 2026, 4, 12.0),
                MetricValue("roe", PeriodType.TTM, q_end, 2026, 4, 0.12),
            ],
            computed_at=now,
        )

        # 3. Gamma Loss Co: BSE only, negative equity -> roe is NULL with missing_reason
        gamma = companies.add("Gamma Loss Ltd", sector="IT")
        listings.add(gamma, Exchange.BSE, "GAMMA")
        financials.upsert_metrics(
            gamma.id,
            [
                MetricValue("market_cap", PeriodType.TTM, q_end, 2026, 4, 1000.0),
                MetricValue(
                    "pe_ratio", PeriodType.TTM, q_end, 2026, 4, None, "non_positive_earnings"
                ),
                MetricValue("roe", PeriodType.TTM, q_end, 2026, 4, None, "negative_equity"),
            ],
            computed_at=now,
        )
        session.commit()

    return client


def test_screener_catalog_lists_metrics(screener_client: TestClient) -> None:
    resp = screener_client.get("/api/v1/screener/metrics")
    assert resp.status_code == 200
    keys = {item["key"] for item in resp.json()["items"]}
    assert {"market_cap", "pe_ratio", "roe", "roce", "revenue_growth_yoy"} <= keys


def test_screener_filters_sorts_and_preserves_missing_reasons(
    screener_client: TestClient,
) -> None:
    # Unfiltered query: Beta (20k) -> Alpha (5k) -> Gamma (1k), mixed TTM + annual column
    all_resp = screener_client.post(
        "/api/v1/screener/query",
        json={"columns": ["market_cap", "roe", "revenue_growth_yoy"]},
    )
    assert all_resp.status_code == 200
    body = all_resp.json()
    assert body["total"] == 3
    assert [r["symbol"] for r in body["rows"]] == ["BETA", "ALPHA", "GAMMA"]
    assert body["rows"][0]["latest_close"] == 505.0
    assert body["rows"][1]["metrics"]["revenue_growth_yoy"]["value"] == pytest.approx(0.15)
    assert body["rows"][2]["metrics"]["roe"] == {
        "value": None,
        "missing_reason": "negative_equity",
        "period_type": "ttm",
        "period_end": "2026-03-31",
    }

    # Filter ROE <= 0.30 must NOT treat Gamma's NULL roe as 0
    roe_filtered = screener_client.post(
        "/api/v1/screener/query",
        json={
            "filters": [{"metric": "roe", "op": "lte", "value": 0.30, "period_type": "ttm"}],
            "sort_by": "pe_ratio",
            "sort_dir": "asc",
        },
    )
    assert roe_filtered.status_code == 200
    assert [r["symbol"] for r in roe_filtered.json()["rows"]] == ["BETA", "ALPHA"]

    # Between + sector + exchange filter
    it_filtered = screener_client.post(
        "/api/v1/screener/query",
        json={
            "sector": "it",
            "exchange": "NSE",
            "filters": [{"metric": "pe_ratio", "op": "between", "value": 10.0, "value_to": 20.0}],
        },
    )
    assert it_filtered.status_code == 200
    assert [r["symbol"] for r in it_filtered.json()["rows"]] == ["ALPHA"]


def test_screener_sorts_nulls_last_and_validates_between(screener_client: TestClient) -> None:
    resp = screener_client.post(
        "/api/v1/screener/query",
        json={"sort_by": "pe_ratio", "sort_dir": "asc"},
    )
    assert resp.status_code == 200
    # Beta (12), Alpha (18), Gamma (NULL last)
    assert [r["symbol"] for r in resp.json()["rows"]] == ["BETA", "ALPHA", "GAMMA"]

    bad = screener_client.post(
        "/api/v1/screener/query",
        json={
            "filters": [{"metric": "pe_ratio", "op": "between", "value": 20.0, "value_to": 10.0}]
        },
    )
    assert bad.status_code == 422


def test_screener_ignores_newer_null_metric_shadowing(screener_client: TestClient) -> None:
    sf = screener_client.app.state.session_factory  # type: ignore[attr-defined]
    newer_day = dt.date(2026, 12, 25)
    with sf() as session:
        beta = ListingRepository(session).get_by_symbol(Exchange.NSE, "BETA")
        assert beta is not None
        FinancialsRepository(session).upsert_metrics(
            beta.company_id,
            [
                MetricValue(
                    "market_cap", PeriodType.TTM, newer_day, 2027, None, None, "unavailable"
                ),
            ],
            computed_at=utcnow(),
        )
        session.commit()

    resp = screener_client.post(
        "/api/v1/screener/query",
        json={"columns": ["market_cap"], "sort_by": "market_cap", "sort_dir": "desc"},
    )
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    assert rows[0]["symbol"] == "BETA"
    assert rows[0]["metrics"]["market_cap"]["value"] == 20000.0
