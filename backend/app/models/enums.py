from enum import StrEnum

from sqlalchemy import Enum


class Exchange(StrEnum):
    NSE = "NSE"
    BSE = "BSE"


class StatementType(StrEnum):
    INCOME = "income"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"


class PeriodType(StrEnum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"
    TTM = "ttm"


class CorporateActionType(StrEnum):
    SPLIT = "split"
    DIVIDEND = "dividend"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"  # some listings failed
    FAILED = "failed"  # every listing failed


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Store an enum as its string value in a VARCHAR with a CHECK constraint.

    Portable across SQLite and PostgreSQL, and adding a value later is a simple migration.
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )
