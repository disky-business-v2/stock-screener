import datetime as dt

import pandas as pd
from sqlalchemy.orm import sessionmaker

from app.db import Base, create_db_engine
from app.ingestion.clock import IST, latest_trading_day
from app.ingestion.snapshots import (
    SNAPSHOT_ANNUAL_METRICS,
    SNAPSHOT_TTM_METRICS,
    SnapshotData,
    get_fresh_company_ids,
    ingest_snapshots,
)
from app.models import Company, Exchange, Listing, Metric, PeriodType


def test_latest_trading_day_maps_weekends_and_premarket():
    # Thursday 12:30 IST -> same Thursday
    assert latest_trading_day(dt.datetime(2026, 12, 24, 12, 30, tzinfo=IST)) == dt.date(
        2026, 12, 24
    )
    # Thursday 08:45 IST (pre-open) -> Wednesday
    assert latest_trading_day(dt.datetime(2026, 12, 24, 8, 45, tzinfo=IST)) == dt.date(2026, 12, 23)
    # Monday 08:45 IST (pre-open) -> Friday
    assert latest_trading_day(dt.datetime(2026, 12, 21, 8, 45, tzinfo=IST)) == dt.date(2026, 12, 18)
    # Saturday & Sunday -> Friday
    assert latest_trading_day(dt.datetime(2026, 12, 26, 14, 0, tzinfo=IST)) == dt.date(2026, 12, 25)
    assert latest_trading_day(dt.datetime(2026, 12, 27, 14, 0, tzinfo=IST)) == dt.date(2026, 12, 25)


def test_freshness_checker_skips_fresh_and_refreshes_stale_or_incomplete(tmp_path, monkeypatch):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'snap.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    trading_day = dt.date(2026, 12, 24)
    prev_day = dt.date(2026, 12, 23)

    with session_factory() as session:
        c_fresh = Company(name="Fresh Co")
        c_stale = Company(name="Stale Co")
        c_partial = Company(name="Partial Co")
        session.add_all([c_fresh, c_stale, c_partial])
        session.flush()
        session.add_all(
            [
                Listing(company_id=c_fresh.id, exchange=Exchange.NSE, symbol="FRESH"),
                Listing(company_id=c_stale.id, exchange=Exchange.NSE, symbol="STALE"),
                Listing(company_id=c_partial.id, exchange=Exchange.NSE, symbol="PARTIAL"),
            ]
        )
        now = dt.datetime(2026, 12, 24, 6, 0, tzinfo=dt.UTC)
        # FRESH: all 20 TTM + 4 Annual metrics on trading_day
        for m in SNAPSHOT_TTM_METRICS:
            session.add(
                Metric(
                    company_id=c_fresh.id,
                    metric=m,
                    period_type=PeriodType.TTM,
                    period_end=trading_day,
                    fiscal_year=2027,
                    value=0.2,
                    computed_at=now,
                )
            )
        for m in SNAPSHOT_ANNUAL_METRICS:
            session.add(
                Metric(
                    company_id=c_fresh.id,
                    metric=m,
                    period_type=PeriodType.ANNUAL,
                    period_end=dt.date(2026, 3, 31),
                    fiscal_year=2026,
                    value=0.1,
                    computed_at=now,
                )
            )
        # STALE: all metrics, but period_end is previous trading day
        for m in SNAPSHOT_TTM_METRICS:
            session.add(
                Metric(
                    company_id=c_stale.id,
                    metric=m,
                    period_type=PeriodType.TTM,
                    period_end=prev_day,
                    fiscal_year=2027,
                    value=0.2,
                    computed_at=now,
                )
            )
        # PARTIAL: today's date, but only 1 metric (missing operating_margin etc.)
        session.add(
            Metric(
                company_id=c_partial.id,
                metric="market_cap",
                period_type=PeriodType.TTM,
                period_end=trading_day,
                fiscal_year=2027,
                value=1000.0,
                computed_at=now,
            )
        )
        session.commit()

        fresh_ids = get_fresh_company_ids(session, as_of=trading_day)
        assert fresh_ids == {c_fresh.id}

    fetched_symbols: list[str] = []

    def fake_fetch(symbol: str, *, today: dt.date | None = None) -> SnapshotData:
        fetched_symbols.append(symbol)
        day = today or trading_day
        return SnapshotData(
            symbol=symbol,
            price=125.0,
            price_date=day,
            annual_period_end=dt.date(2026, 3, 31),
            ttm_metrics={m: 0.15 for m in SNAPSHOT_TTM_METRICS},
            annual_metrics={m: 0.12 for m in SNAPSHOT_ANNUAL_METRICS},
            sector="Technology",
            industry="Software",
        )

    monkeypatch.setattr("app.ingestion.snapshots.fetch_yahoo_snapshot", fake_fetch)

    summary = ingest_snapshots(
        session_factory, ["FRESH", "STALE", "PARTIAL"], as_of=trading_day, only_stale=True
    )
    assert summary.skipped_fresh == 1
    assert summary.total == 2
    assert summary.succeeded == 2
    assert summary.failed == 0
    assert set(fetched_symbols) == {"STALE", "PARTIAL"}

    # Second run on same trading day skips all 3
    fetched_symbols.clear()
    second = ingest_snapshots(
        session_factory, ["FRESH", "STALE", "PARTIAL"], as_of=trading_day, only_stale=True
    )
    assert second.skipped_fresh == 3
    assert second.total == 0
    assert fetched_symbols == []

    # Next trading day refreshes all 3
    next_day = dt.date(2026, 12, 25)
    third = ingest_snapshots(
        session_factory, ["FRESH", "STALE", "PARTIAL"], as_of=next_day, only_stale=True
    )
    assert third.skipped_fresh == 0
    assert third.total == 3
    assert third.succeeded == 3

    engine.dispose()


