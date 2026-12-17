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
def watchlist_client(client: TestClient) -> tuple[TestClient, dict[str, int]]:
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
        tcs = companies.add(
            "Tata Consultancy Services Ltd",
            isin="INE467B01029",
            sector="IT",
            industry="IT Services",
        )
        infy = companies.add("Infosys Ltd", isin="INE009A01021", sector="IT")

        rel_nse = listings.add(rel, Exchange.NSE, "RELIANCE")
        tcs_nse = listings.add(tcs, Exchange.NSE, "TCS")
        infy_nse = listings.add(infy, Exchange.NSE, "INFY")

        # 2 bars for RELIANCE so change & change_pct are computed
        prices.upsert_daily_bars(
            rel_nse.id,
            [
                DailyBar(dt.date(2026, 3, 30), 1390.0, 1410.0, 1380.0, 1400.0, 1400.0, 9000),
                DailyBar(dt.date(2026, 3, 31), 1405.0, 1480.0, 1400.0, 1470.0, 1470.0, 12000),
            ],
            provider="fixture",
            fetched_at=fetched,
        )
        prices.refresh_coverage(rel_nse.id, fetched_at=fetched)

        # 1 bar for TCS -> latest_close present, change/change_pct None
        prices.upsert_daily_bars(
            tcs_nse.id,
            [DailyBar(dt.date(2026, 3, 31), 3500.0, 3550.0, 3490.0, 3520.0, 3520.0, 5000)],
            provider="fixture",
            fetched_at=fetched,
        )
        prices.refresh_coverage(tcs_nse.id, fetched_at=fetched)

        # Fundamentals for RELIANCE only (INFY has neither prices nor fundamentals)
        items: list[LineItem] = []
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

        ids = {"RELIANCE": rel_nse.id, "TCS": tcs_nse.id, "INFY": infy_nse.id}

    return client, ids


