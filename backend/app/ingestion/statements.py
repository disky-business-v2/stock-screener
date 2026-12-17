"""Statement ingestion and derived-metric computation per company.

Fundamentals belong to companies rather than exchange listings, so listings sharing a company
(e.g. NSE:RELIANCE and BSE:RELIANCE) are ingested once per company, preferring an active NSE
listing when querying the provider and selecting the latest price for valuation multiples.
"""

import datetime as dt
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import case, select
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.fundamentals import (
    build_ttm_snapshots,
    compute_all_fundamental_metrics,
    compute_valuation_metrics,
)
from app.analytics.statements import extract_period_snapshots
from app.db.base import utcnow
from app.domain.market_data import ListingRef
from app.models import (
    Company,
    DailyPriceBar,
    Exchange,
    IngestionRun,
    Listing,
    PeriodType,
    RunStatus,
)
from app.providers import MarketDataProvider, ProviderError, ProviderUnavailableError
from app.repositories import FinancialsRepository, MetricValue

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class StatementIngestionConfig:
    request_delay_seconds: float = 0.5
    max_attempts: int = 3
    retry_backoff_seconds: float = 2.0


@dataclass(frozen=True, slots=True)
class CompanyOutcome:
    company_id: int
    company_name: str
    ref: ListingRef
    items_written: int = 0
    metrics_written: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True, slots=True)
class StatementRunSummary:
    run_id: int
    status: RunStatus
    outcomes: list[CompanyOutcome]

    @property
    def failed(self) -> list[CompanyOutcome]:
        return [o for o in self.outcomes if not o.ok]


def _pick_preferred_listing(session: Session, company_id: int) -> Listing | None:
    stmt = (
        select(Listing)
        .where(Listing.company_id == company_id)
        .order_by(
            Listing.is_active.desc(),
            case((Listing.exchange == Exchange.NSE, 0), else_=1),
            Listing.id,
        )
    )
    return session.scalars(stmt).first()


def _latest_close_for_company(session: Session, company_id: int) -> float | None:
    listings = session.scalars(
        select(Listing)
        .where(Listing.company_id == company_id)
        .order_by(
            Listing.is_active.desc(),
            case((Listing.exchange == Exchange.NSE, 0), else_=1),
            Listing.id,
        )
    ).all()
    for listing in listings:
        close = session.scalar(
            select(DailyPriceBar.close)
            .where(DailyPriceBar.listing_id == listing.id, DailyPriceBar.close.is_not(None))
            .order_by(DailyPriceBar.date.desc())
            .limit(1)
        )
        if close is not None:
            return float(close)
    return None


def recompute_company_metrics(
    session: Session, company_id: int, *, computed_at: dt.datetime | None = None
) -> int:
    """Recompute annual, quarterly, TTM and valuation metrics for one company."""
    timestamp = computed_at or utcnow()
    financials = FinancialsRepository(session)
    line_items = financials.get_line_items(company_id)
    metrics: list[MetricValue] = compute_all_fundamental_metrics(line_items)

    latest_close = _latest_close_for_company(session, company_id)
    quarterly = extract_period_snapshots(line_items, PeriodType.QUARTERLY)
    valid_ttm = [snap for snap in build_ttm_snapshots(quarterly) if snap.facts is not None]
    if valid_ttm:
        latest_ttm = valid_ttm[-1].facts
        assert latest_ttm is not None
        metrics.extend(
            compute_valuation_metrics(
                latest_close=latest_close,
                period_end=latest_ttm.period_end,
                period_type=PeriodType.TTM,
                shares_outstanding=latest_ttm.shares_outstanding,
                net_income=latest_ttm.net_income,
                ebitda=latest_ttm.ebitda,
                total_equity=latest_ttm.total_equity,
                total_debt=latest_ttm.total_debt,
                cash_and_equivalents=latest_ttm.cash_and_equivalents,
            )
        )

    annual = extract_period_snapshots(line_items, PeriodType.ANNUAL)
    if annual:
        latest_annual = annual[max(annual)]
        metrics.extend(
            compute_valuation_metrics(
                latest_close=latest_close,
                period_end=latest_annual.period_end,
                period_type=PeriodType.ANNUAL,
                shares_outstanding=latest_annual.shares_outstanding,
                net_income=latest_annual.net_income,
                ebitda=latest_annual.ebitda,
                total_equity=latest_annual.total_equity,
                total_debt=latest_annual.total_debt,
                cash_and_equivalents=latest_annual.cash_and_equivalents,
            )
        )

    financials.delete_metrics(company_id)
    if not metrics:
        return 0
    return financials.upsert_metrics(company_id, metrics, computed_at=timestamp)


