import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.db import Base
from app.db.base import utcnow
from app.domain.market_data import CorporateActionIn, DailyBar
from app.models import CorporateActionType, Exchange
from app.repositories import CompanyRepository, ListingRepository, PriceRepository


@pytest.fixture
def seeded_client(client: TestClient) -> TestClient:
    """TestClient with schema created and sample NSE/BSE listings + bars seeded."""
    engine = client.app.state.engine  # type: ignore[attr-defined]
    Base.metadata.create_all(engine)
    session_factory = client.app.state.session_factory  # type: ignore[attr-defined]
    fetched = utcnow()

    with session_factory() as session:
        companies = CompanyRepository(session)
        listings = ListingRepository(session)
        prices = PriceRepository(session)

        reliance = companies.add(
            "Reliance Industries Ltd",
            isin="INE002A01018",
            sector="Energy",
            industry="Oil & Gas",
        )
        nse_rel = listings.add(reliance, Exchange.NSE, "RELIANCE")
        bse_rel = listings.add(reliance, Exchange.BSE, "RELIANCE")

        tcs = companies.add("Tata Consultancy Services Ltd", isin="INE467B01029")
        listings.add(tcs, Exchange.NSE, "TCS")  # added, no price bars yet

        bars_nse = [
            DailyBar(dt.date(2024, 11, 29), 1200.0, 1220.0, 1190.0, 1210.0, 1200.0, 1000),
            DailyBar(dt.date(2025, 12, 17), 1300.0, 1320.0, 1295.0, 1315.0, 1310.0, 1200),
            DailyBar(dt.date(2026, 12, 14), 1400.0, 1410.0, 1390.0, 1405.0, 1405.0, 1500),
            DailyBar(dt.date(2026, 12, 17), 1406.0, 1430.0, 1400.0, 1425.0, 1425.0, None),
        ]
        prices.upsert_daily_bars(nse_rel.id, bars_nse, provider="fixture", fetched_at=fetched)
        cov_nse = prices.refresh_coverage(nse_rel.id, fetched_at=fetched)
        cov_nse.adjusted_through = dt.date(2026, 8, 14)

        prices.upsert_corporate_actions(
            nse_rel.id,
            [
                CorporateActionIn(dt.date(2026, 8, 14), CorporateActionType.DIVIDEND, 5.5),
                CorporateActionIn(dt.date(2024, 10, 28), CorporateActionType.SPLIT, 2.0),
            ],
            provider="fixture",
            fetched_at=fetched,
        )

        # Short BSE history to exercise `truncated=True` for 1Y
        bars_bse = [
            DailyBar(dt.date(2026, 12, 1), 1400.0, 1405.0, 1395.0, 1402.0, 1402.0, 300),
            DailyBar(dt.date(2026, 12, 17), 1406.0, 1428.0, 1401.0, 1424.0, 1424.0, 400),
        ]
        prices.upsert_daily_bars(bse_rel.id, bars_bse, provider="fixture", fetched_at=fetched)
        prices.refresh_coverage(bse_rel.id, fetched_at=fetched)
        session.commit()

    return client


def test_get_prices_default_one_year_daily(seeded_client: TestClient) -> None:
    response = seeded_client.get("/api/v1/listings/nse/reliance/prices")

    assert response.status_code == 200
    body = response.json()
    assert body["listing"]["exchange"] == "NSE"
    assert body["listing"]["symbol"] == "RELIANCE"
    assert body["listing"]["company_name"] == "Reliance Industries Ltd"
    assert body["coverage"]["first_date"] == "2024-11-29"
    assert body["coverage"]["last_date"] == "2026-12-17"
    assert body["coverage"]["bar_count"] == 4
    assert body["coverage"]["adjusted_through"] == "2026-08-14"
    assert body["range"] == {
        "period": "1Y",
        "interval": "daily",
        "requested_start": "2025-12-17",
        "requested_end": "2026-12-17",
        "effective_start": "2025-12-17",
        "effective_end": "2026-12-17",
        "truncated": False,
    }
    assert [bar["date"] for bar in body["bars"]] == [
        "2025-12-17",
        "2026-12-14",
        "2026-12-17",
    ]
    assert body["bars"][-1]["volume"] is None


