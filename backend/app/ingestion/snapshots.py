"""Fast parallel snapshot ingestion for all screener KPIs with trading-day freshness checks."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session, sessionmaker

from app.analytics.fiscal_year import fiscal_year
from app.db.base import utcnow
from app.db.upsert import upsert
from app.ingestion.clock import latest_trading_day
from app.models import Company, DailyPriceBar, Exchange, Listing, Metric, PeriodType

# High-liquidity NSE large-caps (Nifty ~60) so Market Cap DESC sorting puts key stocks on page 1.
TOP_NSE_SYMBOLS: tuple[str, ...] = (
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "BHARTIARTL",
    "ICICIBANK",
    "INFY",
    "SBIN",
    "LICI",
    "ITC",
    "HINDUNILVR",
    "LT",
    "HCLTECH",
    "BAJFINANCE",
    "SUNPHARMA",
    "M&M",
    "MARUTI",
    "KOTAKBANK",
    "WIPRO",
    "ULTRACEMCO",
    "AXISBANK",
    "NTPC",
    "ONGC",
    "TITAN",
    "ADANIENT",
    "ADANIPORTS",
    "POWERGRID",
    "COALINDIA",
    "BAJAJFINSV",
    "NESTLEIND",
    "JSWSTEEL",
    "TATASTEEL",
    "ASIANPAINT",
    "GRASIM",
    "TECHM",
    "HINDALCO",
    "BAJAJ-AUTO",
    "DRREDDY",
    "CIPLA",
    "EICHERMOT",
    "INDUSINDBK",
    "APOLLOHOSP",
    "SBILIFE",
    "HDFCLIFE",
    "TATACONSUM",
    "BRITANNIA",
    "DIVISLAB",
    "HEROMOTOCO",
    "TRENT",
    "BEL",
    "BPCL",
    "HAL",
    "DMART",
    "ZOMATO",
    "VBL",
    "PIDILITIND",
    "SIEMENS",
    "ABB",
    "DLF",
    "INDIGO",
)

SNAPSHOT_TTM_METRICS: tuple[str, ...] = (
    "market_cap",
    "pe_ratio",
    "pb_ratio",
    "ev_to_ebitda",
    "roe",
    "roce",
    "roa",
    "operating_margin",
    "ebitda_margin",
    "net_profit_margin",
    "fcf_margin",
    "cfo_to_net_income",
    "debt_to_equity",
    "net_debt",
    "current_ratio",
    "interest_coverage",
    "revenue",
    "ebitda",
    "net_income",
    "free_cash_flow",
)

SNAPSHOT_ANNUAL_METRICS: tuple[str, ...] = (
    "revenue_growth_yoy",
    "net_income_growth_yoy",
    "revenue_cagr_3y",
    "net_income_cagr_3y",
)

_COMMIT_BATCH_SIZE = 50


@dataclass(frozen=True, slots=True)
class SnapshotData:
    symbol: str
    price: float | None
    price_date: dt.date
    annual_period_end: dt.date
    ttm_metrics: dict[str, float | None]
    annual_metrics: dict[str, float | None]
    sector: str | None
    industry: str | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class SnapshotSummary:
    total: int
    succeeded: int
    failed: int
    skipped_fresh: int = 0


def _clean_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return num


def _first_present(*values: float | None) -> float | None:
    for val in values:
        if val is not None:
            return val
    return None


def _safe_div(
    numerator: float | None,
    denominator: float | None,
    *,
    require_positive_denom: bool = False,
) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    if require_positive_denom and denominator <= 0:
        return None
    return numerator / denominator


def _col_date(col: object) -> dt.date | None:
    if isinstance(col, dt.datetime):
        return col.date()
    if isinstance(col, dt.date):
        return col
    date_fn = getattr(col, "date", None)
    if callable(date_fn):
        res = date_fn()
        if isinstance(res, dt.date):
            return res
    return None


def _first_row_value(df: object, candidates: Sequence[str], col_idx: int = 0) -> float | None:
    if df is None or getattr(df, "empty", True):
        return None
    index = getattr(df, "index", [])
    columns = getattr(df, "columns", [])
    if len(columns) <= col_idx:
        return None
    target_col = columns[col_idx]
    for name in candidates:
        if name in index:
            return _clean_float(df.loc[name, target_col])  # type: ignore[index]
    return None


def _series_by_fy(df: object, candidates: Sequence[str]) -> dict[int, tuple[dt.date, float]]:
    if df is None or getattr(df, "empty", True):
        return {}
    index = getattr(df, "index", [])
    columns = getattr(df, "columns", [])
    row_name = next((name for name in candidates if name in index), None)
    if row_name is None:
        return {}
    by_fy: dict[int, tuple[dt.date, float]] = {}
    for col in columns:
        d = _col_date(col)
        if d is None:
            continue
        val = _clean_float(df.loc[row_name, col])  # type: ignore[index]
        if val is not None:
            by_fy.setdefault(fiscal_year(d), (d, val))
    return by_fy


def compute_roce_from_statements(income_stmt: object, balance_sheet: object) -> float | None:
    """ROCE = EBIT / (Total Assets - Current Liabilities)."""
    ebit = _first_row_value(
        income_stmt,
        ("EBIT", "Operating Income", "Normalized EBITDA", "Pretax Income"),
    )
    total_assets = _first_row_value(balance_sheet, ("Total Assets",))
    current_liab = _first_row_value(
        balance_sheet, ("Current Liabilities", "Total Current Liabilities")
    )
    if ebit is None or total_assets is None:
        return None
    capital_employed = total_assets - (current_liab or 0.0)
    if capital_employed <= 0:
        return None
    return ebit / capital_employed


def _extract_net_income_and_equity(
    income_stmt: object, balance_sheet: object
) -> tuple[float | None, float | None]:
    net_income = _first_row_value(
        income_stmt,
        (
            "Net Income",
            "Net Income Common Stockholders",
            "Net Income From Continuing Operation Net Minority Interest",
            "Normalized Income",
        ),
    )
    equity = _first_row_value(
        balance_sheet,
        (
            "Stockholders Equity",
            "Total Stockholder Equity",
            "Common Stock Equity",
            "Total Equity Gross Minority Interest",
        ),
    )
    return net_income, equity


def compute_roe_from_statements(income_stmt: object, balance_sheet: object) -> float | None:
    """ROE = Net Income / Stockholders' Equity."""
    net_income, equity = _extract_net_income_and_equity(income_stmt, balance_sheet)
    return _safe_div(net_income, equity, require_positive_denom=True)


