import datetime as dt

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import create_session_factory
from app.domain.market_data import CompanyProfile, CorporateActionIn, DailyBar, ListingRef
from app.ingestion.prices import ListingOutcome, PriceIngestionConfig, PriceIngestor, RunSummary
from app.models import CorporateActionType, Exchange, IngestionRun, PriceCoverage, RunStatus
from app.providers import (
    FixtureListing,
    FixtureProvider,
    ProviderError,
    ProviderUnavailableError,
    SymbolNotFoundError,
)
from app.repositories import CompanyRepository, ListingRepository, PriceRepository

AAA = ListingRef(Exchange.NSE, "AAA")
BBB = ListingRef(Exchange.NSE, "BBB")
FRI_MAR_7, FRI_MAR_14 = dt.date(2025, 3, 7), dt.date(2025, 3, 14)


def weekday_bars(start: dt.date, end: dt.date, base: float = 100.0) -> list[DailyBar]:
    bars, day, price = [], start, base
    while day <= end:
        if day.weekday() < 5:
            bars.append(DailyBar(day, price, price + 1, price - 1, price, price * 0.99, 1000))
            price += 1
        day += dt.timedelta(days=1)
    return bars


class ScriptedProvider(FixtureProvider):
    """A FixtureProvider that records bar requests and can fail them on purpose."""

    def __init__(self, listings: dict[ListingRef, FixtureListing]) -> None:
        super().__init__(listings)
        self.bar_requests: list[tuple[ListingRef, dt.date | None]] = []
        self.transient_failures: dict[ListingRef, int] = {}
        self.bar_errors: dict[ListingRef, ProviderError] = {}

    def get_daily_bars(
        self, ref: ListingRef, *, start: dt.date | None = None, end: dt.date | None = None
    ) -> list[DailyBar]:
        self.bar_requests.append((ref, start))
        if self.transient_failures.get(ref, 0) > 0:
            self.transient_failures[ref] -= 1
            raise ProviderUnavailableError(f"{ref}: timeout")
        if ref in self.bar_errors:
            raise self.bar_errors[ref]
        return super().get_daily_bars(ref, start=start, end=end)


class Clock:
    def __init__(self, today: dt.date) -> None:
        self.today = today

    def __call__(self) -> dt.date:
        return self.today


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    factory = create_session_factory(engine)
    with factory() as session:
        companies, listings = CompanyRepository(session), ListingRepository(session)
        for ref in (AAA, BBB):
            listings.add(companies.add(f"{ref.symbol} Ltd"), ref.exchange, ref.symbol)
        session.commit()
    return factory


@pytest.fixture
def provider() -> ScriptedProvider:
    return ScriptedProvider(
        {
            ref: FixtureListing(
                CompanyProfile(f"{ref.symbol} Ltd"),
                bars=weekday_bars(dt.date(2025, 1, 1), FRI_MAR_7),
            )
            for ref in (AAA, BBB)
        }
    )


@pytest.fixture
def clock() -> Clock:
    return Clock(FRI_MAR_7)


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def ingestor(
    session_factory: sessionmaker[Session],
    provider: ScriptedProvider,
    clock: Clock,
    sleeps: list[float],
) -> PriceIngestor:
    config = PriceIngestionConfig(
        request_delay_seconds=0.5, max_attempts=3, retry_backoff_seconds=2.0, overlap_days=7
    )
    return PriceIngestor(session_factory, provider, config, today=clock, sleep=sleeps.append)


def listing_id(factory: sessionmaker[Session], ref: ListingRef) -> int:
    with factory() as session:
        listing = ListingRepository(session).get_by_symbol(ref.exchange, ref.symbol)
        assert listing is not None
        return listing.id


def stored_closes(factory: sessionmaker[Session], ref: ListingRef) -> dict[dt.date, float | None]:
    with factory() as session:
        bars = PriceRepository(session).get_daily_bars(listing_id(factory, ref))
        return {bar.date: bar.close for bar in bars}


def coverage(factory: sessionmaker[Session], ref: ListingRef) -> PriceCoverage:
    with factory() as session:
        result = PriceRepository(session).get_coverage(listing_id(factory, ref))
        assert result is not None
        return result


def outcome_for(summary: RunSummary, ref: ListingRef) -> ListingOutcome:
    return next(o for o in summary.outcomes if o.ref == ref)


# First run and incremental updates ------------------------------------------------------------


