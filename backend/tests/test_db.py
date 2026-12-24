from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.db import create_db_engine
from app.models import Company, Exchange, Listing


def test_sqlite_foreign_keys_are_enforced(session: Session) -> None:
    session.add(Listing(company_id=999, exchange=Exchange.NSE, symbol="GHOST"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_file_database_directory_is_created(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "dir" / "screener.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    engine.dispose()
    assert db_file.parent.is_dir()


def test_timestamps_round_trip_as_aware_utc(session: Session) -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    company = Company(name="Infosys Ltd", created_at=datetime(2025, 4, 1, 9, 15, tzinfo=ist))
    session.add(company)
    session.commit()
    session.expire_all()

    loaded = session.scalars(select(Company)).one()
    assert loaded.created_at == datetime(2025, 4, 1, 3, 45, tzinfo=UTC)
    assert loaded.created_at.tzinfo is UTC


def test_naive_timestamps_are_rejected(session: Session) -> None:
    session.add(Company(name="Naive Ltd", created_at=datetime(2025, 4, 1, 9, 15)))
    with pytest.raises(StatementError, match="Naive datetime"):
        session.flush()


def test_enum_values_are_checked_by_the_database(engine: Engine, company: Company) -> None:
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.execute(
            text(
                "INSERT INTO listings (company_id, exchange, symbol, currency, is_active, "
                "created_at) VALUES (:cid, 'NYSE', 'X', 'INR', 1, '2025-01-01')"
            ),
            {"cid": company.id},
        )


@pytest.mark.parametrize(
    "raw_url",
    [
        "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require",
        "postgres://user:pass@ep-demo.neon.tech/neondb?sslmode=require",
        "postgresql+psycopg://user:pass@ep-demo.neon.tech/neondb?sslmode=require",
    ],
)
def test_postgres_urls_use_psycopg3_driver(raw_url: str) -> None:
    engine = create_db_engine(raw_url)
    try:
        assert engine.url.drivername == "postgresql+psycopg"
    finally:
        engine.dispose()
