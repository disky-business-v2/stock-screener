import datetime as dt
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db import Base, create_db_engine
from app.domain.market_data import CorporateActionIn, DailyBar, ListingRef
from app.ingestion.clock import IST
from app.models import Exchange
from app.providers.base import ProviderUnavailableError
from app.repositories import CompanyRepository, ListingRepository, PriceRepository
from app.services.prices import PriceService, is_price_coverage_fresh


class CountingFakeProvider:
    name = "fake"

    def __init__(self, bars: list[DailyBar], *, fail: bool = False) -> None:
        self._bars = bars
        self._fail = fail
        self.calls: list[tuple[str, dt.date | None]] = []

    def get_daily_bars(
        self, ref: ListingRef, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> list[DailyBar]:
        self.calls.append((ref.symbol, start))
        if self._fail:
            raise ProviderUnavailableError("Yahoo rate limited")
        return [
            b
            for b in self._bars
            if (start is None or b.date >= start) and (end is None or b.date <= end)
        ]

    def get_corporate_actions(self, _ref: ListingRef) -> list[CorporateActionIn]:
        return []

    def get_profile(self, _ref: ListingRef):  # pragma: no cover
        raise NotImplementedError

    def get_statements(self, _ref: ListingRef):  # pragma: no cover
        raise NotImplementedError


def _setup_file_db(tmp_path: Path):
    # Use a file-backed SQLite DB because PriceIngestor opens its own connection.
    db_path = tmp_path / "price_cache.db"
    engine = create_db_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    return engine, Settings(
        _env_file=None, app_env="development", database_url=f"sqlite:///{db_path}"
    )


def test_read_through_backfills_once_then_serves_from_cache(tmp_path, monkeypatch):
    today = dt.date(2026, 12, 24)
    monkeypatch.setattr("app.services.prices.latest_trading_day", lambda: today)

    engine, settings = _setup_file_db(tmp_path)
    try:
        with Session(engine) as session:
            comp = CompanyRepository(session).add("Infosys Ltd")
            listing = ListingRepository(session).add(comp, Exchange.NSE, "INFY")
            # Simulate an existing close-only snapshot row without PriceCoverage.
            PriceRepository(session).upsert_daily_bars(
                listing.id,
                [DailyBar(today, None, None, None, 1900.0, None, None)],
                provider="yfinance_snapshot",
                fetched_at=dt.datetime(2026, 12, 24, 6, 0, tzinfo=dt.UTC),
            )
            session.commit()

        bars = [
            DailyBar(dt.date(2026, 12, 22), 1850.0, 1870.0, 1840.0, 1860.0, 1860.0, 1000),
            DailyBar(dt.date(2026, 12, 23), 1860.0, 1890.0, 1855.0, 1885.0, 1885.0, 1100),
            DailyBar(today, 1888.0, 1910.0, 1880.0, 1905.0, 1905.0, 1200),
        ]
        provider = CountingFakeProvider(bars)

        # First chart load -> full backfill (start=None), replaces snapshot bar with full OHLCV.
        with Session(engine) as session:
            resp1 = PriceService(session, provider=provider, settings=settings).get_prices(
                Exchange.NSE, "INFY", auto_sync=True
            )
        assert provider.calls == [("INFY", None)]
        assert resp1.coverage.bar_count == 3
        assert resp1.bars[-1].open == 1888.0
        assert resp1.bars[-1].close == 1905.0

        # Second chart load on same trading day -> served straight from SQLite, 0 provider calls.
        with Session(engine) as session:
            resp2 = PriceService(session, provider=provider, settings=settings).get_prices(
                Exchange.NSE, "INFY", auto_sync=True
            )
        assert len(provider.calls) == 1
        assert resp2.coverage.bar_count == 3
    finally:
        engine.dispose()


def test_read_through_incremental_update_when_stale_and_holiday_guard(tmp_path, monkeypatch):
    day1 = dt.date(2026, 12, 23)
    day2 = dt.date(2026, 12, 24)

    engine, settings = _setup_file_db(tmp_path)
    try:
        with Session(engine) as session:
            comp = CompanyRepository(session).add("HDFC Bank Ltd")
            listing = ListingRepository(session).add(comp, Exchange.NSE, "HDFCBANK")
            listing_id = listing.id
            prices = PriceRepository(session)
            prices.upsert_daily_bars(
                listing.id,
                [DailyBar(day1, 1700.0, 1720.0, 1690.0, 1710.0, 1710.0, 2000)],
                provider="yfinance",
                fetched_at=dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.UTC),
            )
            # Simulate a stale non-trading-day snapshot placeholder with adj_close=None.
            prices.upsert_daily_bars(
                listing.id,
                [DailyBar(dt.date(2026, 12, 20), None, None, None, 1700.0, None, None)],
                provider="yfinance_snapshot",
                fetched_at=dt.datetime(2026, 12, 20, 10, 0, tzinfo=dt.UTC),
            )
            prices.refresh_coverage(
                listing.id, fetched_at=dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.UTC)
            )
            session.commit()

        # On day2, coverage.last_date is day1 -> incremental update with 7-day overlap.
        monkeypatch.setattr("app.services.prices.latest_trading_day", lambda: day2)
        provider = CountingFakeProvider(
            [
                DailyBar(day1, 1700.0, 1720.0, 1690.0, 1710.0, 1710.0, 2000),
                DailyBar(day2, 1712.0, 1735.0, 1705.0, 1730.0, 1730.0, 2500),
            ]
        )
        with Session(engine) as session:
            resp = PriceService(session, provider=provider, settings=settings).get_prices(
                Exchange.NSE, "HDFCBANK", auto_sync=True
            )
        assert provider.calls == [("HDFCBANK", day1 - dt.timedelta(days=7))]
        assert resp.coverage.last_date == day2
        assert resp.coverage.bar_count == 2
        assert all(b.adj_close is not None for b in resp.bars)

        # On day3 (market holiday: provider has no new bar), first check updates last_fetched_at,
        # second check on day3 does NOT re-call provider.
        day3 = dt.date(2026, 12, 25)
        monkeypatch.setattr("app.services.prices.latest_trading_day", lambda: day3)
        monkeypatch.setattr(
            "app.ingestion.prices.utcnow",
            lambda: dt.datetime(2026, 12, 25, 6, 0, tzinfo=dt.UTC),
        )
        with Session(engine) as session:
            PriceService(session, provider=provider, settings=settings).get_prices(
                Exchange.NSE, "HDFCBANK", auto_sync=True
            )
            PriceService(session, provider=provider, settings=settings).get_prices(
                Exchange.NSE, "HDFCBANK", auto_sync=True
            )
        assert len(provider.calls) == 2

        # last_fetched_at in IST matching day3 counts as fresh even when last_date < day3.
        with Session(engine) as session:
            cov = PriceRepository(session).get_coverage(listing_id)
            assert cov is not None
            cov.last_fetched_at = dt.datetime(2026, 12, 25, 11, 0, tzinfo=IST).astimezone(dt.UTC)
            assert is_price_coverage_fresh(cov, as_of=day3) is True
    finally:
        engine.dispose()


def test_read_through_returns_cached_bars_when_provider_fails(tmp_path, monkeypatch):
    day1 = dt.date(2026, 12, 23)
    day2 = dt.date(2026, 12, 24)
    monkeypatch.setattr("app.services.prices.latest_trading_day", lambda: day2)

    engine, settings = _setup_file_db(tmp_path)
    try:
        with Session(engine) as session:
            comp = CompanyRepository(session).add("Wipro Ltd")
            listing = ListingRepository(session).add(comp, Exchange.NSE, "WIPRO")
            prices = PriceRepository(session)
            prices.upsert_daily_bars(
                listing.id,
                [DailyBar(day1, 300.0, 305.0, 298.0, 302.0, 302.0, 500)],
                provider="yfinance",
                fetched_at=dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.UTC),
            )
            prices.refresh_coverage(
                listing.id, fetched_at=dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.UTC)
            )
            session.commit()

        failing_provider = CountingFakeProvider([], fail=True)
        with Session(engine) as session:
            resp = PriceService(session, provider=failing_provider, settings=settings).get_prices(
                Exchange.NSE, "WIPRO", auto_sync=True
            )
        assert len(failing_provider.calls) >= 1
        assert [b.date for b in resp.bars] == [day1]
    finally:
        engine.dispose()
