import datetime as dt
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.ingestion.clock import latest_trading_day
from app.models import Company, DailyPriceBar, Exchange, Listing, Metric, PeriodType
from app.repositories.companies import _like_escape
from app.schemas import (
    FilterOperator,
    MetricFormat,
    ScreenerCellValue,
    ScreenerFilter,
    ScreenerMetricCatalogItem,
    ScreenerMetricCatalogResponse,
    ScreenerQueryRequest,
    ScreenerQueryResponse,
    ScreenerRow,
)

DEFAULT_SCREENER_COLUMNS = (
    "market_cap",
    "pe_ratio",
    "pb_ratio",
    "roe",
    "roce",
    "revenue_growth_yoy",
    "debt_to_equity",
)

SCREENER_METRIC_CATALOG: tuple[ScreenerMetricCatalogItem, ...] = (
    ScreenerMetricCatalogItem(
        key="market_cap",
        label="Market Cap",
        category="Valuation",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Latest close price multiplied by shares outstanding.",
    ),
    ScreenerMetricCatalogItem(
        key="pe_ratio",
        label="P/E",
        category="Valuation",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Market capitalization divided by net income.",
    ),
    ScreenerMetricCatalogItem(
        key="pb_ratio",
        label="P/B",
        category="Valuation",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Market capitalization divided by stockholders' equity.",
    ),
    ScreenerMetricCatalogItem(
        key="ev_to_ebitda",
        label="EV / EBITDA",
        category="Valuation",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Enterprise value divided by EBITDA.",
    ),
    ScreenerMetricCatalogItem(
        key="roe",
        label="ROE",
        category="Returns",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Net income divided by stockholders' equity.",
    ),
    ScreenerMetricCatalogItem(
        key="roce",
        label="ROCE",
        category="Returns",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="EBIT divided by capital employed.",
    ),
    ScreenerMetricCatalogItem(
        key="roa",
        label="ROA",
        category="Returns",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Net income divided by total assets.",
    ),
    ScreenerMetricCatalogItem(
        key="operating_margin",
        label="Operating Margin",
        category="Profitability",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="EBIT divided by total revenue.",
    ),
    ScreenerMetricCatalogItem(
        key="ebitda_margin",
        label="EBITDA Margin",
        category="Profitability",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="EBITDA divided by total revenue.",
    ),
    ScreenerMetricCatalogItem(
        key="net_profit_margin",
        label="Net Profit Margin",
        category="Profitability",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Net income divided by total revenue.",
    ),
    ScreenerMetricCatalogItem(
        key="fcf_margin",
        label="FCF Margin",
        category="Cash Flow",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Free cash flow divided by total revenue.",
    ),
    ScreenerMetricCatalogItem(
        key="cfo_to_net_income",
        label="CFO / Net Income",
        category="Cash Flow",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Operating cash flow divided by net income.",
    ),
    ScreenerMetricCatalogItem(
        key="debt_to_equity",
        label="Debt / Equity",
        category="Leverage",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Total debt divided by stockholders' equity.",
    ),
    ScreenerMetricCatalogItem(
        key="net_debt",
        label="Net Debt",
        category="Leverage",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Total debt minus cash and cash equivalents.",
    ),
    ScreenerMetricCatalogItem(
        key="current_ratio",
        label="Current Ratio",
        category="Leverage",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL],
        description="Current assets divided by current liabilities.",
    ),
    ScreenerMetricCatalogItem(
        key="interest_coverage",
        label="Interest Coverage",
        category="Leverage",
        format=MetricFormat.RATIO,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="EBIT divided by absolute interest expense.",
    ),
    ScreenerMetricCatalogItem(
        key="revenue_growth_yoy",
        label="Revenue Growth (YoY)",
        category="Growth",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.ANNUAL],
        description="Year-over-year annual revenue growth.",
    ),
    ScreenerMetricCatalogItem(
        key="net_income_growth_yoy",
        label="Net Income Growth (YoY)",
        category="Growth",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.ANNUAL],
        description="Year-over-year annual net income growth.",
    ),
    ScreenerMetricCatalogItem(
        key="revenue_cagr_3y",
        label="Revenue 3Y CAGR",
        category="Growth",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.ANNUAL],
        description="3-year compound annual revenue growth.",
    ),
    ScreenerMetricCatalogItem(
        key="net_income_cagr_3y",
        label="Net Income 3Y CAGR",
        category="Growth",
        format=MetricFormat.PERCENT,
        period_types=[PeriodType.ANNUAL],
        description="3-year compound annual net income growth.",
    ),
    ScreenerMetricCatalogItem(
        key="revenue",
        label="Revenue",
        category="Scale",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Total revenue.",
    ),
    ScreenerMetricCatalogItem(
        key="ebitda",
        label="EBITDA",
        category="Scale",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Earnings before interest, taxes, depreciation and amortization.",
    ),
    ScreenerMetricCatalogItem(
        key="net_income",
        label="Net Income",
        category="Scale",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Net profit attributable to shareholders.",
    ),
    ScreenerMetricCatalogItem(
        key="free_cash_flow",
        label="Free Cash Flow",
        category="Cash Flow",
        format=MetricFormat.CURRENCY_INR,
        period_types=[PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY],
        description="Operating cash flow minus capital expenditure.",
    ),
)

