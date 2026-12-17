import math
from typing import SupportsFloat, SupportsInt

# Default reason for a value the provider did not report (e.g. a NaN cell in a statement).
NOT_REPORTED = "not_reported"


def clean_float(value: SupportsFloat | None) -> float | None:
    """A float, or None for missing input (None or NaN). Never turns missing into zero."""
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def clean_int(value: SupportsInt | SupportsFloat | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return int(value)  # type: ignore[arg-type]
