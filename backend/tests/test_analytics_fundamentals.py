import datetime as dt
import math

import pytest
from sqlalchemy.orm import Session

from app.analytics.fundamentals import (
    INSUFFICIENT_HISTORY,
    INSUFFICIENT_QUARTERS,
    MISSING_INPUT,
    NEGATIVE_CAPITAL_EMPLOYED,
    NEGATIVE_EQUITY,
    NON_POSITIVE_BASE,
    NON_POSITIVE_EARNINGS,
    NON_POSITIVE_EBITDA,
    ZERO_DENOMINATOR,
    build_ttm_snapshots,
    compute_all_fundamental_metrics,
    compute_annual_metrics,
    compute_quarterly_metrics,
    compute_ttm_metrics,
    compute_valuation_metrics,
)
from app.analytics.statements import extract_period_snapshots, normalize_label
from app.db.base import utcnow
from app.domain.market_data import LineItem
from app.models import Company, PeriodType, StatementType
from app.repositories import FinancialsRepository


def _inc(period_type: PeriodType, end: dt.date, label: str, value: float | None) -> LineItem:
    return LineItem(StatementType.INCOME, period_type, end, label, value)


def _bs(period_type: PeriodType, end: dt.date, label: str, value: float | None) -> LineItem:
    return LineItem(StatementType.BALANCE_SHEET, period_type, end, label, value)


def _cf(period_type: PeriodType, end: dt.date, label: str, value: float | None) -> LineItem:
    return LineItem(StatementType.CASH_FLOW, period_type, end, label, value)


def _quarter_items(
    end: dt.date,
    *,
    rev: float | None = 100.0,
    ebit: float | None = 20.0,
    ebitda: float | None = 25.0,
    ni: float | None = 12.0,
    ocf: float | None = 18.0,
    capex: float | None = -5.0,
    assets: float | None = 500.0,
    cur_liab: float | None = 100.0,
    equity: float | None = 200.0,
    debt: float | None = 80.0,
    cash: float | None = 30.0,
    shares: float | None = 10.0,
) -> list[LineItem]:
    p = PeriodType.QUARTERLY
    return [
        _inc(p, end, "TotalRevenue", rev),
        _inc(p, end, "EBIT", ebit),
        _inc(p, end, "EBITDA", ebitda),
        _inc(p, end, "NetIncome", ni),
        _inc(p, end, "InterestExpense", -4.0),
        _cf(p, end, "OperatingCashFlow", ocf),
        _cf(p, end, "CapitalExpenditure", capex),
        _bs(p, end, "TotalAssets", assets),
        _bs(p, end, "CurrentAssets", 150.0),
        _bs(p, end, "CurrentLiabilities", cur_liab),
        _bs(p, end, "StockholdersEquity", equity),
        _bs(p, end, "TotalDebt", debt),
        _bs(p, end, "CashAndCashEquivalents", cash),
        _bs(p, end, "OrdinarySharesNumber", shares),
    ]


# Label normalization & canonical extraction -----------------------------------------------


def test_label_normalization_and_fallbacks() -> None:
    assert normalize_label("Total Revenue") == "totalrevenue"
    assert normalize_label("Cash & Cash Equivalents") == "cashcashequivalents"

    end = dt.date(2025, 3, 31)
    items = [
        _inc(PeriodType.ANNUAL, end, "Total Revenue", 1000.0),
        _inc(PeriodType.ANNUAL, end, "Operating Income", 150.0),
        _inc(PeriodType.ANNUAL, end, "Diluted Average Shares", 50.0),
        _bs(PeriodType.ANNUAL, end, "Long Term Debt", 200.0),
        _bs(PeriodType.ANNUAL, end, "Current Debt", 50.0),
        _cf(PeriodType.ANNUAL, end, "Operating Cash Flow", 180.0),
        _cf(PeriodType.ANNUAL, end, "Capital Expenditure", 40.0),  # positive convention
    ]

    snaps = extract_period_snapshots(items, PeriodType.ANNUAL)
    snap = snaps[end]
    assert snap.revenue == 1000.0
    assert snap.ebit == 150.0
    assert snap.total_debt == 250.0
    assert snap.free_cash_flow == 140.0  # 180 - abs(40)
    assert snap.shares_outstanding == 50.0


# TTM calculation --------------------------------------------------------------------------


