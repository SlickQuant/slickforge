"""Scheduling against session calendars, driven by the injected clock."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, time, timedelta

import pytest

from slickforge.core.clock import SimClock
from slickforge.core.scheduler import CRYPTO_CALENDAR, Job, Scheduler


def _at(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


async def _noop() -> None:
    return None


class Recorder:
    def __init__(self) -> None:
        self.fired: list[str] = []

    def job(self, name: str, **kwargs: object) -> Job:
        async def action() -> None:
            self.fired.append(name)

        return Job(name=name, action=action, **kwargs)  # type: ignore[arg-type]


async def test_a_post_close_job_waits_for_the_close_and_runs_once() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 6, 21, 0))  # 16:00 in New York
    scheduler = Scheduler(clock, [recorder.job("daily", after_close=timedelta(minutes=15))])

    assert await scheduler.tick() == []

    clock.set(_at(2026, 3, 6, 21, 15))
    assert await scheduler.tick() == ["daily"]
    assert await scheduler.tick() == [], "a job runs once per session"


async def test_the_close_moves_an_hour_with_daylight_saving() -> None:
    def build(when: datetime) -> tuple[Recorder, Scheduler, SimClock]:
        recorder = Recorder()
        clock = SimClock(when)
        return recorder, Scheduler(clock, [recorder.job("daily", after_close=timedelta(minutes=15))]), clock

    # 2026-03-08 is the US change, so the 6th close is 21:00 UTC and the 10th is 20:00 UTC.
    _, winter, _ = build(_at(2026, 3, 6, 21, 15))
    assert await winter.tick() == ["daily"]

    _, summer, _ = build(_at(2026, 3, 10, 20, 15))
    assert await summer.tick() == ["daily"]

    _, early, _ = build(_at(2026, 3, 6, 20, 15))
    assert await early.tick() == [], "the same clock time is an hour too early in winter"


async def test_a_holiday_has_no_session() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 12, 25, 22, 0))  # Christmas, a Friday

    scheduler = Scheduler(clock, [recorder.job("daily", after_close=timedelta(minutes=15))])

    assert await scheduler.tick() == []


async def test_a_wall_clock_job_reads_the_calendar_zone() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 6, 12, 59))  # 07:59 in New York

    scheduler = Scheduler(clock, [recorder.job("preopen", at=time(8, 0))])

    assert await scheduler.tick() == []
    clock.set(_at(2026, 3, 6, 13, 0))
    assert await scheduler.tick() == ["preopen"]


async def test_crypto_runs_at_the_weekend() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 12, 5, 21, 15))  # a Saturday

    scheduler = Scheduler(clock, [recorder.job("crypto", calendar=CRYPTO_CALENDAR, at=time(21, 15))])

    assert await scheduler.tick() == ["crypto"]


async def test_every_due_job_fires_in_definition_order() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 6, 21, 30))
    scheduler = Scheduler(
        clock,
        [
            recorder.job("first", after_close=timedelta(minutes=15)),
            recorder.job("second", after_close=timedelta(minutes=20)),
        ],
    )

    assert await scheduler.tick() == ["first", "second"]
    assert recorder.fired == ["first", "second"]


async def test_run_returns_when_the_stop_event_is_already_set() -> None:
    recorder = Recorder()
    stop = asyncio.Event()
    stop.set()
    scheduler = Scheduler(
        SimClock(_at(2026, 3, 6, 21, 15)), [recorder.job("daily", after_close=timedelta(minutes=15))]
    )

    await scheduler.run(interval=0, stop=stop)

    assert recorder.fired == []


async def test_a_job_missed_by_more_than_the_grace_is_skipped() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 6, 23, 0))  # the 16:15 job, nearly seven hours late
    scheduler = Scheduler(clock, [recorder.job("daily", after_close=timedelta(minutes=15))])

    assert await scheduler.tick() == []


async def test_a_holiday_evening_does_not_run_yesterdays_job() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 12, 25, 22, 0))  # Christmas Day, after the close that never was
    scheduler = Scheduler(clock, [recorder.job("daily", after_close=timedelta(minutes=15))])

    assert await scheduler.tick() == []


async def test_an_overnight_job_fires_on_the_next_trading_day() -> None:
    recorder = Recorder()
    # Monday 9 March 2026 closes at 20:00 UTC in daylight time, so nine hours later is
    # Tuesday 01:00 in New York, with Tuesday's own close still most of a day away.
    clock = SimClock(_at(2026, 3, 10, 5, 0))
    scheduler = Scheduler(clock, [recorder.job("overnight", after_close=timedelta(hours=9))])

    assert await scheduler.tick() == ["overnight"]
    assert await scheduler.tick() == [], "the session key is Monday's, so it does not repeat"


async def test_a_wall_time_exchange_job_stays_quiet_at_the_weekend() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 12, 5, 13, 0))  # Saturday, 08:00 in New York
    scheduler = Scheduler(clock, [recorder.job("preopen", at=time(8, 0))])

    assert await scheduler.tick() == []


async def test_a_wall_time_exchange_job_stays_quiet_on_a_holiday() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 12, 25, 13, 0))  # Christmas, 08:00 in New York
    scheduler = Scheduler(clock, [recorder.job("preopen", at=time(8, 0))])

    assert await scheduler.tick() == []


async def test_a_wall_time_job_survives_midnight() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 7, 23, 59, 59))
    scheduler = Scheduler(
        clock,
        [recorder.job("tick", calendar=CRYPTO_CALENDAR, at=time(23, 59, 59, 500_000))],
    )

    assert await scheduler.tick() == [], "half a second early"

    clock.set(_at(2026, 3, 8, 0, 0) + timedelta(milliseconds=500))
    assert await scheduler.tick() == ["tick"]
    assert await scheduler.tick() == [], "yesterday's key is spent, so it does not repeat"


async def test_a_wall_time_job_is_not_run_a_day_late() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 8, 2, 0))  # two hours past last night's slot
    scheduler = Scheduler(
        clock,
        [recorder.job("tick", calendar=CRYPTO_CALENDAR, at=time(23, 59, 59, 500_000))],
    )

    assert await scheduler.tick() == []


async def test_a_post_close_job_survives_midnight() -> None:
    recorder = Recorder()
    # Friday 6 March closes at 21:00 UTC, so nine hours later is Saturday 01:00 in New York,
    # a day the exchange is shut.
    clock = SimClock(_at(2026, 3, 7, 6, 0))
    scheduler = Scheduler(clock, [recorder.job("overnight", after_close=timedelta(hours=9))])

    assert await scheduler.tick() == ["overnight"]
    assert await scheduler.tick() == [], "the session key is Friday's, so it does not repeat"


async def test_a_post_close_job_stays_quiet_before_it_is_due() -> None:
    recorder = Recorder()
    clock = SimClock(_at(2026, 3, 7, 5, 59))
    scheduler = Scheduler(clock, [recorder.job("overnight", after_close=timedelta(hours=9))])

    assert await scheduler.tick() == []


def test_the_24x7_calendar_has_no_close() -> None:
    with pytest.raises(ValueError, match="no close"):
        Job(
            name="crypto",
            action=_noop,
            calendar=CRYPTO_CALENDAR,
            after_close=timedelta(minutes=15),
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"at": time(9), "after_close": timedelta(minutes=1)},
        {"at": time(9, tzinfo=UTC)},
    ],
)
def test_a_job_needs_exactly_one_untimed_anchor(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Job(name="bad", action=_noop, **kwargs)  # type: ignore[arg-type]


def test_job_names_must_be_unique() -> None:
    first = Job(name="same", action=_noop, at=time(9))
    second = Job(name="same", action=_noop, at=time(10))
    with pytest.raises(ValueError, match="unique"):
        Scheduler(SimClock(_at(2025, 1, 6)), [first, second])
