import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.db import Base
from app.db.base import utcnow
from app.domain.market_data import DailyBar
from app.models import Exchange
from app.repositories import CompanyRepository, ListingRepository, PriceRepository


@pytest.fixture
def seeded_technical_client(client: TestClient) -> TestClient:
    engine = client.app.state.engine  # type: ignore[attr-defined]
    Base.metadata.create_all(engine)
    session_factory = client.app.state.session_factory  # type: ignore[attr-defined]
    fetched = utcnow()

    with session_factory() as session:
        companies = CompanyRepository(session)
        listings = ListingRepository(session)
        prices = PriceRepository(session)

        infy = companies.add("Infosys Ltd", isin="INE009A01021", sector="Technology")
        nse_infy = listings.add(infy, Exchange.NSE, "INFY")

        tcs = companies.add("Tata Consultancy Services Ltd", isin="INE467B01029")
        listings.add(tcs, Exchange.NSE, "TCS")  # no bars

        bars: list[DailyBar] = []
        day = dt.date(2025, 1, 1)
        price = 1000.0
        while len(bars) < 300:
            if day.weekday() < 5:
                price += 2.0
                bars.append(
                    DailyBar(
                        date=day,
                        open=price - 1.0,
                        high=price + 3.0,
                        low=price - 3.0,
                        close=price,
                        adj_close=price,
                        volume=50_000,
                    )
                )
            day += dt.timedelta(days=1)

        prices.upsert_daily_bars(nse_infy.id, bars, provider="fixture", fetched_at=fetched)
        prices.refresh_coverage(nse_infy.id, fetched_at=fetched)
        session.commit()

    return client


def test_get_technicals_daily_uses_warmup_history(seeded_technical_client: TestClient) -> None:
    response = seeded_technical_client.get("/api/v1/listings/nse/infy/technicals?period=3M")

    assert response.status_code == 200
    body = response.json()
    assert body["listing"]["symbol"] == "INFY"
    assert body["price_basis"] == "adj_close"
    assert body["range"]["period"] == "3M"
    assert body["range"]["interval"] == "daily"

    assert len(body["bars"]) > 50
    first_bar = body["bars"][0]
    # Warm-up prior to 3M window ensures 200-DMA is already populated on bar 0
    assert first_bar["sma_200"] is not None
    assert first_bar["rsi_14"] is not None

    summary = body["summary"]
    assert summary["trend_regime"] == "bullish"
    assert summary["golden_cross"] is True
    assert summary["weekly_rsi_14"] is not None
    assert summary["high_52w"] is not None
    assert summary["return_1y"] is not None
    assert len(summary["moving_averages"]) == 7


def test_get_technicals_weekly_raw_close_and_empty_listing(
    seeded_technical_client: TestClient,
) -> None:
    weekly = seeded_technical_client.get(
        "/api/v1/listings/NSE/INFY/technicals?period=MAX&interval=weekly&price_basis=close"
    )
    assert weekly.status_code == 200
    w_body = weekly.json()
    assert w_body["range"]["interval"] == "weekly"
    assert w_body["price_basis"] == "close"

    empty = seeded_technical_client.get("/api/v1/listings/NSE/TCS/technicals")
    assert empty.status_code == 200
    e_body = empty.json()
    assert e_body["bars"] == []
    assert e_body["summary"]["trend_regime"] == "insufficient_data"


def test_get_technicals_errors(seeded_technical_client: TestClient) -> None:
    assert seeded_technical_client.get("/api/v1/listings/NSE/UNKNOWN/technicals").status_code == 404
    assert (
        seeded_technical_client.get(
            "/api/v1/listings/NSE/INFY/technicals?price_basis=invalid"
        ).status_code
        == 422
    )
    assert (
        seeded_technical_client.get(
            "/api/v1/listings/NSE/INFY/technicals?period=1Y&start=2025-06-01"
        ).status_code
        == 422
    )