def test_fetch_yahoo_snapshot_extracts_all_24_kpis(monkeypatch):
    import sys
    import types

    from app.ingestion.snapshots import fetch_yahoo_snapshot

    inc = pd.DataFrame(
        {
            pd.Timestamp("2026-03-31"): [1000.0, 200.0, 250.0, 20.0, 150.0],
            pd.Timestamp("2025-03-31"): [800.0, 160.0, 200.0, 20.0, 120.0],
            pd.Timestamp("2023-03-31"): [500.0, 100.0, 130.0, 10.0, 75.0],
        },
        index=["Total Revenue", "EBIT", "EBITDA", "Interest Expense", "Net Income"],
    )
    bs = pd.DataFrame(
        {
            pd.Timestamp("2026-03-31"): [2000.0, 600.0, 300.0, 1000.0, 400.0, 150.0],
        },
        index=[
            "Total Assets",
            "Current Assets",
            "Current Liabilities",
            "Stockholders Equity",
            "Total Debt",
            "Cash And Cash Equivalents",
        ],
    )

    class FakeTicker:
        def __init__(self, _sym: str) -> None:
            self.info = {
                "currentPrice": 100.0,
                "marketCap": 3000.0,
                "trailingPE": 20.0,
                "priceToBook": 3.0,
                "enterpriseToEbitda": 13.0,
                "returnOnEquity": 0.15,
                "returnOnAssets": 0.075,
                "operatingMargins": 0.20,
                "ebitdaMargins": 0.25,
                "profitMargins": 0.15,
                "debtToEquity": 40.0,  # Yahoo returns % -> 0.40 ratio
                "currentRatio": 2.0,
                "totalRevenue": 1000.0,
                "ebitda": 250.0,
                "netIncomeToCommon": 150.0,
                "freeCashflow": 120.0,
                "operatingCashflow": 180.0,
                "totalDebt": 400.0,
                "totalCash": 150.0,
                "sector": "Industrials",
                "industry": "Machinery",
            }
            self.income_stmt = inc
            self.balance_sheet = bs

    fake_yf = types.SimpleNamespace(Ticker=FakeTicker)
    monkeypatch.setitem(sys.modules, "yfinance", fake_yf)

    snap = fetch_yahoo_snapshot("TEST", today=dt.date(2026, 12, 24))
    assert snap.error is None
    assert set(snap.ttm_metrics) == set(SNAPSHOT_TTM_METRICS)
    assert set(snap.annual_metrics) == set(SNAPSHOT_ANNUAL_METRICS)
    assert snap.ttm_metrics["operating_margin"] == 0.20
    assert snap.ttm_metrics["debt_to_equity"] == 0.40
    assert snap.ttm_metrics["net_debt"] == 250.0
    assert snap.ttm_metrics["fcf_margin"] == 0.12
    assert snap.ttm_metrics["cfo_to_net_income"] == 1.2
    assert snap.ttm_metrics["interest_coverage"] == 10.0
    assert snap.ttm_metrics["roce"] == 200.0 / 1700.0
    assert abs(snap.annual_metrics["revenue_growth_yoy"] - 0.25) < 1e-9
    assert abs(snap.annual_metrics["net_income_growth_yoy"] - 0.25) < 1e-9
    assert abs(snap.annual_metrics["revenue_cagr_3y"] - ((1000.0 / 500.0) ** (1 / 3) - 1)) < 1e-9
    assert abs(snap.annual_metrics["net_income_cagr_3y"] - ((150.0 / 75.0) ** (1 / 3) - 1)) < 1e-9


