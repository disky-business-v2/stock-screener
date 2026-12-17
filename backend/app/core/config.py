"""Application configuration, read from environment variables (or backend/.env).

Nothing secret is hardcoded here; every value has a safe local-development default
and can be overridden with an environment variable of the same name (upper case).
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Indian Stock Screener"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # SQLite by default so no database server is needed; any SQLAlchemy URL works.
    database_url: str = "sqlite:///./data/screener.db"

    # Comma-separated list of origins allowed to call the API (the Vite dev server by default).
    cors_origins: str = Field(default="http://localhost:5173")

    # Where market data comes from: "yfinance" (Yahoo Finance) or "fixture" (JSON files in
    # FIXTURE_DATA_DIR, for offline development).
    market_data_provider: Literal["yfinance", "fixture"] = "yfinance"
    fixture_data_dir: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
