"""The clock: the live one, and one a test can step."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from slickforge.core.clock import LiveClock, SimClock

START = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)


def test_the_live_clock_is_aware_and_in_utc() -> None:
    now = LiveClock().now()

    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)


def test_the_live_clock_monotonic_time_does_not_go_backwards() -> None:
    clock = LiveClock()

    first = clock.monotonic_ns()

    assert clock.monotonic_ns() >= first


def test_a_simulated_clock_starts_where_it_is_told() -> None:
    clock = SimClock(START)

    assert clock.now() == START
    assert clock.monotonic_ns() == 0


def test_stepping_forward_moves_both_times() -> None:
    clock = SimClock(START)

    clock.advance(days=1, minutes=15)

    assert clock.now() == START + timedelta(days=1, minutes=15)
    assert clock.monotonic_ns() == (86_400 + 900) * 1_000_000_000


def test_a_fraction_of_a_second_is_kept() -> None:
    clock = SimClock(START)

    for _ in range(4):
        clock.advance(milliseconds=250)

    assert clock.monotonic_ns() == 1_000_000_000


def test_time_never_goes_backwards() -> None:
    clock = SimClock(START)

    with pytest.raises(ValueError, match="before the clock"):
        clock.set(START - timedelta(seconds=1))


def test_a_naive_instant_is_refused() -> None:
    with pytest.raises(ValueError, match="no timezone"):
        SimClock(datetime.fromisoformat("2026-12-01T21:15:00"))
    with pytest.raises(ValueError, match="no timezone"):
        SimClock(START).set(datetime.fromisoformat("2026-12-02T00:00:00"))


def test_a_local_instant_is_stored_in_utc() -> None:
    clock = SimClock(datetime(2026, 12, 1, 16, 15, tzinfo=ZoneInfo("America/New_York")))

    assert clock.now() == START