def _compute_annual_growth(
    income_stmt: object, info: dict[str, object], fallback_date: dt.date
) -> tuple[dt.date, dict[str, float | None]]:
    rev_by_fy = _series_by_fy(income_stmt, ("Total Revenue", "Operating Revenue"))
    ni_by_fy = _series_by_fy(
        income_stmt,
        (
            "Net Income",
            "Net Income Common Stockholders",
            "Net Income From Continuing Operation Net Minority Interest",
            "Normalized Income",
        ),
    )

    latest_dates = [pair[0] for pair in (*rev_by_fy.values(), *ni_by_fy.values())]
    annual_end = max(latest_dates) if latest_dates else fallback_date

    rev_yoy: float | None = None
    rev_cagr_3y: float | None = None
    if rev_by_fy:
        latest_fy = max(rev_by_fy)
        cur_rev = rev_by_fy[latest_fy][1]
        prev_rev = rev_by_fy.get(latest_fy - 1, (annual_end, None))[1]
        if prev_rev is not None and prev_rev > 0:
            rev_yoy = (cur_rev - prev_rev) / prev_rev
        base3_rev = rev_by_fy.get(latest_fy - 3, (annual_end, None))[1]
        if base3_rev is not None and base3_rev > 0 and cur_rev > 0:
            rev_cagr_3y = (cur_rev / base3_rev) ** (1.0 / 3.0) - 1.0
    if rev_yoy is None:
        rev_yoy = _clean_float(info.get("revenueGrowth"))

    ni_yoy: float | None = None
    ni_cagr_3y: float | None = None
    if ni_by_fy:
        latest_fy = max(ni_by_fy)
        cur_ni = ni_by_fy[latest_fy][1]
        prev_ni = ni_by_fy.get(latest_fy - 1, (annual_end, None))[1]
        if prev_ni is not None and prev_ni > 0:
            ni_yoy = (cur_ni - prev_ni) / prev_ni
        base3_ni = ni_by_fy.get(latest_fy - 3, (annual_end, None))[1]
        if base3_ni is not None and base3_ni > 0 and cur_ni > 0:
            ni_cagr_3y = (cur_ni / base3_ni) ** (1.0 / 3.0) - 1.0
    if ni_yoy is None:
        ni_yoy = _clean_float(info.get("earningsGrowth"))

    return annual_end, {
        "revenue_growth_yoy": rev_yoy,
        "net_income_growth_yoy": ni_yoy,
        "revenue_cagr_3y": rev_cagr_3y,
        "net_income_cagr_3y": ni_cagr_3y,
    }


