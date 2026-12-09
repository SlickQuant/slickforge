"""The one place that reads the wall clock (WP0.4).

Everything else takes a ``Clock``. The ruff ban in ``pyproject.toml`` enforces that:
``datetime.now`` and friends are rejected outside this file, so a simulation or a replay can
step time without touching the code under test.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    """Wall time for decisions, monotonic time for latency."""

    def now(self) -> datetime:
        """An aware datetime in UTC."""
        ...

    def monotonic_ns(self) -> int:
        """Nanoseconds from an arbitrary origin, for measuring intervals only."""
        ...


class LiveClock:
    """Reads the system clock."""

    def now(self) -> datetime:
        return datetime.now(tz=UTC)

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()


class SimClock:
    """A clock the caller steps. It never reads the wall clock and never goes backwards.

    ``set`` refuses an earlier instant because the ledger, the risk checks and the target
    validity windows all assume time moves forward. A replay that needs to revisit the past
    starts a new clock.
    """

    def __init__(self, start: datetime) -> None:
        self._now = _aware(start)
        self._monotonic_ns = 0

    def now(self) -> datetime:
        return self._now

    def monotonic_ns(self) -> int:
        return self._monotonic_ns

    def set(self, when: datetime) -> None:
        when = _aware(when)
        if when < self._now:
            raise ValueError(f"{when.isoformat()} is before the clock's {self._now.isoformat()}")
        self._monotonic_ns += _nanoseconds(when - self._now)
        self._now = when

    def advance(self, **delta: float) -> None:
        """Step forward by ``timedelta`` keywords: ``advance(days=1, minutes=15)``."""
        self.set(self._now + timedelta(**delta))


def _aware(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError(f"{value.isoformat()} has no timezone")
    return value.astimezone(UTC)


def _nanoseconds(delta: timedelta) -> int:
    """Exact to the microsecond, which is all a timedelta holds. Whole seconds would drop a 250ms step."""
    return (delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1_000
