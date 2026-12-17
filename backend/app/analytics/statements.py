"""Normalize provider-specific statement line-item labels into canonical financial facts.

Raw labels in `statement_line_items` (e.g. yfinance's `TotalRevenue` or `"Total Revenue"`) are
kept untouched in the database; this module maps them at analytics time without altering raw rows.
"""

import datetime as dt
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.models.enums import PeriodType, StatementType
from app.repositories._values import clean_float

_NON_ALNUM = re.compile(r"[^a-z0-9]")


class LineItemLike(Protocol):
    statement: StatementType
    period_type: PeriodType
    period_end: dt.date
    line_item: str
    value: float | None


def normalize_label(label: str) -> str:
    """Lowercase and strip whitespace/punctuation so 'Total Revenue' == 'TotalRevenue'."""
    return _NON_ALNUM.sub("", label.lower())


# Ordered by preference within each (StatementType, canonical_field) pair.
INCOME_ALIASES: dict[str, tuple[str, ...]] = {
    "revenue": ("totalrevenue", "operatingrevenue", "revenue"),
    "ebit": ("ebit", "operatingincome"),
    "ebitda": ("ebitda", "normalizedebitda"),
    "pretax_income": ("pretaxincome", "incomebeforetax"),
    "tax_expense": ("taxprovision", "incometaxexpense"),
    "interest_expense": ("interestexpense", "interestexpensenonoperating"),
    "net_income": (
        "netincome",
        "netincomecommonstockholders",
        "netincomecontinuousoperations",
        "netincomefromcontinuinganddiscontinuedoperation",
    ),
    "shares_outstanding": ("dilutedaverageshares", "basicaverageshares"),
}

BALANCE_SHEET_ALIASES: dict[str, tuple[str, ...]] = {
    "total_assets": ("totalassets",),
    "current_assets": ("currentassets", "totalcurrentassets"),
    "current_liabilities": ("currentliabilities", "totalcurrentliabilities"),
    "total_equity": (
        "stockholdersequity",
        "commonequity",
        "commonstockequity",
        "totalstockholdersequity",
        "totalequitygrossminorityinterest",
    ),
    "total_debt": ("totaldebt",),
    "long_term_debt": ("longtermdebt", "longtermdebtandcapitalleaseobligation"),
    "current_debt": ("currentdebt", "currentdebtandcapitalleaseobligation", "shortlongtermdebt"),
    "cash_and_equivalents": (
        "cashandcashequivalents",
        "cashcashequivalentsandshortterminvestments",
        "cashandshortterminvestments",
        "cash",
    ),
    "shares_outstanding": ("ordinarysharesnumber", "shareissued"),
}

CASH_FLOW_ALIASES: dict[str, tuple[str, ...]] = {
    "operating_cash_flow": (
        "operatingcashflow",
        "cashflowfromcontinuingoperatingactivities",
        "netcashprovidedbyoperatingactivities",
    ),
    "capex": ("capitalexpenditure", "capitalexpenditures", "purchaseofppe"),
    "free_cash_flow": ("freecashflow",),
}


@dataclass(frozen=True, slots=True)
class CanonicalFacts:
    """Canonical financial inputs extracted for a single `(period_type, period_end)`."""

    period_type: PeriodType
    period_end: dt.date
    # Income statement (flow)
    revenue: float | None = None
    ebit: float | None = None
    ebitda: float | None = None
    pretax_income: float | None = None
    tax_expense: float | None = None
    interest_expense: float | None = None
    net_income: float | None = None
    # Cash flow (flow)
    operating_cash_flow: float | None = None
    capex: float | None = None
    free_cash_flow: float | None = None
    # Balance sheet (point-in-time)
    total_assets: float | None = None
    current_assets: float | None = None
    current_liabilities: float | None = None
    total_equity: float | None = None
    total_debt: float | None = None
    cash_and_equivalents: float | None = None
    shares_outstanding: float | None = None


def _pick(values: dict[str, float | None], aliases: tuple[str, ...]) -> float | None:
    for alias in aliases:
        val = values.get(alias)
        if val is not None:
            return val
    return None


def extract_period_snapshots(
    items: Sequence[LineItemLike], period_type: PeriodType
) -> dict[dt.date, CanonicalFacts]:
    """Group raw line items of `period_type` by `period_end` into sorted CanonicalFacts."""
    by_period: dict[dt.date, dict[StatementType, dict[str, float | None]]] = defaultdict(
        lambda: {
            StatementType.INCOME: {},
            StatementType.BALANCE_SHEET: {},
            StatementType.CASH_FLOW: {},
        }
    )

    for item in items:
        if item.period_type != period_type:
            continue
        cleaned = clean_float(item.value)
        key = normalize_label(item.line_item)
        bucket = by_period[item.period_end][item.statement]
        # Keep an existing non-null value if multiple providers supply the same key.
        if key not in bucket or bucket[key] is None:
            bucket[key] = cleaned

    snapshots: dict[dt.date, CanonicalFacts] = {}
    for period_end in sorted(by_period):
        inc = by_period[period_end][StatementType.INCOME]
        bs = by_period[period_end][StatementType.BALANCE_SHEET]
        cf = by_period[period_end][StatementType.CASH_FLOW]

        total_debt = _pick(bs, BALANCE_SHEET_ALIASES["total_debt"])
        if total_debt is None:
            ltd = _pick(bs, BALANCE_SHEET_ALIASES["long_term_debt"])
            cur_d = _pick(bs, BALANCE_SHEET_ALIASES["current_debt"])
            if ltd is not None or cur_d is not None:
                total_debt = (ltd or 0.0) + (cur_d or 0.0)

        ocf = _pick(cf, CASH_FLOW_ALIASES["operating_cash_flow"])
        capex = _pick(cf, CASH_FLOW_ALIASES["capex"])
        fcf = _pick(cf, CASH_FLOW_ALIASES["free_cash_flow"])
        if fcf is None and ocf is not None and capex is not None:
            fcf = ocf - abs(capex)

        shares = _pick(bs, BALANCE_SHEET_ALIASES["shares_outstanding"])
        if shares is None:
            shares = _pick(inc, INCOME_ALIASES["shares_outstanding"])

        snapshots[period_end] = CanonicalFacts(
            period_type=period_type,
            period_end=period_end,
            revenue=_pick(inc, INCOME_ALIASES["revenue"]),
            ebit=_pick(inc, INCOME_ALIASES["ebit"]),
            ebitda=_pick(inc, INCOME_ALIASES["ebitda"]),
            pretax_income=_pick(inc, INCOME_ALIASES["pretax_income"]),
            tax_expense=_pick(inc, INCOME_ALIASES["tax_expense"]),
            interest_expense=_pick(inc, INCOME_ALIASES["interest_expense"]),
            net_income=_pick(inc, INCOME_ALIASES["net_income"]),
            operating_cash_flow=ocf,
            capex=capex,
            free_cash_flow=fcf,
            total_assets=_pick(bs, BALANCE_SHEET_ALIASES["total_assets"]),
            current_assets=_pick(bs, BALANCE_SHEET_ALIASES["current_assets"]),
            current_liabilities=_pick(bs, BALANCE_SHEET_ALIASES["current_liabilities"]),
            total_equity=_pick(bs, BALANCE_SHEET_ALIASES["total_equity"]),
            total_debt=total_debt,
            cash_and_equivalents=_pick(bs, BALANCE_SHEET_ALIASES["cash_and_equivalents"]),
            shares_outstanding=shares,
        )

    return snapshots
