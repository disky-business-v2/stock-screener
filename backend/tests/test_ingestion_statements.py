import datetime as dt
import io
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db import Base, create_db_engine, create_session_factory
from app.db.base import utcnow
from app.domain.market_data import CompanyProfile, DailyBar, LineItem, ListingRef
from app.ingestion.cli import main
from app.ingestion.statements import StatementIngestionConfig, StatementIngestor
from app.models import Exchange, IngestionRun, PeriodType, RunStatus, StatementType
from app.providers import FixtureListing, FixtureProvider, ProviderUnavailableError
from app.repositories import (
    CompanyRepository,
    FinancialsRepository,
    ListingRepository,
    PriceRepository,
)


def _sample_statements(
    *,
    rev_q: float = 100.0,
    ni_q: float = 12.0,
    ebitda_q: float = 25.0,
    equity: float = 200.0,
    shares: float = 10.0,
) -> list[LineItem]:
    quarters = [
        dt.date(2025, 6, 30),
        dt.date(2025, 9, 30),
        dt.date(2025, 12, 31),
        dt.date(2026, 3, 31),
    ]
    items: list[LineItem] = [
        LineItem(
            StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "TotalRevenue", 350.0
        ),
        LineItem(StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "NetIncome", 40.0),
        LineItem(StatementType.INCOME, PeriodType.ANNUAL, dt.date(2025, 3, 31), "EBITDA", 85.0),
        LineItem(
            StatementType.BALANCE_SHEET,
            PeriodType.ANNUAL,
            dt.date(2025, 3, 31),
            "StockholdersEquity",
            180.0,
        ),
        LineItem(
            StatementType.BALANCE_SHEET, PeriodType.ANNUAL, dt.date(2025, 3, 31), "TotalDebt", 50.0
        ),
        LineItem(
            StatementType.BALANCE_SHEET,
            PeriodType.ANNUAL,
            dt.date(2025, 3, 31),
            "CashAndCashEquivalents",
            20.0,
        ),
        LineItem(
            StatementType.BALANCE_SHEET,
            PeriodType.ANNUAL,
            dt.date(2025, 3, 31),
            "OrdinarySharesNumber",
            shares,
        ),
    ]
    for q in quarters:
        items.extend(
            [
                LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "TotalRevenue", rev_q),
                LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "NetIncome", ni_q),
                LineItem(StatementType.INCOME, PeriodType.QUARTERLY, q, "EBITDA", ebitda_q),
                LineItem(
                    StatementType.BALANCE_SHEET,
                    PeriodType.QUARTERLY,
                    q,
                    "StockholdersEquity",
                    equity,
                ),
                LineItem(StatementType.BALANCE_SHEET, PeriodType.QUARTERLY, q, "TotalDebt", 40.0),
                LineItem(
                    StatementType.BALANCE_SHEET,
                    PeriodType.QUARTERLY,
                    q,
                    "CashAndCashEquivalents",
                    15.0,
                ),
                LineItem(
                    StatementType.BALANCE_SHEET,
                    PeriodType.QUARTERLY,
                    q,
                    "OrdinarySharesNumber",
                    shares,
                ),
            ]
        )
    return items


@pytest.fixture
def file_session_factory(tmp_path: Path) -> sessionmaker[Session]:
    url = f"sqlite:///{(tmp_path / 'statements.db').as_posix()}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    yield create_session_factory(engine)  # type: ignore[misc]
    engine.dispose()


def test_statement_ingestor_deduplicates_company_and_computes_valuation(
    file_session_factory: sessionmaker[Session],
) -> None:
    nse_ref = ListingRef(Exchange.NSE, "RELIANCE")
    bse_ref = ListingRef(Exchange.BSE, "RELIANCE")

    with file_session_factory() as session:
        c = CompanyRepository(session).add("Reliance Industries Ltd", isin="INE002A01018")
        nse = ListingRepository(session).add(c, Exchange.NSE, "RELIANCE")
        ListingRepository(session).add(c, Exchange.BSE, "RELIANCE")
        PriceRepository(session).upsert_daily_bars(
            nse.id,
            [DailyBar(dt.date(2026, 3, 31), 140.0, 145.0, 138.0, 144.0, 144.0, 1000)],
            provider="fixture",
            fetched_at=utcnow(),
        )
        session.commit()
        company_id = c.id

    calls: list[ListingRef] = []

    class RecordingFixtureProvider(FixtureProvider):
        def get_statements(self, ref: ListingRef) -> list[LineItem]:
            calls.append(ref)
            return super().get_statements(ref)

    provider = RecordingFixtureProvider(
        {
            nse_ref: FixtureListing(
                profile=CompanyProfile("Reliance Industries Ltd"),
                statements=_sample_statements(),
            ),
            bse_ref: FixtureListing(
                profile=CompanyProfile("Reliance Industries Ltd"),
                statements=_sample_statements(rev_q=999.0),
            ),
        }
    )

    ingestor = StatementIngestor(
        file_session_factory,
        provider,
        StatementIngestionConfig(request_delay_seconds=0),
    )
    summary = ingestor.run()

    assert summary.status == RunStatus.SUCCEEDED
    assert len(summary.outcomes) == 1
    assert calls == [nse_ref]  # deduplicated to NSE once per company

    with file_session_factory() as session:
        repo = FinancialsRepository(session)
        ttm = {m.metric: m for m in repo.get_metrics(company_id, period_type=PeriodType.TTM)}
        assert ttm["revenue"].value == pytest.approx(400.0)
        assert ttm["market_cap"].value == pytest.approx(1440.0)
        assert ttm["pe_ratio"].value == pytest.approx(1440.0 / 48.0)

        run = session.scalars(select(IngestionRun)).one()
        assert (run.job, run.status, run.succeeded, run.failed) == (
            "statements",
            RunStatus.SUCCEEDED,
            1,
            0,
        )


