"""The backtest periods (D-039), counted by delivery day: the day whose prices are forecast.
The decision is taken on the day before.

| Period | Delivery days | Use |
|---|---|---|
| diagnostic | 1 Jan 2020 to 30 Nov 2024 | other regimes; never to choose |
| validation | 1 Dec 2024 to 30 Nov 2025 | choose windows, settings and recipes (D-013) |
| test | 1 Dec 2025 to 30 Nov 2026 | once, at the end, with everything chosen; locked |

From 1 December 2026 on, days belong to the live period (F5, F6), not to a new test.
"""

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Period:
    name: str
    first: date  # first delivery day
    last: date  # last delivery day
    use: str

    def days(self) -> list[date]:
        return [self.first + timedelta(days=i) for i in range((self.last - self.first).days + 1)]


DIAGNOSTIC = Period(
    "diagnostic", date(2020, 1, 1), date(2024, 11, 30), "diagnostic only, never to choose"
)
VALIDATION = Period("validation", date(2024, 12, 1), date(2025, 11, 30), "to choose")
TEST = Period("test", date(2025, 12, 1), date(2026, 11, 30), "once, at the end (locked)")
PERIODS = {p.name: p for p in (DIAGNOSTIC, VALIDATION, TEST)}
LIVE_FROM = date(2026, 12, 1)


class LockedPeriodError(RuntimeError):
    """A run asked for days of the test period without `final` (D-039)."""


def touches_test(first: date, last: date) -> bool:
    """Whether delivery days `first` to `last` include any day of the test period."""
    return first <= TEST.last and last >= TEST.first


def check_lock(first: date, last: date, *, final: bool) -> None:
    """Refuse a range that touches the test period unless the run is the final one."""
    if touches_test(first, last) and not final:
        raise LockedPeriodError(
            f"delivery days {first} to {last} touch the test period ({TEST.first} to "
            f"{TEST.last}), which is used once, at the end, with everything chosen (D-039). "
            "Run with --final only for that run."
        )
