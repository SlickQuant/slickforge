"""What runs when (WP0.4).

A job names a session calendar and either a local wall time or an offset from the close.
The due check runs on the injected ``Clock``, so a test can step a week in milliseconds and
a replay fires exactly what the live process would have fired. ``exchange_calendars``
supplies holidays and early closes. Crypto uses ``24x7``, which has neither.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from slickforge.core.clock import Clock

CRYPTO_CALENDAR = "24x7"


@dataclass(frozen=True, slots=True)
class Job:
    """One scheduled action. ``at`` is a wall time in the calendar's zone, not a UTC time."""

    name: str
    action: Callable[[], Awaitable[None]]
    calendar: str = "XNYS"
    at: time | None = None
    after_close: timedelta | None = None

    def __post_init__(self) -> None:
        if (self.at is None) == (self.after_close is None):
            raise ValueError(f"{self.name}: set exactly one of at and after_close")
        if self.at is not None and self.at.tzinfo is not None:
            raise ValueError(f"{self.name}: at is a wall time in the calendar's zone, so drop the tz")
        if self.after_close is not None and self.calendar == CRYPTO_CALENDAR:
            raise ValueError(f"{self.name}: {CRYPTO_CALENDAR} has no close; use at=")


class Scheduler:
    """``late_grace`` is how late a due job may still run. A run later than that counts as missed
    while nothing was polling. The scheduler skips it and never back-fills.
    """

    def __init__(
        self,
        clock: Clock,
        jobs: Sequence[Job],
        *,
        late_grace: timedelta = timedelta(hours=1),
    ) -> None:
        names = [job.name for job in jobs]
        if len(set(names)) != len(names):
            raise ValueError("job names must be unique; they key the once-per-session dedup")
        self._clock = clock
        self._jobs = tuple(jobs)
        self._late_grace = late_grace
        self._fired: set[tuple[str, date]] = set()
        self._calendars: dict[str, Any] = {}

    async def tick(self) -> list[str]:
        """Run every job whose time has come and has not run this session."""
        now = self._clock.now()
        fired: list[str] = []
        for job in self._jobs:
            if self._due(job, now):
                await job.action()
                fired.append(job.name)
        return fired

    async def run(self, *, interval: float = 1.0, stop: asyncio.Event | None = None) -> None:
        while stop is None or not stop.is_set():
            await self.tick()
            await asyncio.sleep(interval)

    def _due(self, job: Job, now: datetime) -> bool:
        when, day = self._scheduled(job, now)
        if when is None or when > now:
            return False
        if now - when > self._late_grace:
            return False  # missed while nothing was polling, and running it this late is worse than skipping
        key = (job.name, day)
        if key in self._fired:
            return False
        # Keep a week of keys so a long-lived process does not grow without bound.
        self._fired = {k for k in self._fired if (day - k[1]).days <= 7}
        self._fired.add(key)
        return True

    def _scheduled(self, job: Job, now: datetime) -> tuple[datetime | None, date]:
        zone = self._zone(job.calendar)
        day = now.astimezone(zone).date()
        if job.after_close is not None:
            return self._after_close(job, now, day)
        if job.at is not None:
            return self._at(job, now, day, zone)
        return None, day  # Job refuses this, so the branch only keeps the type checker happy

    def _at(self, job: Job, now: datetime, day: date, zone: tzinfo) -> tuple[datetime | None, date]:
        """Today's wall time, or yesterday's while it is still within the grace.

        Today only counts when it is a session, so an exchange job stays quiet at the
        weekend. A job at 23:59:59.5 polled at 23:59:59 and then at 00:00:00.5 belongs to
        the earlier day, and the dedup key stays that day, so the second tick does not run
        it again.
        """
        if job.at is None:  # _scheduled only calls this when it is set
            return None, day
        if self._is_session(job.calendar, day):
            when = datetime.combine(day, job.at, tzinfo=zone)
            if when <= now:
                return when, day
        yesterday = day - timedelta(days=1)
        if not self._is_session(job.calendar, yesterday):
            return None, day
        previous = datetime.combine(yesterday, job.at, tzinfo=zone)
        if now - previous <= self._late_grace:
            return previous, yesterday
        return None, day

    def _after_close(self, job: Job, now: datetime, day: date) -> tuple[datetime | None, date]:
        """The newest session whose close plus the offset has arrived.

        Friday's close plus nine hours lands early on Saturday, which is not a session, so the
        job belongs to Friday. The search stops at the newest session that is due, which keeps
        a restart from re-running jobs missed days ago.
        """
        if job.after_close is None:  # _scheduled only calls this when it is set
            return None, day
        lookback = int(job.after_close.total_seconds() // 86_400) + 1
        for step in range(lookback + 1):
            session = day - timedelta(days=step)
            if not self._is_session(job.calendar, session):
                continue
            close = self._calendar(job.calendar).session_close(session.isoformat()).to_pydatetime()
            when = close + job.after_close
            if when <= now:
                return when, session
            # Today can be a session whose own close is still ahead, as at 01:00 on a Tuesday
            # when Monday night's job is due. Keep looking back until a due session turns up.
        return None, day

    def _zone(self, calendar: str) -> tzinfo:
        if calendar == CRYPTO_CALENDAR:
            return UTC
        return self._calendar(calendar).tz  # type: ignore[no-any-return]

    def _is_session(self, calendar: str, day: date) -> bool:
        if calendar == CRYPTO_CALENDAR:
            return True
        return bool(self._calendar(calendar).is_session(day.isoformat()))

    def _calendar(self, name: str) -> Any:
        if name not in self._calendars:
            try:
                import exchange_calendars
            except ModuleNotFoundError as exc:  # pragma: no cover - install problem
                raise RuntimeError(
                    "exchange_calendars is needed for exchange sessions; install the sim extra"
                ) from exc
            self._calendars[name] = exchange_calendars.get_calendar(name)
        return self._calendars[name]