def test_statement_ingestor_retries_and_records_partial_failures(
    file_session_factory: sessionmaker[Session],
) -> None:
    ok_ref = ListingRef(Exchange.NSE, "GOOD")
    bad_ref = ListingRef(Exchange.NSE, "BAD")

    with file_session_factory() as session:
        companies, listings = CompanyRepository(session), ListingRepository(session)
        listings.add(companies.add("Bad Co"), Exchange.NSE, "BAD")
        listings.add(companies.add("Good Co"), Exchange.NSE, "GOOD")
        session.commit()

    attempts = 0

    class FlakyProvider(FixtureProvider):
        def get_statements(self, ref: ListingRef) -> list[LineItem]:
            nonlocal attempts
            if ref == bad_ref:
                attempts += 1
                raise ProviderUnavailableError("rate limited")
            return super().get_statements(ref)

    provider = FlakyProvider(
        {
            ok_ref: FixtureListing(
                profile=CompanyProfile("Good Co"),
                statements=_sample_statements(),
            ),
            bad_ref: FixtureListing(profile=CompanyProfile("Bad Co")),
        }
    )

    sleeps: list[float] = []
    ingestor = StatementIngestor(
        file_session_factory,
        provider,
        StatementIngestionConfig(
            request_delay_seconds=0, max_attempts=2, retry_backoff_seconds=1.5
        ),
        sleep=sleeps.append,
    )
    summary = ingestor.run()

    assert summary.status == RunStatus.PARTIAL
    assert attempts == 2
    assert sleeps == [1.5]
    assert len(summary.failed) == 1


def test_cli_statements_and_recompute(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'cli_stmt.db').as_posix()}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    sf = create_session_factory(engine)
    with sf() as session:
        c = CompanyRepository(session).add("TCS Ltd")
        ListingRepository(session).add(c, Exchange.NSE, "TCS")
        session.commit()
        tcs_id = c.id
    engine.dispose()

    settings = Settings(_env_file=None, database_url=url, ingest_request_delay_seconds=0)
    provider = FixtureProvider(
        {
            ListingRef(Exchange.NSE, "TCS"): FixtureListing(
                profile=CompanyProfile("TCS Ltd"),
                statements=_sample_statements(),
            )
        }
    )

    out1 = io.StringIO()
    code1 = main(["statements", "NSE:TCS"], settings=settings, provider=provider, out=out1)
    assert code1 == 0
    assert "NSE:TCS" in out1.getvalue() and "succeeded" in out1.getvalue()

    # Add a price bar and run offline recompute (no provider passed)
    engine2 = create_db_engine(url)
    with create_session_factory(engine2)() as session:
        tcs_listing = ListingRepository(session).get_by_symbol(Exchange.NSE, "TCS")
        assert tcs_listing is not None
        PriceRepository(session).upsert_daily_bars(
            tcs_listing.id,
            [DailyBar(dt.date(2026, 4, 1), 200.0, 205.0, 198.0, 200.0, 200.0, 500)],
            provider="fixture",
            fetched_at=utcnow(),
        )
        session.commit()
    engine2.dispose()

    out2 = io.StringIO()
    code2 = main(["recompute"], settings=settings, out=out2)
    assert code2 == 0
    assert "recompute" in out2.getvalue() or "NSE:TCS" in out2.getvalue()

    engine3 = create_db_engine(url)
    with create_session_factory(engine3)() as session:
        ttm = {
            m.metric: m
            for m in FinancialsRepository(session).get_metrics(tcs_id, period_type=PeriodType.TTM)
        }
        assert ttm["market_cap"].value == pytest.approx(2000.0)
    engine3.dispose()
