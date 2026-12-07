"""Comparing a query column with the value inside a signed body.

The column is a copy for queries; the body is what was signed. A comparison has to accept
two spellings of the same value, because jsonb and Python disagree on 1e23, and a timestamp
arrives as a datetime on one side and an ISO string on the other.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from slickforge.core.schemas.types import to_utc


def same_json(left: Any, right: Any) -> bool:
    """Equality as RFC 8785 sees it: every number is a double, and true is not 1."""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return _double(left) == _double(right)
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(same_json(left[key], right[key]) for key in left)
    if isinstance(left, list | tuple) and isinstance(right, list | tuple):
        return len(left) == len(right) and all(map(same_json, left, right))
    return bool(left == right)


def same_instant(left: Any, right: Any) -> bool:
    """Whether two timestamps name the same moment, whatever their representation."""
    try:
        return instant(left) == instant(right)
    except (TypeError, ValueError):
        return False


def instant(value: Any) -> datetime:
    if isinstance(value, datetime):
        return to_utc(value)
    if isinstance(value, str):
        return to_utc(datetime.fromisoformat(value))
    raise TypeError(f"{type(value).__name__} is not a timestamp")


def _double(value: float) -> float:
    try:
        return float(value)
    except OverflowError:  # an integer past the largest double, which no body can hold
        return math.nan