_PRIORITY_ORDER = (PeriodType.TTM, PeriodType.ANNUAL, PeriodType.QUARTERLY)

_SECTOR_ALIASES: dict[str, tuple[str, ...]] = {
    "it": ("technology", "information technology", "software"),
    "tech": ("technology", "software"),
    "bank": ("bank", "financial services"),
    "banks": ("bank", "financial services"),
    "banking": ("bank", "financial services"),
    "finance": ("financial services", "financial"),
    "pharma": ("drug", "pharma", "healthcare"),
    "auto": ("auto", "vehicle", "consumer cyclical"),
    "fmcg": ("consumer defensive", "packaged foods", "household"),
    "oil": ("energy", "oil", "gas"),
    "power": ("utilities", "power"),
    "telecom": ("communication services", "telecom"),
    "realty": ("real estate",),
    "metal": ("basic materials", "steel", "metal", "mining"),
    "metals": ("basic materials", "steel", "metal", "mining"),
}


def _latest_metric_subquery(metric_name: str, period_type: PeriodType):
    return (
        select(Metric.company_id, func.max(Metric.period_end).label("period_end"))
        .where(
            Metric.metric == metric_name,
            Metric.period_type == period_type,
            Metric.value.is_not(None),
        )
        .group_by(Metric.company_id)
        .subquery()
    )


def _filter_condition(column, flt: ScreenerFilter):
    if flt.op == FilterOperator.GT:
        return column > flt.value
    if flt.op == FilterOperator.GTE:
        return column >= flt.value
    if flt.op == FilterOperator.LT:
        return column < flt.value
    if flt.op == FilterOperator.LTE:
        return column <= flt.value
    if flt.op == FilterOperator.EQ:
        return column == flt.value
    assert flt.value_to is not None
    return and_(column >= flt.value, column <= flt.value_to)