def fetch_yahoo_snapshot(symbol: str, *, today: dt.date | None = None) -> SnapshotData:
    """Fetch price, all 24 screener KPIs, and sector/industry for one NSE symbol from Yahoo."""
    import yfinance as yf  # lazy import

    as_of = today or latest_trading_day()
    try:
        ticker = yf.Ticker(f"{symbol}.NS")
        info: dict[str, object] = {}
        try:
            info = ticker.info or {}
        except Exception:  # noqa: BLE001
            info = {}

        price = _first_present(
            _clean_float(info.get("currentPrice")),
            _clean_float(info.get("regularMarketPrice")),
            _clean_float(info.get("previousClose")),
        )
        price_date = as_of
        if price is None:
            try:
                hist = ticker.history(period="5d", interval="1d", auto_adjust=False, actions=False)
                if (
                    hist is not None
                    and not getattr(hist, "empty", True)
                    and "Close" in hist.columns
                ):
                    closes = hist["Close"].dropna()
                    if not closes.empty:
                        price = _clean_float(closes.iloc[-1])
                        bar_date = _col_date(closes.index[-1])
                        if bar_date is not None:
                            price_date = bar_date
            except Exception:  # noqa: BLE001
                pass

        market_cap = _clean_float(info.get("marketCap"))
        if not info and price is None and market_cap is None:
            return SnapshotData(
                symbol=symbol,
                price=None,
                price_date=price_date,
                annual_period_end=as_of,
                ttm_metrics={},
                annual_metrics={},
                sector=None,
                industry=None,
                error="empty quote from Yahoo Finance",
            )

        sector = str(info["sector"]).strip() if info.get("sector") else None
        industry = str(info["industry"]).strip() if info.get("industry") else None

        income_stmt = None
        balance_sheet = None
        try:
            income_stmt = ticker.income_stmt
            balance_sheet = ticker.balance_sheet
        except Exception:  # noqa: BLE001
            income_stmt = None
            balance_sheet = None

        stmt_revenue = _first_row_value(income_stmt, ("Total Revenue", "Operating Revenue"))
        stmt_ebit = _first_row_value(
            income_stmt,
            ("EBIT", "Operating Income", "Normalized EBITDA", "Pretax Income"),
        )
        stmt_ebitda = _first_row_value(income_stmt, ("EBITDA", "Normalized EBITDA"))
        stmt_interest = _first_row_value(
            income_stmt, ("Interest Expense", "Interest Expense Non Operating")
        )
        stmt_net_income, stmt_equity = _extract_net_income_and_equity(income_stmt, balance_sheet)

        stmt_assets = _first_row_value(balance_sheet, ("Total Assets",))
        stmt_curr_assets = _first_row_value(
            balance_sheet, ("Current Assets", "Total Current Assets")
        )
        stmt_curr_liab = _first_row_value(
            balance_sheet, ("Current Liabilities", "Total Current Liabilities")
        )
        stmt_debt = _first_row_value(
            balance_sheet,
            ("Total Debt", "Long Term Debt And Capital Lease Obligation", "Long Term Debt"),
        )
        stmt_cash = _first_row_value(
            balance_sheet,
            ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"),
        )

        revenue = _first_present(_clean_float(info.get("totalRevenue")), stmt_revenue)
        ebitda = _first_present(_clean_float(info.get("ebitda")), stmt_ebitda)
        net_income = _first_present(_clean_float(info.get("netIncomeToCommon")), stmt_net_income)
        free_cash_flow = _clean_float(info.get("freeCashflow"))
        operating_cash_flow = _clean_float(info.get("operatingCashflow"))
        total_debt = _first_present(_clean_float(info.get("totalDebt")), stmt_debt)
        total_cash = _first_present(_clean_float(info.get("totalCash")), stmt_cash)
        net_debt = (
            total_debt - total_cash if total_debt is not None and total_cash is not None else None
        )

        pe_ratio = _first_present(
            _clean_float(info.get("trailingPE")),
            _safe_div(market_cap, net_income, require_positive_denom=True),
        )
        pb_ratio = _first_present(
            _clean_float(info.get("priceToBook")),
            _safe_div(market_cap, stmt_equity, require_positive_denom=True),
        )
        ev_fallback = (
            _safe_div(market_cap + net_debt, ebitda, require_positive_denom=True)
            if market_cap is not None and net_debt is not None
            else None
        )
        ev_to_ebitda = _first_present(_clean_float(info.get("enterpriseToEbitda")), ev_fallback)

        roe = _first_present(
            _clean_float(info.get("returnOnEquity")),
            _safe_div(net_income, stmt_equity, require_positive_denom=True),
        )
        roce = compute_roce_from_statements(income_stmt, balance_sheet)
        roa = _first_present(
            _clean_float(info.get("returnOnAssets")),
            _safe_div(net_income, stmt_assets, require_positive_denom=True),
        )

        operating_margin = _first_present(
            _clean_float(info.get("operatingMargins")),
            _safe_div(stmt_ebit, stmt_revenue, require_positive_denom=True),
        )

        # Yahoo reports ebitdaMargins=0.0 on banks where EBITDA is None; avoid storing 0%.
        info_ebitda_margin = _clean_float(info.get("ebitdaMargins"))
        if ebitda is None and info_ebitda_margin == 0.0:
            info_ebitda_margin = None
        ebitda_margin = _first_present(
            info_ebitda_margin,
            _safe_div(ebitda, revenue, require_positive_denom=True),
        )

        net_profit_margin = _first_present(
            _clean_float(info.get("profitMargins")),
            _safe_div(net_income, revenue, require_positive_denom=True),
        )
        fcf_margin = _safe_div(free_cash_flow, revenue, require_positive_denom=True)
        cfo_to_net_income = _safe_div(operating_cash_flow, net_income, require_positive_denom=True)

        info_dte = _clean_float(info.get("debtToEquity"))
        debt_to_equity = (
            info_dte / 100.0
            if info_dte is not None
            else _safe_div(total_debt, stmt_equity, require_positive_denom=True)
        )
        current_ratio = _first_present(
            _clean_float(info.get("currentRatio")),
            _safe_div(stmt_curr_assets, stmt_curr_liab, require_positive_denom=True),
        )
        interest_abs = abs(stmt_interest) if stmt_interest is not None else None
        interest_coverage = _safe_div(stmt_ebit, interest_abs, require_positive_denom=True)

        annual_end, annual_metrics = _compute_annual_growth(income_stmt, info, as_of)

        ttm_metrics: dict[str, float | None] = {
            "market_cap": market_cap,
            "pe_ratio": pe_ratio,
            "pb_ratio": pb_ratio,
            "ev_to_ebitda": ev_to_ebitda,
            "roe": roe,
            "roce": roce,
            "roa": roa,
            "operating_margin": operating_margin,
            "ebitda_margin": ebitda_margin,
            "net_profit_margin": net_profit_margin,
            "fcf_margin": fcf_margin,
            "cfo_to_net_income": cfo_to_net_income,
            "debt_to_equity": debt_to_equity,
            "net_debt": net_debt,
            "current_ratio": current_ratio,
            "interest_coverage": interest_coverage,
            "revenue": revenue,
            "ebitda": ebitda,
            "net_income": net_income,
            "free_cash_flow": free_cash_flow,
        }

        return SnapshotData(
            symbol=symbol,
            price=price,
            price_date=price_date,
            annual_period_end=annual_end,
            ttm_metrics=ttm_metrics,
            annual_metrics=annual_metrics,
            sector=sector,
            industry=industry,
        )
    except Exception as exc:  # noqa: BLE001
        return SnapshotData(
            symbol=symbol,
            price=None,
            price_date=as_of,
            annual_period_end=as_of,
            ttm_metrics={},
            annual_metrics={},
            sector=None,
            industry=None,
            error=str(exc),
        )


