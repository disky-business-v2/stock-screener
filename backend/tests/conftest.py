import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    # _env_file=None keeps a developer's local .env from leaking into tests.
    return Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