class StatementIngestor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        provider: MarketDataProvider | None = None,
        config: StatementIngestionConfig | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.session_factory = session_factory
        self.provider = provider
        self.config = config or StatementIngestionConfig()
        self.sleep = sleep

    def run(self, company_ids: Sequence[int] | None = None) -> StatementRunSummary:
        """Fetch raw statements per company and recompute derived metrics."""
        if self.provider is None:
            raise ValueError("StatementIngestor.run requires a MarketDataProvider")
        return self._execute("statements", company_ids, fetch=True)

    def recompute(self, company_ids: Sequence[int] | None = None) -> StatementRunSummary:
        """Recompute derived metrics from already-stored line items and prices."""
        return self._execute("recompute", company_ids, fetch=False)

    def _execute(
        self, job: str, company_ids: Sequence[int] | None, *, fetch: bool
    ) -> StatementRunSummary:
        targets = self._resolve_targets(company_ids)
        with self.session_factory() as session:
            run = IngestionRun(job=job, status=RunStatus.RUNNING, total=len(targets))
            session.add(run)
            session.commit()
            run_id = run.id

        outcomes: list[CompanyOutcome] = []
        for index, (company_id, company_name, ref) in enumerate(targets):
            if fetch and index and self.config.request_delay_seconds:
                self.sleep(self.config.request_delay_seconds)
            if fetch:
                outcome = self._ingest_with_retries(company_id, company_name, ref)
            else:
                outcome = self._recompute_one(company_id, company_name, ref)
            if outcome.ok:
                logger.info(
                    "%s (%s): %d items, %d metrics",
                    company_name,
                    ref,
                    outcome.items_written,
                    outcome.metrics_written,
                )
            else:
                logger.warning("%s (%s): failed: %s", company_name, ref, outcome.error)
            outcomes.append(outcome)

        failed = [o for o in outcomes if not o.ok]
        if not failed:
            status = RunStatus.SUCCEEDED
        elif len(failed) == len(outcomes):
            status = RunStatus.FAILED
        else:
            status = RunStatus.PARTIAL

        with self.session_factory() as session:
            run = session.get_one(IngestionRun, run_id)
            run.status = status
            run.finished_at = utcnow()
            run.succeeded = len(outcomes) - len(failed)
            run.failed = len(failed)
            run.errors = [{"listing": str(o.ref), "error": o.error} for o in failed] or None
            session.commit()

        return StatementRunSummary(run_id, status, outcomes)

    def _resolve_targets(
        self, company_ids: Sequence[int] | None
    ) -> list[tuple[int, str, ListingRef]]:
        with self.session_factory() as session:
            if company_ids is None:
                ids = list(
                    session.scalars(
                        select(Company.id)
                        .join(Listing, Listing.company_id == Company.id)
                        .where(Listing.is_active.is_(True))
                        .distinct()
                        .order_by(Company.name, Company.id)
                    )
                )
            else:
                ids = list(dict.fromkeys(company_ids))

            targets: list[tuple[int, str, ListingRef]] = []
            for cid in ids:
                company = session.get(Company, cid)
                if company is None:
                    continue
                listing = _pick_preferred_listing(session, cid)
                if listing is None:
                    continue
                targets.append((cid, company.name, ListingRef(listing.exchange, listing.symbol)))
            return targets

    def _ingest_with_retries(
        self, company_id: int, company_name: str, ref: ListingRef
    ) -> CompanyOutcome:
        assert self.provider is not None
        for attempt in range(1, self.config.max_attempts + 1):
            try:
                return self._ingest_one(company_id, company_name, ref)
            except ProviderUnavailableError as exc:
                if attempt == self.config.max_attempts:
                    return CompanyOutcome(
                        company_id,
                        company_name,
                        ref,
                        error=f"{exc} (after {attempt} attempts)",
                    )
                wait = self.config.retry_backoff_seconds * 2 ** (attempt - 1)
                logger.info("%s: %s; retrying in %.1fs", ref, exc, wait)
                self.sleep(wait)
            except ProviderError as exc:
                return CompanyOutcome(company_id, company_name, ref, error=str(exc))
        raise AssertionError("unreachable")  # pragma: no cover

    def _ingest_one(self, company_id: int, company_name: str, ref: ListingRef) -> CompanyOutcome:
        assert self.provider is not None
        items = self.provider.get_statements(ref)
        fetched_at = utcnow()
        with self.session_factory() as session:
            financials = FinancialsRepository(session)
            items_written = financials.upsert_line_items(
                company_id, items, provider=self.provider.name, fetched_at=fetched_at
            )
            metrics_written = recompute_company_metrics(session, company_id, computed_at=fetched_at)
            session.commit()
        return CompanyOutcome(
            company_id=company_id,
            company_name=company_name,
            ref=ref,
            items_written=items_written,
            metrics_written=metrics_written,
        )

    def _recompute_one(self, company_id: int, company_name: str, ref: ListingRef) -> CompanyOutcome:
        with self.session_factory() as session:
            metrics_written = recompute_company_metrics(session, company_id, computed_at=utcnow())
            session.commit()
        return CompanyOutcome(
            company_id=company_id,
            company_name=company_name,
            ref=ref,
            items_written=0,
            metrics_written=metrics_written,
        )