def _dialect_insert(session: Session):
    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        return sqlite.insert
    if dialect == "postgresql":
        return postgresql.insert
    raise NotImplementedError(f"insert is not implemented for {dialect!r}")


def _metric_row(
    *,
    company_id: int,
    metric_name: str,
    period_type: PeriodType,
    period_end: dt.date,
    value: float | None,
    missing_reason: str | None,
    now: dt.datetime,
) -> dict[str, object] | None:
    if value is None and missing_reason is None:
        return None
    return {
        "company_id": company_id,
        "metric": metric_name,
        "period_type": period_type,
        "period_end": period_end,
        "fiscal_year": fiscal_year(period_end),
        "fiscal_quarter": None,
        "value": value,
        "missing_reason": None if value is not None else missing_reason,
        "computed_at": now,
    }


def get_fresh_company_ids(session: Session, *, as_of: dt.date | None = None) -> set[int]:
    """Return company_ids that already have non-null Market Cap + all TTM & Annual KPIs fresh."""
    target_day = as_of or latest_trading_day()
    ttm_fresh = set(
        session.scalars(
            select(Metric.company_id)
            .where(
                Metric.period_type == PeriodType.TTM,
                Metric.period_end >= target_day,
                Metric.metric.in_(SNAPSHOT_TTM_METRICS),
            )
            .group_by(Metric.company_id)
            .having(func.count(func.distinct(Metric.metric)) >= len(SNAPSHOT_TTM_METRICS))
        )
    )
    if not ttm_fresh:
        return set()
    has_market_cap = set(
        session.scalars(
            select(Metric.company_id).where(
                Metric.company_id.in_(ttm_fresh),
                Metric.period_type == PeriodType.TTM,
                Metric.period_end >= target_day,
                Metric.metric == "market_cap",
                Metric.value.is_not(None),
            )
        )
    )
    if not has_market_cap:
        return set()
    annual_fresh = set(
        session.scalars(
            select(Metric.company_id)
            .where(
                Metric.company_id.in_(has_market_cap),
                Metric.period_type == PeriodType.ANNUAL,
                Metric.metric.in_(SNAPSHOT_ANNUAL_METRICS),
            )
            .group_by(Metric.company_id)
            .having(func.count(func.distinct(Metric.metric)) >= len(SNAPSHOT_ANNUAL_METRICS))
        )
    )
    return has_market_cap & annual_fresh


