"""Fundamental financial analytics: TTM aggregation, ratios, growth and valuation helpers.

Every missing value produces an explicit `missing_reason` string rather than zero or NaN.
See `docs/methodology.md` for all formulas and edge-case rules.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from app.analytics.fiscal_year import fiscal_period, fiscal_year
from app.analytics.statements import CanonicalFacts, LineItemLike, extract_period_snapshots
from app.models.enums import PeriodType
from app.repositories._values import clean_float
from app.repositories.financials import MetricValue

# Standard missing_reason codes stored alongside NULL values in `metrics`.
MISSING_INPUT = "missing_input"
ZERO_DENOMINATOR = "zero_denominator"
NEGATIVE_EQUITY = "negative_equity"
NEGATIVE_CAPITAL_EMPLOYED = "negative_capital_employed"
NON_POSITIVE_BASE = "non_positive_base"
NON_POSITIVE_EARNINGS = "non_positive_earnings"
NON_POSITIVE_EBITDA = "non_positive_ebitda"
INSUFFICIENT_QUARTERS = "insufficient_quarters"
INSUFFICIENT_HISTORY = "insufficient_history"

_MIN_QUARTER_DAYS = 60
_MAX_QUARTER_DAYS = 120

_FLOW_FIELDS = (
    "revenue",
    "ebit",
    "ebitda",
    "pretax_income",
    "tax_expense",
    "interest_expense",
    "net_income",
    "operating_cash_flow",
    "capex",
    "free_cash_flow",
)


@dataclass(frozen=True, slots=True)
class TTMSnapshot:
    """Trailing Twelve Months facts anchored at `period_end`, or why TTM could not be built."""

    period_end: dt.date
    facts: CanonicalFacts | None
    missing_reason: str | None = None


def _are_consecutive_quarters(dates: Sequence[dt.date]) -> bool:
    if len(dates) != 4:
        return False
    periods = [fiscal_period(d) for d in dates]
    for idx in range(1, 4):
        gap = (dates[idx] - dates[idx - 1]).days
        if not _MIN_QUARTER_DAYS <= gap <= _MAX_QUARTER_DAYS:
            return False
        if periods[idx - 1].next_quarter() != periods[idx]:
            return False
    return True


def _sum_flow_field(window: Sequence[CanonicalFacts], field: str) -> float | None:
    values = [getattr(snap, field) for snap in window]
    if any(v is None for v in values):
        return None
    return float(sum(values))


def build_ttm_snapshots(quarterly_snapshots: dict[dt.date, CanonicalFacts]) -> list[TTMSnapshot]:
    """Build rolling TTM snapshots for every quarterly date that has 4 consecutive quarters.

    When fewer than 4 quarterly snapshots exist at the latest date (or the latest 4 have a gap),
    a final `TTMSnapshot` with `facts=None` and `missing_reason="insufficient_quarters"` is
    returned so callers can persist the reason explicitly.
    """
    ordered_dates = sorted(quarterly_snapshots)
    if not ordered_dates:
        return []

    results: list[TTMSnapshot] = []
    for idx in range(3, len(ordered_dates)):
        window_dates = ordered_dates[idx - 3 : idx + 1]
        end_date = window_dates[-1]
        if not _are_consecutive_quarters(window_dates):
            if idx == len(ordered_dates) - 1:
                results.append(TTMSnapshot(end_date, None, INSUFFICIENT_QUARTERS))
            continue

        window_facts = [quarterly_snapshots[d] for d in window_dates]
        latest = window_facts[-1]
        flow_sums = {field: _sum_flow_field(window_facts, field) for field in _FLOW_FIELDS}
        if flow_sums["free_cash_flow"] is None:
            ocf, capex = flow_sums["operating_cash_flow"], flow_sums["capex"]
            if ocf is not None and capex is not None:
                flow_sums["free_cash_flow"] = ocf - abs(capex)

        results.append(
            TTMSnapshot(
                period_end=end_date,
                facts=CanonicalFacts(
                    period_type=PeriodType.TTM,
                    period_end=end_date,
                    revenue=flow_sums["revenue"],
                    ebit=flow_sums["ebit"],
                    ebitda=flow_sums["ebitda"],
                    pretax_income=flow_sums["pretax_income"],
                    tax_expense=flow_sums["tax_expense"],
                    interest_expense=flow_sums["interest_expense"],
                    net_income=flow_sums["net_income"],
                    operating_cash_flow=flow_sums["operating_cash_flow"],
                    capex=flow_sums["capex"],
                    free_cash_flow=flow_sums["free_cash_flow"],
                    total_assets=latest.total_assets,
                    current_assets=latest.current_assets,
                    current_liabilities=latest.current_liabilities,
                    total_equity=latest.total_equity,
                    total_debt=latest.total_debt,
                    cash_and_equivalents=latest.cash_and_equivalents,
                    shares_outstanding=latest.shares_outstanding,
                ),
            )
        )

    if len(ordered_dates) < 4:
        results.append(TTMSnapshot(ordered_dates[-1], None, INSUFFICIENT_QUARTERS))

    return results


def _safe_ratio(
    numerator: float | None,
    denominator: float | None,
    *,
    negative_denominator_reason: str | None = None,
) -> tuple[float | None, str | None]:
    if numerator is None or denominator is None:
        return None, MISSING_INPUT
    if denominator == 0:
        return None, ZERO_DENOMINATOR
    if negative_denominator_reason is not None and denominator < 0:
        return None, negative_denominator_reason
    return numerator / denominator, None


def _capital_employed(facts: CanonicalFacts) -> float | None:
    if facts.total_assets is not None and facts.current_liabilities is not None:
        return facts.total_assets - facts.current_liabilities
    if facts.total_equity is not None and facts.total_debt is not None:
        return facts.total_equity + facts.total_debt
    return None


def _metric(
    name: str,
    period_type: PeriodType,
    period_end: dt.date,
    fy: int,
    fq: int | None,
    value: float | None,
    reason: str | None,
) -> MetricValue:
    cleaned = clean_float(value)
    if cleaned is None:
        return MetricValue(name, period_type, period_end, fy, fq, None, reason or MISSING_INPUT)
    return MetricValue(name, period_type, period_end, fy, fq, cleaned, None)


def _snapshot_ratios(
    facts: CanonicalFacts,
    *,
    period_type: PeriodType,
    fy: int,
    fq: int | None,
    include_balance_ratios: bool,
) -> list[MetricValue]:
    end = facts.period_end
    metrics: list[MetricValue] = []

    def add(name: str, val: float | None, reason: str | None = None) -> None:
        metrics.append(_metric(name, period_type, end, fy, fq, val, reason))

    # Flow totals useful for screening and display
    add("revenue", facts.revenue)
    add("ebit", facts.ebit)
    add("ebitda", facts.ebitda)
    add("net_income", facts.net_income)
    add("operating_cash_flow", facts.operating_cash_flow)
    add("free_cash_flow", facts.free_cash_flow)

    # Profitability & cash-flow quality
    add("operating_margin", *_safe_ratio(facts.ebit, facts.revenue))
    add("ebitda_margin", *_safe_ratio(facts.ebitda, facts.revenue))
    add("net_profit_margin", *_safe_ratio(facts.net_income, facts.revenue))
    add("fcf_margin", *_safe_ratio(facts.free_cash_flow, facts.revenue))
    add(
        "cfo_to_net_income",
        *_safe_ratio(
            facts.operating_cash_flow,
            facts.net_income,
            negative_denominator_reason=NON_POSITIVE_EARNINGS,
        ),
    )
    interest_abs = abs(facts.interest_expense) if facts.interest_expense is not None else None
    add("interest_coverage", *_safe_ratio(facts.ebit, interest_abs))

    if include_balance_ratios:
        add(
            "roe",
            *_safe_ratio(
                facts.net_income,
                facts.total_equity,
                negative_denominator_reason=NEGATIVE_EQUITY,
            ),
        )
        add(
            "roce",
            *_safe_ratio(
                facts.ebit,
                _capital_employed(facts),
                negative_denominator_reason=NEGATIVE_CAPITAL_EMPLOYED,
            ),
        )
        add("roa", *_safe_ratio(facts.net_income, facts.total_assets))
        add(
            "debt_to_equity",
            *_safe_ratio(
                facts.total_debt,
                facts.total_equity,
                negative_denominator_reason=NEGATIVE_EQUITY,
            ),
        )
        if facts.total_debt is not None and facts.cash_and_equivalents is not None:
            add("net_debt", facts.total_debt - facts.cash_and_equivalents)
        else:
            add("net_debt", None, MISSING_INPUT)
        add("current_ratio", *_safe_ratio(facts.current_assets, facts.current_liabilities))

    return metrics


def _yoy_growth(
    current: float | None, previous: float | None, *, prev_exists: bool
) -> tuple[float | None, str | None]:
    if not prev_exists:
        return None, INSUFFICIENT_HISTORY
    if current is None or previous is None:
        return None, MISSING_INPUT
    if previous == 0:
        return None, ZERO_DENOMINATOR
    if previous < 0:
        return None, NON_POSITIVE_BASE
    return (current - previous) / previous, None


def _cagr_3y(
    current: float | None, base: float | None, *, history_exists: bool
) -> tuple[float | None, str | None]:
    if not history_exists:
        return None, INSUFFICIENT_HISTORY
    if current is None or base is None:
        return None, MISSING_INPUT
    if base <= 0 or current <= 0:
        return None, NON_POSITIVE_BASE
    return (current / base) ** (1.0 / 3.0) - 1.0, None


def compute_annual_metrics(items: Sequence[LineItemLike]) -> list[MetricValue]:
    """Compute annual ratios and YoY / 3Y CAGR growth metrics from annual statement items."""
    snapshots = extract_period_snapshots(items, PeriodType.ANNUAL)
    ordered_dates = sorted(snapshots)
    by_fy = {fiscal_year(d): snapshots[d] for d in ordered_dates}

    results: list[MetricValue] = []
    for d in ordered_dates:
        snap = snapshots[d]
        fy = fiscal_year(d)
        results.extend(
            _snapshot_ratios(
                snap,
                period_type=PeriodType.ANNUAL,
                fy=fy,
                fq=None,
                include_balance_ratios=True,
            )
        )

        prev = by_fy.get(fy - 1)
        rev_yoy, rev_yoy_reason = _yoy_growth(
            snap.revenue, prev.revenue if prev else None, prev_exists=prev is not None
        )
        ni_yoy, ni_yoy_reason = _yoy_growth(
            snap.net_income, prev.net_income if prev else None, prev_exists=prev is not None
        )
        base3 = by_fy.get(fy - 3)
        rev_cagr, rev_cagr_reason = _cagr_3y(
            snap.revenue, base3.revenue if base3 else None, history_exists=base3 is not None
        )
        ni_cagr, ni_cagr_reason = _cagr_3y(
            snap.net_income, base3.net_income if base3 else None, history_exists=base3 is not None
        )

        results.extend(
            [
                _metric(
                    "revenue_growth_yoy", PeriodType.ANNUAL, d, fy, None, rev_yoy, rev_yoy_reason
                ),
                _metric(
                    "net_income_growth_yoy", PeriodType.ANNUAL, d, fy, None, ni_yoy, ni_yoy_reason
                ),
                _metric(
                    "revenue_cagr_3y", PeriodType.ANNUAL, d, fy, None, rev_cagr, rev_cagr_reason
                ),
                _metric(
                    "net_income_cagr_3y", PeriodType.ANNUAL, d, fy, None, ni_cagr, ni_cagr_reason
                ),
            ]
        )

    return results


def compute_quarterly_metrics(items: Sequence[LineItemLike]) -> list[MetricValue]:
    """Compute per-quarter margin and interest-coverage metrics from quarterly statements."""
    snapshots = extract_period_snapshots(items, PeriodType.QUARTERLY)
    results: list[MetricValue] = []
    for d in sorted(snapshots):
        fp = fiscal_period(d)
        results.extend(
            _snapshot_ratios(
                snapshots[d],
                period_type=PeriodType.QUARTERLY,
                fy=fp.year,
                fq=fp.quarter,
                include_balance_ratios=False,
            )
        )
    return results


def compute_ttm_metrics(
    items: Sequence[LineItemLike], *, as_of: dt.date | None = None
) -> list[MetricValue]:
    """Compute TTM flow totals and ratios across 4 consecutive quarters (optionally for `as_of`)."""
    quarterly = extract_period_snapshots(items, PeriodType.QUARTERLY)
    ttm_snapshots = build_ttm_snapshots(quarterly)
    if as_of is not None:
        ttm_snapshots = [snap for snap in ttm_snapshots if snap.period_end == as_of]

    results: list[MetricValue] = []
    for snap in ttm_snapshots:
        fp = fiscal_period(snap.period_end)
        if snap.facts is None:
            for metric_name in (
                *_FLOW_FIELDS[:4],
                "operating_cash_flow",
                "free_cash_flow",
                "operating_margin",
                "ebitda_margin",
                "net_profit_margin",
                "fcf_margin",
                "cfo_to_net_income",
                "interest_coverage",
                "roe",
                "roce",
                "roa",
                "debt_to_equity",
                "net_debt",
                "current_ratio",
            ):
                results.append(
                    _metric(
                        metric_name,
                        PeriodType.TTM,
                        snap.period_end,
                        fp.year,
                        fp.quarter,
                        None,
                        snap.missing_reason or INSUFFICIENT_QUARTERS,
                    )
                )
            continue

        results.extend(
            _snapshot_ratios(
                snap.facts,
                period_type=PeriodType.TTM,
                fy=fp.year,
                fq=fp.quarter,
                include_balance_ratios=True,
            )
        )

    return results


def compute_valuation_metrics(
    *,
    latest_close: float | None,
    period_end: dt.date,
    period_type: PeriodType,
    shares_outstanding: float | None,
    net_income: float | None,
    ebitda: float | None,
    total_equity: float | None,
    total_debt: float | None,
    cash_and_equivalents: float | None,
) -> list[MetricValue]:
    """Compute market-cap and price-based valuation multiples (P/E, P/B, EV/EBITDA)."""
    fp = fiscal_period(period_end)
    fq = None if period_type == PeriodType.ANNUAL else fp.quarter

    price = clean_float(latest_close)
    shares = clean_float(shares_outstanding)
    if price is None or shares is None or shares <= 0 or price < 0:
        market_cap: float | None = None
        mc_reason: str | None = (
            ZERO_DENOMINATOR
            if shares == 0
            else (NON_POSITIVE_BASE if (shares or 1) < 0 else MISSING_INPUT)
        )
    else:
        market_cap = price * shares
        mc_reason = None

    pe, pe_reason = _safe_ratio(
        market_cap, net_income, negative_denominator_reason=NON_POSITIVE_EARNINGS
    )
    if market_cap is None:
        pe_reason = mc_reason

    pb, pb_reason = _safe_ratio(
        market_cap, total_equity, negative_denominator_reason=NEGATIVE_EQUITY
    )
    if market_cap is None:
        pb_reason = mc_reason

    if market_cap is None or total_debt is None or cash_and_equivalents is None:
        ev: float | None = None
        ev_reason: str | None = mc_reason if market_cap is None else MISSING_INPUT
    else:
        ev = market_cap + total_debt - cash_and_equivalents
        ev_reason = None

    ev_ebitda, ev_ebitda_reason = _safe_ratio(
        ev, ebitda, negative_denominator_reason=NON_POSITIVE_EBITDA
    )
    if ev is None:
        ev_ebitda_reason = ev_reason

    return [
        _metric("market_cap", period_type, period_end, fp.year, fq, market_cap, mc_reason),
        _metric("pe_ratio", period_type, period_end, fp.year, fq, pe, pe_reason),
        _metric("pb_ratio", period_type, period_end, fp.year, fq, pb, pb_reason),
        _metric("ev_to_ebitda", period_type, period_end, fp.year, fq, ev_ebitda, ev_ebitda_reason),
    ]


def compute_all_fundamental_metrics(items: Sequence[LineItemLike]) -> list[MetricValue]:
    """Compute annual, quarterly and TTM fundamental metrics from raw statement line items."""
    return [
        *compute_annual_metrics(items),
        *compute_quarterly_metrics(items),
        *compute_ttm_metrics(items),
    ]