class ScreenerService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_metrics(self) -> ScreenerMetricCatalogResponse:
        return ScreenerMetricCatalogResponse(items=list(SCREENER_METRIC_CATALOG))

    def list_sectors(self) -> list[str]:
        stmt = (
            select(Company.sector)
            .where(Company.sector.is_not(None), Company.sector != "")
            .distinct()
            .order_by(Company.sector.asc())
        )
        return [s for s in self.session.scalars(stmt) if s]

    def query(self, request: ScreenerQueryRequest) -> ScreenerQueryResponse:
        columns = list(dict.fromkeys(request.columns or DEFAULT_SCREENER_COLUMNS))

        base = select(Company.id).distinct()
        listing_join = Listing
        listing_conditions = [
            listing_join.company_id == Company.id,
            listing_join.is_active.is_(True),
        ]
        if request.exchange is not None:
            listing_conditions.append(listing_join.exchange == request.exchange)
        base = base.join(listing_join, and_(*listing_conditions))

        if request.sector is not None and request.sector.strip():
            term = request.sector.strip().lower()
            patterns = [term, *_SECTOR_ALIASES.get(term, ())]
            sector_clauses = []
            for pat in dict.fromkeys(patterns):
                escaped_pat = _like_escape(pat)
                sector_clauses.append(Company.sector.ilike(f"%{escaped_pat}%", escape="\\"))
                sector_clauses.append(Company.industry.ilike(f"%{escaped_pat}%", escape="\\"))
            base = base.where(or_(*sector_clauses))

        if request.query is not None and request.query.strip():
            escaped = _like_escape(request.query.strip())
            base = base.where(
                or_(
                    Company.name.ilike(f"%{escaped}%", escape="\\"),
                    listing_join.symbol.ilike(f"{escaped}%", escape="\\"),
                )
            )

        for flt in request.filters:
            latest = _latest_metric_subquery(flt.metric, flt.period_type)
            m_alias = aliased(Metric)
            base = base.join(latest, latest.c.company_id == Company.id).join(
                m_alias,
                and_(
                    m_alias.company_id == Company.id,
                    m_alias.metric == flt.metric,
                    m_alias.period_type == flt.period_type,
                    m_alias.period_end == latest.c.period_end,
                    _filter_condition(m_alias.value, flt),
                ),
            )

        matched_ids_subq = base.subquery()
        total = self.session.scalar(select(func.count()).select_from(matched_ids_subq)) or 0

        if total == 0:
            return ScreenerQueryResponse(
                total=0,
                limit=request.limit,
                offset=request.offset,
                columns=columns,
                rows=[],
                latest_trading_day=latest_trading_day(),
            )

        page_stmt = select(Company).join(matched_ids_subq, matched_ids_subq.c.id == Company.id)

        if request.sort_by == "name":
            order_expr = Company.name.asc() if request.sort_dir == "asc" else Company.name.desc()
            page_stmt = page_stmt.order_by(order_expr, Company.id.asc())
        else:
            sort_latest = _latest_metric_subquery(request.sort_by, request.sort_period_type)
            sort_alias = aliased(Metric)
            page_stmt = page_stmt.outerjoin(
                sort_latest, sort_latest.c.company_id == Company.id
            ).outerjoin(
                sort_alias,
                and_(
                    sort_alias.company_id == Company.id,
                    sort_alias.metric == request.sort_by,
                    sort_alias.period_type == request.sort_period_type,
                    sort_alias.period_end == sort_latest.c.period_end,
                ),
            )
            null_last = case((sort_alias.value.is_(None), 1), else_=0)
            val_order = (
                sort_alias.value.asc() if request.sort_dir == "asc" else sort_alias.value.desc()
            )
            page_stmt = page_stmt.order_by(null_last.asc(), val_order, Company.name.asc())

        companies = self.session.scalars(
            page_stmt.limit(request.limit).offset(request.offset)
        ).all()
        company_ids = [c.id for c in companies]

        primary_listings = self._primary_listings(company_ids, exchange=request.exchange)
        latest_prices = self._latest_prices([item.id for item in primary_listings.values()])
        metric_cells = select_latest_metric_cells(
            self.session, company_ids, columns, preferred_period=request.sort_period_type
        )

        rows: list[ScreenerRow] = []
        for company in companies:
            listing = primary_listings.get(company.id)
            price_date, close = (
                latest_prices.get(listing.id, (None, None)) if listing else (None, None)
            )
            cells = metric_cells.get(company.id, {})
            row_metrics = {
                col: cells.get(col, ScreenerCellValue(value=None, missing_reason="not_computed"))
                for col in columns
            }
            rows.append(
                ScreenerRow(
                    company_id=company.id,
                    name=company.name,
                    sector=company.sector,
                    industry=company.industry,
                    exchange=listing.exchange if listing else None,
                    symbol=listing.symbol if listing else None,
                    latest_close=close,
                    latest_price_date=price_date,
                    metrics=row_metrics,
                )
            )

        return ScreenerQueryResponse(
            total=total,
            limit=request.limit,
            offset=request.offset,
            columns=columns,
            rows=rows,
            latest_trading_day=latest_trading_day(),
        )

    def _primary_listings(
        self, company_ids: list[int], *, exchange: Exchange | None
    ) -> dict[int, Listing]:
        if not company_ids:
            return {}
        stmt = (
            select(Listing)
            .where(Listing.company_id.in_(company_ids), Listing.is_active.is_(True))
            .order_by(
                Listing.company_id,
                case((Listing.exchange == Exchange.NSE, 0), else_=1),
                Listing.id,
            )
        )
        if exchange is not None:
            stmt = stmt.where(Listing.exchange == exchange)
        result: dict[int, Listing] = {}
        for listing in self.session.scalars(stmt):
            result.setdefault(listing.company_id, listing)
        return result

    def _latest_prices(
        self, listing_ids: list[int]
    ) -> dict[int, tuple[dt.date | None, float | None]]:
        if not listing_ids:
            return {}
        latest = (
            select(DailyPriceBar.listing_id, func.max(DailyPriceBar.date).label("date"))
            .where(DailyPriceBar.listing_id.in_(listing_ids), DailyPriceBar.close.is_not(None))
            .group_by(DailyPriceBar.listing_id)
            .subquery()
        )
        stmt = select(DailyPriceBar.listing_id, DailyPriceBar.date, DailyPriceBar.close).join(
            latest,
            and_(
                DailyPriceBar.listing_id == latest.c.listing_id,
                DailyPriceBar.date == latest.c.date,
            ),
        )
        return {row[0]: (row[1], float(row[2])) for row in self.session.execute(stmt)}


def select_latest_metric_cells(
    session: Session,
    company_ids: Sequence[int],
    columns: Sequence[str],
    *,
    preferred_period: PeriodType = PeriodType.TTM,
) -> dict[int, dict[str, ScreenerCellValue]]:
    """Pick the best available metric cell per company and metric column."""
    if not company_ids or not columns:
        return {}
    priority_list = [preferred_period, *[p for p in _PRIORITY_ORDER if p != preferred_period]]
    priority_map = {p: idx for idx, p in enumerate(priority_list)}

    stmt = select(Metric).where(Metric.company_id.in_(company_ids), Metric.metric.in_(columns))
    best: dict[int, dict[str, Metric]] = defaultdict(dict)
    for item in session.scalars(stmt):
        cur = best[item.company_id].get(item.metric)
        if cur is None:
            best[item.company_id][item.metric] = item
            continue
        cur_rank = (
            priority_map[cur.period_type],
            0 if cur.value is not None else 1,
            -cur.period_end.toordinal(),
        )
        new_rank = (
            priority_map[item.period_type],
            0 if item.value is not None else 1,
            -item.period_end.toordinal(),
        )
        if new_rank < cur_rank:
            best[item.company_id][item.metric] = item

    return {
        cid: {
            name: ScreenerCellValue(
                value=m.value,
                missing_reason=m.missing_reason,
                period_type=m.period_type,
                period_end=m.period_end,
            )
            for name, m in by_metric.items()
        }
        for cid, by_metric in best.items()
    }