def get_all_nse_symbols(session: Session) -> list[str]:
    """Return all active NSE listing symbols ordered deterministically."""
    stmt = (
        select(Listing.symbol)
        .where(Listing.exchange == Exchange.NSE, Listing.is_active.is_(True))
        .order_by(Listing.symbol.asc())
    )
    return list(session.scalars(stmt))


def _persist_batch(
    session_factory: sessionmaker[Session],
    results: list[SnapshotData],
    listing_map: dict[str, tuple[int, int]],
) -> tuple[int, int]:
    now = utcnow()
    succeeded = 0
    failed = 0

    with session_factory() as session:
        for snap in results:
            if snap.error is not None:
                failed += 1
                continue
            listing_id, company_id = listing_map[snap.symbol]
            company = session.get(Company, company_id)
            if company is not None:
                if snap.sector and not company.sector:
                    company.sector = snap.sector
                if snap.industry and not company.industry:
                    company.industry = snap.industry

            bar_rows: list[dict[str, object]] = []
            metric_rows: list[dict[str, object]] = []

            if snap.price is not None:
                bar_rows.append(
                    {
                        "listing_id": listing_id,
                        "date": snap.price_date,
                        "open": None,
                        "high": None,
                        "low": None,
                        "close": snap.price,
                        "adj_close": snap.price,
                        "volume": None,
                        "provider": "yfinance_snapshot",
                        "fetched_at": now,
                    }
                )

            has_quote = snap.ttm_metrics.get("market_cap") is not None
            for key in SNAPSHOT_TTM_METRICS:
                val = snap.ttm_metrics.get(key)
                row = _metric_row(
                    company_id=company_id,
                    metric_name=key,
                    period_type=PeriodType.TTM,
                    period_end=snap.price_date,
                    value=val,
                    missing_reason="unavailable_from_provider"
                    if (val is None and has_quote)
                    else None,
                    now=now,
                )
                if row is not None:
                    metric_rows.append(row)

            for key in SNAPSHOT_ANNUAL_METRICS:
                val = snap.annual_metrics.get(key)
                row = _metric_row(
                    company_id=company_id,
                    metric_name=key,
                    period_type=PeriodType.ANNUAL,
                    period_end=snap.annual_period_end,
                    value=val,
                    missing_reason="unavailable_from_provider" if val is None else None,
                    now=now,
                )
                if row is not None:
                    metric_rows.append(row)

            if bar_rows:
                bar_stmt = _dialect_insert(session)(DailyPriceBar).values(bar_rows)
                bar_stmt = bar_stmt.on_conflict_do_nothing(index_elements=["listing_id", "date"])
                session.execute(bar_stmt)

            if metric_rows:
                upsert(
                    session,
                    Metric,
                    metric_rows,
                    key=("company_id", "metric", "period_type", "period_end"),
                    update=("value", "missing_reason", "computed_at"),
                )

            if snap.price is not None or any(
                v is not None for v in (*snap.ttm_metrics.values(), *snap.annual_metrics.values())
            ):
                succeeded += 1
            else:
                failed += 1

        session.commit()

    return succeeded, failed