def test_first_run_backfills_every_listing_and_records_the_run(
    ingestor: PriceIngestor, session_factory: sessionmaker[Session], sleeps: list[float]
) -> None:
    summary = ingestor.run()

    assert summary.status == RunStatus.SUCCEEDED
    assert [(o.ref, o.mode, o.reason) for o in summary.outcomes] == [
        (AAA, "backfill", "no stored history"),
        (BBB, "backfill", "no stored history"),
    ]
    cov = coverage(session_factory, AAA)
    assert (cov.first_date, cov.last_date, cov.bar_count) == (dt.date(2025, 1, 1), FRI_MAR_7, 48)
    assert sleeps == [0.5]  # polite pause between the two listings

    with session_factory() as session:
        run = session.get_one(IngestionRun, summary.run_id)
        assert (run.job, run.status, run.total, run.succeeded, run.failed) == (
            "prices",
            RunStatus.SUCCEEDED,
            2,
            2,
            0,
        )
        assert run.finished_at is not None and run.errors is None


def test_next_run_updates_from_the_overlap(
    ingestor: PriceIngestor,
    provider: ScriptedProvider,
    session_factory: sessionmaker[Session],
    clock: Clock,
) -> None:
    ingestor.run()
    provider.listings[AAA].bars = weekday_bars(dt.date(2025, 1, 1), FRI_MAR_14)
    clock.today = FRI_MAR_14
    provider.bar_requests.clear()

    summary = ingestor.run([listing_id(session_factory, AAA)])

    outcome = outcome_for(summary, AAA)
    assert (outcome.mode, outcome.reason) == ("update", None)
    assert provider.bar_requests == [(AAA, dt.date(2025, 2, 28))]  # last bar minus 7 days
    assert outcome.bars_written == 11  # 28 Feb .. 14 Mar
    assert coverage(session_factory, AAA).last_date == FRI_MAR_14
    assert coverage(session_factory, AAA).bar_count == 53