def test_ttm_sums_four_consecutive_quarters_and_uses_latest_balance_sheet() -> None:
    q1 = dt.date(2025, 6, 30)
    q2 = dt.date(2025, 9, 30)
    q3 = dt.date(2025, 12, 31)
    q4 = dt.date(2026, 3, 31)
    items = [
        *_quarter_items(q1, rev=100.0, ni=10.0, equity=150.0),
        *_quarter_items(q2, rev=110.0, ni=12.0, equity=160.0),
        *_quarter_items(q3, rev=120.0, ni=14.0, equity=180.0),
        *_quarter_items(q4, rev=130.0, ni=16.0, equity=200.0, debt=50.0, cash=20.0),
    ]

    ttm_snaps = build_ttm_snapshots(extract_period_snapshots(items, PeriodType.QUARTERLY))
    assert len(ttm_snaps) == 1
    assert ttm_snaps[0].period_end == q4
    facts = ttm_snaps[0].facts
    assert facts is not None
    assert facts.revenue == 460.0
    assert facts.net_income == 52.0
    assert facts.free_cash_flow == 52.0  # 4 * (18 - 5)
    assert facts.total_equity == 200.0  # latest quarter BS, not summed
    assert facts.total_debt == 50.0

    by_metric = {m.metric: m for m in compute_ttm_metrics(items)}
    assert by_metric["revenue"].fiscal_year == 2026
    assert by_metric["revenue"].fiscal_quarter == 4
    assert by_metric["roe"].value == pytest.approx(52.0 / 200.0)
    assert by_metric["roce"].value == pytest.approx(80.0 / (500.0 - 100.0))
    assert by_metric["net_debt"].value == 30.0
    assert by_metric["interest_coverage"].value == pytest.approx(80.0 / 16.0)


def test_ttm_refuses_non_consecutive_quarters_and_short_history() -> None:
    short = _quarter_items(dt.date(2025, 6, 30)) + _quarter_items(dt.date(2025, 9, 30))
    short_metrics = {m.metric: m for m in compute_ttm_metrics(short)}
    assert short_metrics["revenue"].value is None
    assert short_metrics["revenue"].missing_reason == INSUFFICIENT_QUARTERS

    # Skip Q3 FY2026 (2025-12-31) -> 4 points exist, not consecutive
    gapped = (
        _quarter_items(dt.date(2025, 3, 31))
        + _quarter_items(dt.date(2025, 6, 30))
        + _quarter_items(dt.date(2025, 9, 30))
        + _quarter_items(dt.date(2026, 3, 31))
    )
    gapped_metrics = {m.metric: m for m in compute_ttm_metrics(gapped)}
    assert gapped_metrics["revenue"].value is None
    assert gapped_metrics["revenue"].missing_reason == INSUFFICIENT_QUARTERS


def test_ttm_marks_missing_input_when_one_quarter_lacks_a_line_item() -> None:
    items = [
        *_quarter_items(dt.date(2025, 6, 30), rev=100.0),
        *_quarter_items(dt.date(2025, 9, 30), rev=None),
        *_quarter_items(dt.date(2025, 12, 31), rev=120.0),
        *_quarter_items(dt.date(2026, 3, 31), rev=130.0),
    ]
    by_metric = {m.metric: m for m in compute_ttm_metrics(items)}
    assert by_metric["revenue"].value is None
    assert by_metric["revenue"].missing_reason == MISSING_INPUT
    assert by_metric["net_profit_margin"].value is None
    assert by_metric["net_profit_margin"].missing_reason == MISSING_INPUT
    assert by_metric["net_income"].value == 48.0  # unaffected items still compute


# Annual growth, ratios & edge cases -------------------------------------------------------


def test_annual_ratios_and_cagr() -> None:
    years = [
        (dt.date(2022, 3, 31), 1000.0, 100.0),
        (dt.date(2023, 3, 31), 1200.0, 120.0),
        (dt.date(2024, 3, 31), 1440.0, 150.0),
        (dt.date(2025, 3, 31), 1728.0, 200.0),
    ]
    items: list[LineItem] = []
    for end, rev, ni in years:
        items.extend(
            [
                _inc(PeriodType.ANNUAL, end, "TotalRevenue", rev),
                _inc(PeriodType.ANNUAL, end, "EBIT", rev * 0.2),
                _inc(PeriodType.ANNUAL, end, "EBITDA", rev * 0.25),
                _inc(PeriodType.ANNUAL, end, "NetIncome", ni),
                _cf(PeriodType.ANNUAL, end, "OperatingCashFlow", ni * 1.1),
                _cf(PeriodType.ANNUAL, end, "CapitalExpenditure", -50.0),
                _bs(PeriodType.ANNUAL, end, "StockholdersEquity", 1000.0),
                _bs(PeriodType.ANNUAL, end, "TotalDebt", 400.0),
            ]
        )

    annual = compute_annual_metrics(items)
    fy22 = {m.metric: m for m in annual if m.fiscal_year == 2022}
    fy25 = {m.metric: m for m in annual if m.fiscal_year == 2025}

    assert fy22["revenue_growth_yoy"].value is None
    assert fy22["revenue_growth_yoy"].missing_reason == INSUFFICIENT_HISTORY
    assert fy25["revenue_growth_yoy"].value == pytest.approx(0.20)
    assert fy25["revenue_cagr_3y"].value == pytest.approx(0.20)
    assert fy25["net_income_cagr_3y"].value == pytest.approx(2.0 ** (1.0 / 3.0) - 1.0)
    # ROCE falls back to equity + debt when current liabilities are absent
    assert fy25["roce"].value == pytest.approx((1728.0 * 0.2) / 1400.0)


