"""The flow's clock: injected, so the tests can run a whole day without waiting."""

import time
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """The current time, in UTC."""
        ...

    def sleep(self, seconds: float) -> None:
        """Wait `seconds`."""
        ...


class SystemClock:
    """The real clock."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


def wait_until(clock: Clock, moment: datetime) -> None:
    """Sleep until `moment` (no time passes when it is already past)."""
    left = (moment - clock.now()).total_seconds()
    if left > 0:
        clock.sleep(left)


class ReplayClock:
    """A clock that starts at a given moment and never waits: a past day replayed, or a
    test. Waits move it on at once; the real time spent working is added."""

    def __init__(self, start: datetime) -> None:
        if start.tzinfo is None:
            raise ValueError(f"{start} has no time zone")
        self._start = start.astimezone(UTC)
        self._origin = time.monotonic()
        self._slept = 0.0

    def now(self) -> datetime:
        return self._start + timedelta(seconds=time.monotonic() - self._origin + self._slept)

    def sleep(self, seconds: float) -> None:
        self._slept += max(0.0, seconds)