def test_get_prices_resamples_weekly_and_monthly_and_flags_truncation(
    seeded_client: TestClient,
) -> None:
    weekly = seeded_client.get("/api/v1/listings/NSE/RELIANCE/prices?period=max&interval=weekly")
    assert weekly.status_code == 200
    weekly_body = weekly.json()
    assert weekly_body["range"]["period"] == "MAX"
    assert weekly_body["range"]["interval"] == "weekly"
    assert weekly_body["range"]["truncated"] is False
    # 2024-11-29, 2025-12-17, and the Dec 2026 week (14 + 17 merged into 2026-12-17)
    assert [b["date"] for b in weekly_body["bars"]] == [
        "2024-11-29",
        "2025-12-17",
        "2026-12-17",
    ]
    assert weekly_body["bars"][-1]["open"] == 1400.0
    assert weekly_body["bars"][-1]["high"] == 1430.0
    assert weekly_body["bars"][-1]["low"] == 1390.0
    assert weekly_body["bars"][-1]["close"] == 1425.0
    assert weekly_body["bars"][-1]["volume"] == 1500

    bse_monthly = seeded_client.get(
        "/api/v1/listings/BSE/RELIANCE/prices?period=1Y&interval=monthly"
    )
    assert bse_monthly.status_code == 200
    bse_body = bse_monthly.json()
    assert bse_body["range"]["truncated"] is True
    assert bse_body["range"]["effective_start"] == "2026-12-01"
    assert len(bse_body["bars"]) == 1
    assert bse_body["bars"][0]["volume"] == 700


def test_get_prices_custom_range_and_empty_listing(seeded_client: TestClient) -> None:
    custom = seeded_client.get(
        "/api/v1/listings/NSE/RELIANCE/prices?start=2024-01-01&end=2025-12-31"
    )
    assert custom.status_code == 200
    custom_body = custom.json()
    assert custom_body["range"]["period"] == "custom"
    assert custom_body["range"]["truncated"] is True
    assert [b["date"] for b in custom_body["bars"]] == ["2024-11-29", "2025-12-17"]

    empty = seeded_client.get("/api/v1/listings/NSE/TCS/prices")
    assert empty.status_code == 200
    empty_body = empty.json()
    assert empty_body["coverage"]["bar_count"] == 0
    assert empty_body["range"]["truncated"] is False
    assert empty_body["bars"] == []


def test_get_prices_error_cases(seeded_client: TestClient) -> None:
    not_found = seeded_client.get("/api/v1/listings/NSE/INFY/prices")
    assert not_found.status_code == 404

    conflict = seeded_client.get("/api/v1/listings/NSE/RELIANCE/prices?period=1Y&start=2026-01-01")
    assert conflict.status_code == 422

    inverted = seeded_client.get(
        "/api/v1/listings/NSE/RELIANCE/prices?start=2026-12-01&end=2026-01-01"
    )
    assert inverted.status_code == 422

    bad_period = seeded_client.get("/api/v1/listings/NSE/RELIANCE/prices?period=2Y")
    assert bad_period.status_code == 422

    bad_exchange = seeded_client.get("/api/v1/listings/NASDAQ/AAPL/prices")
    assert bad_exchange.status_code == 422


def test_search_listings_and_corporate_actions(seeded_client: TestClient) -> None:
    search = seeded_client.get("/api/v1/listings/search?q=reliance")
    assert search.status_code == 200
    items = search.json()["items"]
    assert [(i["exchange"], i["symbol"], i["sector"]) for i in items] == [
        ("BSE", "RELIANCE", "Energy"),
        ("NSE", "RELIANCE", "Energy"),
    ]

    actions = seeded_client.get("/api/v1/listings/NSE/RELIANCE/corporate-actions")
    assert actions.status_code == 200
    assert actions.json()["actions"] == [
        {"ex_date": "2024-10-28", "action_type": "split", "value": 2.0},
        {"ex_date": "2026-08-14", "action_type": "dividend", "value": 5.5},
    ]

    missing_actions = seeded_client.get("/api/v1/listings/NSE/UNKNOWN/corporate-actions")
    assert missing_actions.status_code == 404