def test_ratio_edge_cases_record_explicit_missing_reasons() -> None:
    d1 = dt.date(2024, 3, 31)
    d2 = dt.date(2025, 3, 31)
    items = [
        _inc(PeriodType.ANNUAL, d1, "TotalRevenue", 0.0),
        _inc(PeriodType.ANNUAL, d1, "NetIncome", -50.0),
        _inc(PeriodType.ANNUAL, d2, "TotalRevenue", 500.0),
        _inc(PeriodType.ANNUAL, d2, "EBIT", 40.0),
        _inc(PeriodType.ANNUAL, d2, "NetIncome", 30.0),
        _inc(PeriodType.ANNUAL, d2, "InterestExpense", 0.0),
        _cf(PeriodType.ANNUAL, d2, "OperatingCashFlow", 25.0),
        _bs(PeriodType.ANNUAL, d2, "StockholdersEquity", -100.0),
        _bs(PeriodType.ANNUAL, d2, "TotalAssets", 100.0),
        _bs(PeriodType.ANNUAL, d2, "CurrentLiabilities", 150.0),
        _bs(PeriodType.ANNUAL, d2, "TotalDebt", 80.0),
    ]

    fy25 = {m.metric: m for m in compute_annual_metrics(items) if m.fiscal_year == 2025}
    assert fy25["roe"].value is None
    assert fy25["roe"].missing_reason == NEGATIVE_EQUITY
    assert fy25["debt_to_equity"].missing_reason == NEGATIVE_EQUITY
    assert fy25["roce"].missing_reason == NEGATIVE_CAPITAL_EMPLOYED
    assert fy25["interest_coverage"].missing_reason == ZERO_DENOMINATOR
    assert fy25["revenue_growth_yoy"].missing_reason == ZERO_DENOMINATOR
    assert fy25["net_income_growth_yoy"].missing_reason == NON_POSITIVE_BASE


# Valuation multiples & persistence --------------------------------------------------------


def test_valuation_multiples_and_edge_cases() -> None:
    end = dt.date(2026, 3, 31)
    ok = {
        m.metric: m
        for m in compute_valuation_metrics(
            latest_close=1500.0,
            period_end=end,
            period_type=PeriodType.TTM,
            shares_outstanding=1_000_000.0,
            net_income=75_000_000.0,
            ebitda=120_000_000.0,
            total_equity=500_000_000.0,
            total_debt=200_000_000.0,
            cash_and_equivalents=50_000_000.0,
        )
    }
    assert ok["market_cap"].value == pytest.approx(1.5e9)
    assert ok["pe_ratio"].value == pytest.approx(20.0)
    assert ok["pb_ratio"].value == pytest.approx(3.0)
    assert ok["ev_to_ebitda"].value == pytest.approx(1.65e9 / 120_000_000.0)

    neg = {
        m.metric: m
        for m in compute_valuation_metrics(
            latest_close=math.nan,
            period_end=end,
            period_type=PeriodType.ANNUAL,
            shares_outstanding=100.0,
            net_income=-10.0,
            ebitda=0.0,
            total_equity=-5.0,
            total_debt=10.0,
            cash_and_equivalents=5.0,
        )
    }
    assert neg["market_cap"].missing_reason == MISSING_INPUT
    assert neg["pe_ratio"].missing_reason == MISSING_INPUT

    loss = {
        m.metric: m
        for m in compute_valuation_metrics(
            latest_close=100.0,
            period_end=end,
            period_type=PeriodType.TTM,
            shares_outstanding=100.0,
            net_income=-10.0,
            ebitda=-2.0,
            total_equity=-5.0,
            total_debt=10.0,
            cash_and_equivalents=5.0,
        )
    }
    assert loss["pe_ratio"].missing_reason == NON_POSITIVE_EARNINGS
    assert loss["pb_ratio"].missing_reason == NEGATIVE_EQUITY
    assert loss["ev_to_ebitda"].missing_reason == NON_POSITIVE_EBITDA


def test_computed_metrics_persist_cleanly_in_database(session: Session, company: Company) -> None:
    items = [
        *_quarter_items(dt.date(2025, 6, 30)),
        *_quarter_items(dt.date(2025, 9, 30)),
        *_quarter_items(dt.date(2025, 12, 31)),
        *_quarter_items(dt.date(2026, 3, 31)),
        _inc(PeriodType.ANNUAL, dt.date(2025, 3, 31), "TotalRevenue", 350.0),
        _inc(PeriodType.ANNUAL, dt.date(2025, 3, 31), "NetIncome", 40.0),
    ]
    metrics = compute_all_fundamental_metrics(items)
    quarterly_only = compute_quarterly_metrics(items)
    assert quarterly_only

    repo = FinancialsRepository(session)
    written = repo.upsert_metrics(company.id, metrics, computed_at=utcnow())
    session.flush()

    assert written == len(metrics)
    assert len(repo.get_metrics(company.id, period_type=PeriodType.TTM)) > 0