def test_freshness_checker_requires_non_null_market_cap(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'null_mcap.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    trading_day = dt.date(2026, 12, 25)
    now = dt.datetime(2026, 12, 25, 6, 0, tzinfo=dt.UTC)

    with session_factory() as session:
        comp = Company(name="Poisoned Co")
        session.add(comp)
        session.flush()
        session.add(Listing(company_id=comp.id, exchange=Exchange.NSE, symbol="POISON"))
        for m in SNAPSHOT_TTM_METRICS:
            session.add(
                Metric(
                    company_id=comp.id,
                    metric=m,
                    period_type=PeriodType.TTM,
                    period_end=trading_day,
                    fiscal_year=2027,
                    value=None if m == "market_cap" else 0.1,
                    missing_reason="unavailable_from_provider" if m == "market_cap" else None,
                    computed_at=now,
                )
            )
        for m in SNAPSHOT_ANNUAL_METRICS:
            session.add(
                Metric(
                    company_id=comp.id,
                    metric=m,
                    period_type=PeriodType.ANNUAL,
                    period_end=dt.date(2026, 3, 31),
                    fiscal_year=2026,
                    value=0.1,
                    computed_at=now,
                )
            )
        session.commit()
        assert get_fresh_company_ids(session, as_of=trading_day) == set()

    engine.dispose()


def test_fetch_yahoo_snapshot_falls_back_to_history_and_errors_on_empty(monkeypatch):
    import sys
    import types

    from app.ingestion.snapshots import fetch_yahoo_snapshot

    class HistoryFallbackTicker:
        def __init__(self, _sym: str) -> None:
            self.info = {}
            self.income_stmt = pd.DataFrame()
            self.balance_sheet = pd.DataFrame()

        def history(self, **_kwargs):
            return pd.DataFrame(
                {"Close": [2474.9]},
                index=pd.DatetimeIndex([pd.Timestamp("2026-12-24")]),
            )

    monkeypatch.setitem(
        sys.modules, "yfinance", types.SimpleNamespace(Ticker=HistoryFallbackTicker)
    )
    snap = fetch_yahoo_snapshot("TCS", today=dt.date(2026, 12, 25))
    assert snap.error is None
    assert snap.price == 2474.9
    assert snap.price_date == dt.date(2026, 12, 24)

    class EmptyTicker:
        def __init__(self, _sym: str) -> None:
            self.info = {}
            self.income_stmt = pd.DataFrame()
            self.balance_sheet = pd.DataFrame()

        def history(self, **_kwargs):
            return pd.DataFrame()

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=EmptyTicker))
    empty_snap = fetch_yahoo_snapshot("EMPTY", today=dt.date(2026, 12, 25))
    assert empty_snap.error is not None
