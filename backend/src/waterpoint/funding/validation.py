"""Input checks for NGeo Impact Finance.

Charity-facing summary: these checks stop impossible or missing numbers from
quietly flowing into a financing recommendation. A missing number is reported
as missing; it is never turned into zero.
"""

from __future__ import annotations

import math
from typing import Any


def finite(
    name: str,
    value: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    optional: bool = False,
) -> float | None:
    """Checks that a number is real and inside its allowed range before it is used in a financing calculation."""
    if value is None:
        if optional:
            return None
        raise ValueError(f"{name} is required")
    try:
        x = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number, got {value!r}") from exc
    if not math.isfinite(x):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    if minimum is not None and x < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {x}")
    if maximum is not None and x > maximum:
        raise ValueError(f"{name} must be at most {maximum}, got {x}")
    return x


def unit_interval(name: str, value: Any, *, optional: bool = True) -> float | None:
    """Checks that a score or share lies between 0 and 1, allowing it to be unknown."""
    return finite(name, value, minimum=0.0, maximum=1.0, optional=optional)


def whole_number(name: str, value: Any, *, minimum: int = 0, maximum: int | None = None) -> int:
    """Checks that a count or number of years is a whole number in its allowed range."""
    x = finite(name, value, minimum=minimum, maximum=maximum)
    if x != int(x):
        raise ValueError(f"{name} must be a whole number, got {value!r}")
    return int(x)
