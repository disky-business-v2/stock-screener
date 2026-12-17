from collections import defaultdict

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.analytics.fiscal_year import fiscal_period, fiscal_year, format_fq, format_fy
from app.models import Company, DailyPriceBar, Exchange, Listing, Metric, PeriodType, StatementType
from app.repositories import CompanyRepository, FinancialsRepository, PriceRepository
from app.schemas import (
    CompanyDetailResponse,
    CompanyListingItem,
    CompanyMetricsResponse,
    CompanyStatementsResponse,
    MetricPointResponse,
    StatementCellResponse,
    StatementPeriodResponse,
    StatementRowResponse,
    StatementTableResponse,
)
from app.services.prices import coverage_summary

_STATEMENT_ORDER = (
    StatementType.INCOME,
    StatementType.BALANCE_SHEET,
    StatementType.CASH_FLOW,
)
_STATEMENT_PERIOD_ORDER = (PeriodType.ANNUAL, PeriodType.QUARTERLY)


class CompanyNotFoundError(LookupError):
    """Raised when a company_id does not exist."""


def _period_label(period_type: PeriodType, fy: int, fq: int | None) -> str:
    if period_type == PeriodType.ANNUAL or fq is None:
        return format_fy(fy)
    return format_fq(fy, fq)


def _metric_to_response(metric: Metric) -> MetricPointResponse:
    return MetricPointResponse(
        metric=metric.metric,
        period_type=metric.period_type,
        period_end=metric.period_end,
        fiscal_year=metric.fiscal_year,
        fiscal_quarter=metric.fiscal_quarter,
        period_label=_period_label(metric.period_type, metric.fiscal_year, metric.fiscal_quarter),
        value=metric.value,
        missing_reason=metric.missing_reason,
    )


class CompanyService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.companies = CompanyRepository(session)
        self.prices = PriceRepository(session)
        self.financials = FinancialsRepository(session)

    def get_company(self, company_id: int) -> CompanyDetailResponse:
        company = self._require_company(company_id)
        listings = self.session.scalars(
            select(Listing)
            .where(Listing.company_id == company_id)
            .order_by(
                Listing.is_active.desc(),
                case((Listing.exchange == Exchange.NSE, 0), else_=1),
                Listing.id,
            )
        ).all()

        listing_items: list[CompanyListingItem] = []
        for listing in listings:
            coverage = self.prices.get_coverage(listing.id)
            latest_bar = self.session.execute(
                select(DailyPriceBar.date, DailyPriceBar.close)
                .where(DailyPriceBar.listing_id == listing.id, DailyPriceBar.close.is_not(None))
                .order_by(DailyPriceBar.date.desc())
                .limit(1)
            ).first()
            latest_date = latest_bar[0] if latest_bar is not None else None
            latest_close = float(latest_bar[1]) if latest_bar is not None else None
            listing_items.append(
                CompanyListingItem(
                    id=listing.id,
                    exchange=listing.exchange,
                    symbol=listing.symbol,
                    currency=listing.currency,
                    is_active=listing.is_active,
                    latest_close=latest_close,
                    latest_price_date=latest_date,
                    coverage=coverage_summary(coverage),
                )
            )

        all_metrics = self.financials.get_metrics(company_id)
        latest_metrics = _select_latest_metrics(all_metrics)

        return CompanyDetailResponse(
            id=company.id,
            name=company.name,
            isin=company.isin,
            sector=company.sector,
            industry=company.industry,
            listings=listing_items,
            latest_metrics=latest_metrics,
        )

    def get_statements(
        self,
        company_id: int,
        *,
        statement: StatementType | None = None,
        period_type: PeriodType | None = None,
    ) -> CompanyStatementsResponse:
        company = self._require_company(company_id)
        items = self.financials.get_line_items(
            company_id, statement=statement, period_type=period_type
        )

        grouped: dict[tuple[StatementType, PeriodType], list] = defaultdict(list)
        for item in items:
            grouped[(item.statement, item.period_type)].append(item)

        tables: list[StatementTableResponse] = []
        for st_type in _STATEMENT_ORDER:
            for p_type in _STATEMENT_PERIOD_ORDER:
                group = grouped.get((st_type, p_type))
                if not group:
                    continue
                currency = group[0].currency
                period_ends = sorted({row.period_end for row in group}, reverse=True)
                periods: list[StatementPeriodResponse] = []
                for p_end in period_ends:
                    if p_type == PeriodType.ANNUAL:
                        fy = fiscal_year(p_end)
                        fq = None
                        label = format_fy(fy)
                    else:
                        fp = fiscal_period(p_end)
                        fy, fq = fp.year, fp.quarter
                        label = fp.format_fq()
                    periods.append(
                        StatementPeriodResponse(
                            period_end=p_end,
                            fiscal_year=fy,
                            fiscal_quarter=fq,
                            period_label=label,
                        )
                    )

                by_line: dict[str, dict[str, StatementCellResponse]] = defaultdict(dict)
                for row in group:
                    key = row.period_end.isoformat()
                    existing = by_line[row.line_item].get(key)
                    if existing is None or (existing.value is None and row.value is not None):
                        by_line[row.line_item][key] = StatementCellResponse(
                            value=row.value,
                            missing_reason=row.missing_reason,
                            provider=row.provider,
                        )

                rows = [
                    StatementRowResponse(line_item=line_name, cells=by_line[line_name])
                    for line_name in sorted(by_line)
                ]
                tables.append(
                    StatementTableResponse(
                        statement=st_type,
                        period_type=p_type,
                        currency=currency,
                        periods=periods,
                        rows=rows,
                    )
                )

        return CompanyStatementsResponse(
            company_id=company.id,
            company_name=company.name,
            tables=tables,
        )

    def get_metrics(
        self, company_id: int, *, period_type: PeriodType | None = None
    ) -> CompanyMetricsResponse:
        company = self._require_company(company_id)
        rows = self.financials.get_metrics(company_id, period_type=period_type)
        ordered = sorted(rows, key=lambda m: (m.metric, m.period_type, -m.period_end.toordinal()))
        return CompanyMetricsResponse(
            company_id=company.id,
            company_name=company.name,
            metrics=[_metric_to_response(m) for m in ordered],
        )

    def _require_company(self, company_id: int) -> Company:
        company = self.companies.get(company_id)
        if company is None:
            raise CompanyNotFoundError(f"Company {company_id} not found")
        return company


def _select_latest_metrics(
    metrics: list[Metric] | tuple[Metric, ...] | object,
) -> dict[str, MetricPointResponse]:
    """Pick the most recent value per metric, preferring TTM > annual > quarterly."""
    priority = {PeriodType.TTM: 0, PeriodType.ANNUAL: 1, PeriodType.QUARTERLY: 2}
    chosen: dict[str, Metric] = {}
    for item in metrics:  # type: ignore[attr-defined]
        cur = chosen.get(item.metric)
        if cur is None:
            chosen[item.metric] = item
            continue
        cur_rank = (priority[cur.period_type], -cur.period_end.toordinal())
        new_rank = (priority[item.period_type], -item.period_end.toordinal())
        if new_rank < cur_rank:
            chosen[item.metric] = item
    return {name: _metric_to_response(m) for name, m in sorted(chosen.items())}