def test_rows_without_any_price_are_skipped(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    holiday = DailyBar(dt.date(2025, 3, 8), None, None, None, None, None, None)
    provider.listings[AAA].bars.append(holiday)

    ingestor.run()

    assert dt.date(2025, 3, 8) not in stored_closes(session_factory, AAA)


# When the stored history must be re-downloaded ------------------------------------------------


def test_new_split_triggers_a_full_backfill_once(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    ingestor.run()
    split = CorporateActionIn(dt.date(2025, 3, 3), CorporateActionType.SPLIT, 2.0)
    provider.listings[AAA].corporate_actions = [split]
    provider.listings[AAA].bars = weekday_bars(dt.date(2025, 1, 1), FRI_MAR_7, base=50.0)

    summary = ingestor.run()

    outcome = outcome_for(summary, AAA)
    assert (outcome.mode, outcome.reason) == ("backfill", "split on 2025-03-03")
    assert stored_closes(session_factory, AAA)[dt.date(2025, 1, 1)] == 50.0
    assert coverage(session_factory, AAA).adjusted_through == dt.date(2025, 3, 3)
    assert outcome_for(summary, BBB).mode == "update"

    assert outcome_for(ingestor.run(), AAA).mode == "update"


def test_future_dividend_triggers_backfill_only_after_its_ex_date(
    ingestor: PriceIngestor,
    provider: ScriptedProvider,
    session_factory: sessionmaker[Session],
    clock: Clock,
) -> None:
    dividend = CorporateActionIn(dt.date(2025, 3, 12), CorporateActionType.DIVIDEND, 5.0)
    provider.listings[AAA].corporate_actions = [dividend]
    ingestor.run()
    assert coverage(session_factory, AAA).adjusted_through is None

    assert outcome_for(ingestor.run(), AAA).mode == "update"  # still in the future

    clock.today = FRI_MAR_14
    outcome = outcome_for(ingestor.run(), AAA)
    assert (outcome.mode, outcome.reason) == ("backfill", "dividend on 2025-03-12")
    assert coverage(session_factory, AAA).adjusted_through == dt.date(2025, 3, 12)

    assert outcome_for(ingestor.run(), AAA).mode == "update"


def test_old_action_seen_for_the_first_time_triggers_backfill(
    ingestor: PriceIngestor, provider: ScriptedProvider
) -> None:
    provider.listings[AAA].corporate_actions = [
        CorporateActionIn(dt.date(2025, 2, 20), CorporateActionType.DIVIDEND, 4.0)
    ]
    ingestor.run()
    provider.listings[AAA].corporate_actions.append(
        CorporateActionIn(dt.date(2025, 1, 15), CorporateActionType.DIVIDEND, 3.0)
    )

    outcome = outcome_for(ingestor.run(), AAA)
    assert (outcome.mode, outcome.reason) == ("backfill", "dividend on 2025-01-15")


def test_changed_overlap_bars_trigger_backfill(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    ingestor.run()
    bars = provider.listings[AAA].bars
    index = next(i for i, b in enumerate(bars) if b.date == dt.date(2025, 3, 5))
    old = bars[index]
    bars[index] = DailyBar(
        old.date, old.open, old.high, old.low, old.close, old.adj_close * 0.95, 1
    )

    outcome = outcome_for(ingestor.run(), AAA)

    assert (outcome.mode, outcome.reason) == (
        "backfill",
        "stored prices differ from the provider's",
    )


def test_change_to_the_newest_stored_bar_is_a_normal_update(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    ingestor.run()
    last = provider.listings[AAA].bars[-1]  # may have been fetched mid-session
    provider.listings[AAA].bars[-1] = DailyBar(
        last.date, last.open, last.high, last.low, 999.0, 999.0, last.volume
    )

    outcome = outcome_for(ingestor.run(), AAA)

    assert outcome.mode == "update"
    assert stored_closes(session_factory, AAA)[FRI_MAR_7] == 999.0


def test_full_flag_and_needs_backfill_force_a_backfill(
    ingestor: PriceIngestor, session_factory: sessionmaker[Session]
) -> None:
    ingestor.run()
    assert outcome_for(ingestor.run(full=True), AAA).reason == "full refresh requested"

    with session_factory() as session:
        PriceRepository(session).set_needs_backfill(listing_id(session_factory, BBB))
        session.commit()
    outcome = outcome_for(ingestor.run(), BBB)
    assert (outcome.mode, outcome.reason) == ("backfill", "marked for backfill")
    assert coverage(session_factory, BBB).needs_backfill is False


# Failures ----------------------------------------------------------------------------------


def test_transient_errors_are_retried_with_backoff(
    ingestor: PriceIngestor, provider: ScriptedProvider, sleeps: list[float]
) -> None:
    provider.transient_failures[AAA] = 2

    summary = ingestor.run()

    assert summary.status == RunStatus.SUCCEEDED
    assert outcome_for(summary, AAA).mode == "backfill"
    assert sleeps == [2.0, 4.0, 0.5]  # two retries, then the pause before BBB


def test_persistent_transient_errors_fail_after_max_attempts(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    provider.transient_failures[AAA] = 3

    summary = ingestor.run()

    assert summary.status == RunStatus.PARTIAL
    assert outcome_for(summary, AAA).error == "NSE:AAA: timeout (after 3 attempts)"
    assert outcome_for(summary, BBB).ok
    with session_factory() as session:
        run = session.get_one(IngestionRun, summary.run_id)
        assert (run.succeeded, run.failed) == (1, 1)
        assert run.errors == [
            {"listing": "NSE:AAA", "error": "NSE:AAA: timeout (after 3 attempts)"}
        ]


def test_unknown_symbol_is_not_retried(
    ingestor: PriceIngestor, provider: ScriptedProvider, sleeps: list[float]
) -> None:
    provider.errors[AAA] = SymbolNotFoundError("NSE:AAA: unknown listing")
    provider.errors[BBB] = SymbolNotFoundError("NSE:BBB: unknown listing")

    summary = ingestor.run()

    assert summary.status == RunStatus.FAILED
    assert [o.error for o in summary.outcomes] == [
        "NSE:AAA: unknown listing",
        "NSE:BBB: unknown listing",
    ]
    assert sleeps == [0.5]  # only the pause between listings, no retry waits


def test_a_failure_leaves_stored_data_untouched(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    ingestor.run()
    before = stored_closes(session_factory, AAA)
    provider.listings[AAA].corporate_actions = [
        CorporateActionIn(dt.date(2025, 3, 3), CorporateActionType.SPLIT, 2.0)
    ]
    provider.bar_errors[AAA] = ProviderError("NSE:AAA: malformed response")

    outcome = outcome_for(ingestor.run(), AAA)

    assert outcome.error == "NSE:AAA: malformed response"
    assert stored_closes(session_factory, AAA) == before
    with session_factory() as session:  # the split was rolled back, so it is retried next run
        assert (
            PriceRepository(session).list_corporate_actions(listing_id(session_factory, AAA)) == []
        )


def test_only_active_listings_by_default(
    ingestor: PriceIngestor, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        listing = ListingRepository(session).get_by_symbol(Exchange.NSE, "BBB")
        assert listing is not None
        listing.is_active = False
        session.commit()

    assert [o.ref for o in ingestor.run().outcomes] == [AAA]
    assert [o.ref for o in ingestor.run([listing_id(session_factory, BBB)]).outcomes] == [BBB]


def test_run_with_no_listings_succeeds(ingestor: PriceIngestor) -> None:
    summary = ingestor.run([])
    assert (summary.status, summary.outcomes) == (RunStatus.SUCCEEDED, [])


def test_interrupted_run_stays_marked_running(
    ingestor: PriceIngestor, provider: ScriptedProvider, session_factory: sessionmaker[Session]
) -> None:
    provider.bar_errors[AAA] = KeyboardInterrupt()  # type: ignore[assignment]

    with pytest.raises(KeyboardInterrupt):
        ingestor.run()

    with session_factory() as session:
        run = session.scalars(select(IngestionRun)).one()
        assert (run.status, run.finished_at) == (RunStatus.RUNNING, None)