def test_watchlist_crud_and_validation(watchlist_client: tuple[TestClient, dict[str, int]]) -> None:
    client, _ = watchlist_client

    assert client.get("/api/v1/watchlists").json() == {"items": []}

    created = client.post("/api/v1/watchlists", json={"name": "  Core Picks  "})
    assert created.status_code == 201
    core = created.json()
    assert core["name"] == "Core Picks"
    assert core["item_count"] == 0
    assert core["listing_ids"] == []

    second = client.post("/api/v1/watchlists", json={"name": "Alpha"})
    assert second.status_code == 201
    alpha = second.json()

    # Duplicate name -> 409; blank or too long -> 422
    assert client.post("/api/v1/watchlists", json={"name": "Core Picks"}).status_code == 409
    assert client.post("/api/v1/watchlists", json={"name": "   "}).status_code == 422
    assert client.post("/api/v1/watchlists", json={"name": "x" * 101}).status_code == 422

    listed = client.get("/api/v1/watchlists")
    assert listed.status_code == 200
    assert [w["name"] for w in listed.json()["items"]] == ["Alpha", "Core Picks"]

    # Rename to same name is allowed; rename to another watchlist's name is 409
    same = client.patch(f"/api/v1/watchlists/{core['id']}", json={"name": " Core Picks "})
    assert same.status_code == 200
    assert same.json()["name"] == "Core Picks"

    conflict = client.patch(f"/api/v1/watchlists/{core['id']}", json={"name": "Alpha"})
    assert conflict.status_code == 409

    renamed = client.patch(f"/api/v1/watchlists/{core['id']}", json={"name": "Long Term"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Long Term"

    assert client.patch("/api/v1/watchlists/99999", json={"name": "Missing"}).status_code == 404
    assert client.patch(f"/api/v1/watchlists/{core['id']}", json={"name": ""}).status_code == 422

    # Delete watchlist and verify 404 afterwards
    assert client.delete(f"/api/v1/watchlists/{alpha['id']}").status_code == 204
    assert client.get(f"/api/v1/watchlists/{alpha['id']}").status_code == 404
    assert client.delete(f"/api/v1/watchlists/{alpha['id']}").status_code == 404


def test_watchlist_items_add_enrich_and_remove(
    watchlist_client: tuple[TestClient, dict[str, int]],
) -> None:
    client, ids = watchlist_client
    wl_id = client.post("/api/v1/watchlists", json={"name": "Research"}).json()["id"]

    # Add by listing_id (201), then idempotent repeat (200)
    add_rel = client.post(f"/api/v1/watchlists/{wl_id}/items", json={"listing_id": ids["RELIANCE"]})
    assert add_rel.status_code == 201
    rel_item = add_rel.json()
    assert rel_item["symbol"] == "RELIANCE"
    assert rel_item["latest_close"] == 1470.0
    assert rel_item["previous_close"] == 1400.0
    assert rel_item["change"] == pytest.approx(70.0)
    assert rel_item["change_pct"] == pytest.approx(0.05)
    assert rel_item["metrics"]["market_cap"]["value"] == pytest.approx(147000.0)
    assert rel_item["metrics"]["pe_ratio"]["value"] == pytest.approx(147.0)
    assert rel_item["metrics"]["revenue_growth_yoy"]["value"] is None
    assert rel_item["metrics"]["revenue_growth_yoy"]["missing_reason"] == "not_computed"

    repeat = client.post(f"/api/v1/watchlists/{wl_id}/items", json={"listing_id": ids["RELIANCE"]})
    assert repeat.status_code == 200
    assert repeat.json()["listing_id"] == ids["RELIANCE"]

    # Add by exchange + symbol (case-insensitive)
    add_tcs = client.post(
        f"/api/v1/watchlists/{wl_id}/items",
        json={"exchange": "nse", "symbol": " tcs "},
    )
    assert add_tcs.status_code == 201
    tcs_item = add_tcs.json()
    assert tcs_item["latest_close"] == 3520.0
    assert tcs_item["previous_close"] is None
    assert tcs_item["change"] is None
    assert tcs_item["change_pct"] is None

    # Add INFY (no prices, no fundamentals -> explicit None / not_computed)
    add_infy = client.post(f"/api/v1/watchlists/{wl_id}/items", json={"listing_id": ids["INFY"]})
    assert add_infy.status_code == 201
    infy_item = add_infy.json()
    assert infy_item["latest_close"] is None
    assert infy_item["latest_price_date"] is None
    assert infy_item["metrics"]["pe_ratio"]["value"] is None
    assert infy_item["metrics"]["pe_ratio"]["missing_reason"] == "not_computed"

    # List summary reflects count and listing_ids
    listed = client.get("/api/v1/watchlists").json()["items"]
    assert len(listed) == 1
    assert listed[0]["item_count"] == 3
    assert set(listed[0]["listing_ids"]) == {ids["RELIANCE"], ids["TCS"], ids["INFY"]}

    # Detail preserves added order
    detail = client.get(f"/api/v1/watchlists/{wl_id}")
    assert detail.status_code == 200
    assert [i["symbol"] for i in detail.json()["items"]] == ["RELIANCE", "TCS", "INFY"]

    # Remove item, verify 404 when already removed
    assert client.delete(f"/api/v1/watchlists/{wl_id}/items/{ids['TCS']}").status_code == 204
    assert client.delete(f"/api/v1/watchlists/{wl_id}/items/{ids['TCS']}").status_code == 404
    detail_after = client.get(f"/api/v1/watchlists/{wl_id}").json()
    assert [i["symbol"] for i in detail_after["items"]] == ["RELIANCE", "INFY"]

    # Deleting the watchlist preserves underlying listings
    assert client.delete(f"/api/v1/watchlists/{wl_id}").status_code == 204
    search = client.get("/api/v1/listings/search?q=REL")
    assert search.status_code == 200
    assert search.json()["items"][0]["symbol"] == "RELIANCE"


def test_watchlist_item_error_cases(watchlist_client: tuple[TestClient, dict[str, int]]) -> None:
    client, ids = watchlist_client
    wl_id = client.post("/api/v1/watchlists", json={"name": "Errors"}).json()["id"]

    # 422 payload validation
    assert client.post(f"/api/v1/watchlists/{wl_id}/items", json={}).status_code == 422
    assert (
        client.post(
            f"/api/v1/watchlists/{wl_id}/items",
            json={"listing_id": ids["RELIANCE"], "exchange": "NSE", "symbol": "RELIANCE"},
        ).status_code
        == 422
    )
    assert (
        client.post(f"/api/v1/watchlists/{wl_id}/items", json={"exchange": "NSE"}).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/watchlists/{wl_id}/items", json={"exchange": "NSE", "symbol": "   "}
        ).status_code
        == 422
    )
    assert (
        client.post(f"/api/v1/watchlists/{wl_id}/items", json={"symbol": "RELIANCE"}).status_code
        == 422
    )

    # 404 missing watchlist or missing listing
    assert (
        client.post(
            "/api/v1/watchlists/99999/items", json={"listing_id": ids["RELIANCE"]}
        ).status_code
        == 404
    )
    assert (
        client.post(f"/api/v1/watchlists/{wl_id}/items", json={"listing_id": 99999}).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/watchlists/{wl_id}/items",
            json={"exchange": "NSE", "symbol": "DOESNOTEXIST"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/watchlists/99999/items/{ids['RELIANCE']}").status_code == 404
