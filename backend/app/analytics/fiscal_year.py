"""Indian fiscal year (April–March) helpers.

Convention:
- The fiscal year ending 31 March 2025 is FY2025 (fiscal_year = 2025).
- Q1: Apr–Jun, Q2: Jul–Sep, Q3: Oct–Dec, Q4: Jan–Mar.
"""

import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True, order=True, slots=True)
class FiscalPeriod:
    """An Indian fiscal year and quarter (1..4)."""

    year: int
    quarter: int

    def __post_init__(self) -> None:
        if not 1 <= self.quarter <= 4:
            raise ValueError(f"Fiscal quarter must be between 1 and 4, got {self.quarter}")

    def next_quarter(self) -> "FiscalPeriod":
        if self.quarter == 4:
            return FiscalPeriod(self.year + 1, 1)
        return FiscalPeriod(self.year, self.quarter + 1)

    def prev_quarter(self) -> "FiscalPeriod":
        if self.quarter == 1:
            return FiscalPeriod(self.year - 1, 4)
        return FiscalPeriod(self.year, self.quarter - 1)

    def format_fy(self) -> str:
        return format_fy(self.year)

    def format_fq(self) -> str:
        return format_fq(self.year, self.quarter)


def fiscal_year(period_end: dt.date) -> int:
    """Return the Indian fiscal year containing `period_end` (e.g. 2025-03-31 -> 2025)."""
    return period_end.year + 1 if period_end.month >= 4 else period_end.year


def fiscal_quarter(period_end: dt.date) -> int:
    """Return the Indian fiscal quarter (1..4) containing `period_end`."""
    return ((period_end.month - 4) % 12) // 3 + 1


def fiscal_period(period_end: dt.date) -> FiscalPeriod:
    """Return `(fiscal_year, fiscal_quarter)` for `period_end`."""
    return FiscalPeriod(fiscal_year(period_end), fiscal_quarter(period_end))


def format_fy(year: int) -> str:
    return f"FY{year}"


def format_fq(year: int, quarter: int) -> str:
    if not 1 <= quarter <= 4:
        raise ValueError(f"Fiscal quarter must be between 1 and 4, got {quarter}")
    return f"Q{quarter} FY{year}"
