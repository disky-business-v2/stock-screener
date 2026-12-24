from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db import create_session_factory
from app.ingestion import bootstrap
from app.main import create_app
from app.models import Company, Exchange, Listing


def test_seed_if_empty_populates_empty_database(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_factory = create_session_factory(engine)
    csv_text = (
        "SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, "
        "MARKET LOT, ISIN NUMBER, FACE VALUE\n"
        "RELIANCE,Reliance Industries Limited, EQ, 29-NOV-1977, 10, 1, INE002A01018, 10\n"
    )
    monkeypatch.setattr(bootstrap, "fetch_nse_equity_csv", lambda: csv_text)

    captured_symbols: list[str] = []

    def fake_ingest_snapshots(
        _sf: sessionmaker, symbols: list[str], **_kwargs: object
    ) -> SimpleNamespace:
        captured_symbols.extend(symbols)
        return SimpleNamespace(succeeded=1, total=len(symbols), failed=0)

    monkeypatch.setattr(bootstrap, "ingest_snapshots", fake_ingest_snapshots)

    assert bootstrap.seed_if_empty(session_factory) is True
    assert captured_symbols == list(bootstrap.TOP_NSE_SYMBOLS)

    with session_factory() as session:
        listing = session.scalar(select(Listing))
        assert listing is not None
        assert listing.symbol == "RELIANCE"
        assert listing.exchange == Exchange.NSE


def test_seed_if_empty_skips_when_listings_exist(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        company = Company(name="Existing Co")
        session.add(company)
        session.flush()
        session.add(Listing(company_id=company.id, exchange=Exchange.NSE, symbol="EXIST"))
        session.commit()

    def fail_if_called() -> str:
        raise AssertionError("fetch_nse_equity_csv should not run when DB already has listings")

    monkeypatch.setattr(bootstrap, "fetch_nse_equity_csv", fail_if_called)

    assert bootstrap.seed_if_empty(session_factory) is False


def test_create_app_starts_background_seed_only_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[str] = []

    def fake_start(_sf: sessionmaker) -> None:
        started.append("called")

    monkeypatch.setattr("app.main.start_background_seed", fake_start)

    with TestClient(
        create_app(
            Settings(_env_file=None, app_env="development", database_url="sqlite:///:memory:")
        )
    ):
        pass
    assert started == []

    with TestClient(
        create_app(
            Settings(_env_file=None, app_env="production", database_url="sqlite:///:memory:")
        )
    ):
        pass
    assert started == ["called"]
