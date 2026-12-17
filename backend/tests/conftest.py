from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db import Base, create_db_engine
from app.main import create_app
from app.models import Company, Exchange, Listing
from app.repositories import CompanyRepository, ListingRepository


@pytest.fixture
def settings() -> Settings:
    # _env_file=None keeps a developer's local .env from leaking into tests.
    return Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def engine() -> Iterator[Engine]:
    """A fresh in-memory database with every table, for repository tests."""
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


@pytest.fixture
def company(session: Session) -> Company:
    return CompanyRepository(session).add("Reliance Industries Ltd", isin="INE002A01018")


@pytest.fixture
def listing(session: Session, company: Company) -> Listing:
    return ListingRepository(session).add(company, Exchange.NSE, "RELIANCE")
