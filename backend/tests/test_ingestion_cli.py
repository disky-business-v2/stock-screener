import io
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from app.core.config import Settings
from app.db import Base
from app.domain.market_data import CompanyProfile, ListingRef
from app.ingestion.cli import main
from app.ingestion.listings import read_listing_file
from app.models import Exchange
from app.providers import FixtureListing, FixtureProvider

FIXTURES = Path(__file__).parent / "fixtures" / "market_data"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    url = f"sqlite:///{(tmp_path / 'cli.db').as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return Settings(_env_file=None, database_url=url, ingest_request_delay_seconds=0)


@pytest.fixture
def provider() -> FixtureProvider:
    return FixtureProvider.from_directory(FIXTURES)


def run(settings: Settings, provider: FixtureProvider, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(argv), settings=settings, provider=provider, out=out)
    return code, out.getvalue()


def test_add_prices_and_status(settings: Settings, provider: FixtureProvider) -> None:
    code, out = run(settings, provider, "status")
    assert (code, "No listings yet" in out) == (0, True)

    code, out = run(settings, provider, "add", "NSE:DEMO")
    assert code == 0
    assert "NSE:DEMO" in out and "added" in out and "Demo Industries" in out

    code, out = run(settings, provider, "add", "demo")  # bare symbol defaults to NSE
    assert code == 0 and "already present" in out

    code, out = run(settings, provider, "prices")
    assert code == 0
    assert "backfill" in out and "4 bars" in out and "succeeded, 0 failed" in out

    code, out = run(settings, provider, "prices", "NSE:DEMO")
    assert code == 0 and "update" in out

    code, out = run(settings, provider, "status")
    assert code == 0
    assert "NSE:DEMO" in out and "2025-01-01" in out and "2025-01-06" in out
    assert "Recent runs" in out and "succeeded" in out


def test_add_reports_unknown_listings(settings: Settings, provider: FixtureProvider) -> None:
    code, out = run(settings, provider, "add", "NSE:DEMO", "NSE:NOPE")
    assert code == 1
    assert "1 added, 0 already present, 1 failed" in out


def test_add_from_file(settings: Settings, provider: FixtureProvider, tmp_path: Path) -> None:
    listing_file = tmp_path / "watch.txt"
    listing_file.write_text("# my stocks\nNSE:DEMO  # demo\n\n", encoding="utf-8")

    code, out = run(settings, provider, "add", "--file", str(listing_file))
    assert code == 0 and "1 added" in out


def test_input_errors_exit_with_code_2(settings: Settings, provider: FixtureProvider) -> None:
    assert run(settings, provider, "add")[0] == 2
    code, out = run(settings, provider, "add", "NYSE:IBM")
    assert code == 2 and "Unknown exchange" in out
    code, out = run(settings, provider, "prices", "NSE:DEMO")
    assert code == 2 and "add it first" in out


def test_failed_prices_run_exits_non_zero(settings: Settings) -> None:
    ref = ListingRef(Exchange.NSE, "EMPTY")
    provider = FixtureProvider({ref: FixtureListing(CompanyProfile("Empty Ltd"))})
    run(settings, provider, "add", "NSE:EMPTY")

    code, out = run(settings, provider, "prices")
    assert code == 1
    assert "FAILED" in out and "failed" in out


def test_read_listing_file_reports_bad_lines() -> None:
    assert read_listing_file(["RELIANCE", " BSE:RELIANCE # on BSE", "", "# only a comment"]) == [
        ListingRef(Exchange.NSE, "RELIANCE"),
        ListingRef(Exchange.BSE, "RELIANCE"),
    ]
    with pytest.raises(ValueError, match="line 2"):
        read_listing_file(["TCS", "LSE:VOD"])