def ingest_snapshots(
    session_factory: sessionmaker[Session],
    symbols: Iterable[str],
    *,
    max_workers: int = 6,
    only_stale: bool = True,
    as_of: dt.date | None = None,
    batch_size: int = _COMMIT_BATCH_SIZE,
    progress_callback: Callable[[int, int, int, int], None] | None = None,
) -> SnapshotSummary:
    """Fetch snapshots in parallel for stale symbols and persist them in SQLite batches."""
    unique_symbols = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    if not unique_symbols:
        return SnapshotSummary(total=0, succeeded=0, failed=0, skipped_fresh=0)

    target_day = as_of or latest_trading_day()

    with session_factory() as session:
        listing_map: dict[str, tuple[int, int]] = {}
        stmt = select(Listing.symbol, Listing.id, Listing.company_id).where(
            Listing.exchange == Exchange.NSE, Listing.symbol.in_(unique_symbols)
        )
        for sym, listing_id, company_id in session.execute(stmt):
            listing_map[sym] = (listing_id, company_id)

        known_symbols = [s for s in unique_symbols if s in listing_map]
        if not known_symbols:
            return SnapshotSummary(total=0, succeeded=0, failed=0, skipped_fresh=0)

        if only_stale:
            fresh_ids = get_fresh_company_ids(session, as_of=target_day)
            target_symbols = [s for s in known_symbols if listing_map[s][1] not in fresh_ids]
            skipped_fresh = len(known_symbols) - len(target_symbols)
        else:
            target_symbols = known_symbols
            skipped_fresh = 0

    if not target_symbols:
        return SnapshotSummary(total=0, succeeded=0, failed=0, skipped_fresh=skipped_fresh)

    total = len(target_symbols)
    succeeded = 0
    failed = 0
    processed = 0
    step = max(1, batch_size)

    for start in range(0, total, step):
        chunk = target_symbols[start : start + step]
        results: list[SnapshotData] = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(fetch_yahoo_snapshot, sym, today=target_day): sym for sym in chunk
            }
            for future in as_completed(futures):
                results.append(future.result())

        batch_ok, batch_err = _persist_batch(session_factory, results, listing_map)
        succeeded += batch_ok
        failed += batch_err
        processed += len(chunk)
        if progress_callback is not None:
            progress_callback(processed, total, succeeded, failed)

    return SnapshotSummary(
        total=total,
        succeeded=succeeded,
        failed=failed,
        skipped_fresh=skipped_fresh,
    )
