"""What the monitoring page shows (step 6.2, D-091): the means, limits and warnings saved by
the evening run, and the health of the flow, read and never computed again (test T-313).

Of the inputs only the name and whether they are unusual are given: never a value, a mean
or a distance, since most are REE's (tests T-14 and T-314). While there are too few days to
judge, the page says so; it never reads as "all fine".
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import notices
from electricity_battery.monitoring.health import health
from electricity_battery.monitoring.metrics import SUBJECTS, WINDOWS
from electricity_battery.monitoring.store import DRIFT, MEANS, MonitoringStore

# The page's name of each stored number, with the decimals it is shown and published with.
NUMBERS = {
    "relative_error": ("relative_error", 4),
    "relative_error_limit": ("relative_error_limit", 4),
    "gain": ("gain", 2),
    "gain_limit": ("gain_limit", 2),
    "held_80": ("margin_held", 4),
    "held_80_low": ("margin_low", 4),
    "held_80_high": ("margin_high", 4),
}
# What each day of `windows` holds besides its numbers.
FACTS = {"days": "days_counted", "outside": "outside", "interval": "margin"}
HEALTH = (
    "status",
    "used",
    "official_in_time",
    "official_made_at",
    "fallback_made_at",
    "morning_runs",
    "evening_runs",
    "problems",
)
# Every field of monitoring.json (T-314): nothing else can be published.
FIELDS = frozenset(
    {
        "version", "updated_at", "first_live_day", "days_needed", "last_paid_day",
        "warnings", "warning", "active", "streak", "since", "judged_days", "last_judged",
        "means", *SUBJECTS, *(f"window_{size}" for size in WINDOWS), "delivery_day",
        *(name for name, _ in NUMBERS.values()), *FACTS.values(),
        "inputs", "input", "unusual_7", "unusual_28", "health", *HEALTH,
    }
)  # fmt: skip


@dataclass(frozen=True)
class Watch:
    """The monitoring as the page shows it; empty before the first evaluated day."""

    states: list[notices.State] = field(default_factory=lambda: notices.states(pl.DataFrame()))
    means: list[dict[str, Any]] = field(default_factory=list)  # by day, plan and window
    inputs: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # of the last day
    inputs_day: date | None = None
    health: list[dict[str, Any]] = field(default_factory=list)  # oldest first
    last_paid: date | None = None  # the last delivery day with its euros

    def of(self, subject: str, size: int) -> list[dict[str, Any]]:
        return [r for r in self.means if (r["subject"], r["window"]) == (subject, size)]

    def judged(self, column: str) -> list[dict[str, Any]]:
        """The official plan's 7-day means from the first day that could be judged on;
        `column` (outside or interval) says which judgement."""
        rows = self.of(notices.PLAN, notices.WINDOW)
        first = next((i for i, r in enumerate(rows) if r[column] is not None), len(rows))
        return rows[first:]

    @property
    def latest(self) -> list[dict[str, Any]]:
        """The means of the last day measured, one row per plan and window."""
        last = max((r["delivery_day"] for r in self.means), default=None)
        return [r for r in self.means if r["delivery_day"] == last]

    @property
    def behind(self) -> bool:
        """Whether the last day paid has no measures (a failed step, or not yet run)."""
        measured = max((r["delivery_day"] for r in self.means), default=date.min)
        return self.last_paid is not None and measured < self.last_paid

    def api(self, version: str, updated: datetime | None, first: date | None) -> dict[str, Any]:
        means: dict[str, dict[str, dict[str, list[Any]]]] = {}
        for subject in SUBJECTS:
            for size in WINDOWS:
                if rows := self.of(subject, size):
                    means.setdefault(subject, {})[f"window_{size}"] = _columns(rows)
        moment = updated.astimezone(MADRID).isoformat(timespec="seconds") if updated else None
        return {
            "version": version,
            "updated_at": moment,
            "first_live_day": _iso(first),
            "last_paid_day": _iso(self.last_paid),
            "days_needed": notices.DAYS_NEEDED,
            "warnings": [
                {
                    "warning": s.key,
                    # Null, and never false, while no day could be judged.
                    "active": s.active if s.judged else None,
                    "streak": s.streak,
                    "since": _iso(s.since),
                    "judged_days": s.judged,
                    "last_judged": _iso(s.last["delivery_day"]) if s.last else None,
                }
                for s in self.states
            ],
            "means": means,
            "inputs": self.inputs | {"delivery_day": _iso(self.inputs_day)},
            "health": [
                {"delivery_day": _iso(r["delivery_day"])} | {k: r[k] for k in HEALTH}
                for r in self.health
            ],
        }


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(float(value), digits)


def _columns(rows: Sequence[dict[str, Any]]) -> dict[str, list[Any]]:
    """The days as one list per field: a third of the size of one object per day."""
    return (
        {"delivery_day": [_iso(r["delivery_day"]) for r in rows]}
        | {name: [r[column] for r in rows] for column, name in FACTS.items()}
        | {
            name: [_round(r[column], digits) for r in rows]
            for column, (name, digits) in NUMBERS.items()
        }
    )


def _inputs(signals: pl.DataFrame) -> tuple[date | None, dict[str, list[dict[str, Any]]]]:
    """Per plan, whether each input is unusual over 7 and 28 days on the last day measured
    (None: it could not be measured)."""
    if not signals.height:
        return None, {}
    last = signals["delivery_day"].max()
    assert isinstance(last, date)  # noqa: S101 (for the type checker)
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for r in signals.filter(pl.col("delivery_day") == last).iter_rows(named=True):
        row = found.setdefault(r["plan"], {}).setdefault(
            r["input"], {"input": r["input"], "unusual_7": None, "unusual_28": None}
        )
        row[f"unusual_{r['window']}"] = r["signal"]
    return last, {plan: [rows[k] for k in sorted(rows)] for plan, rows in sorted(found.items())}


def collect(live: LiveStore, first: date | None, days: Sequence[date]) -> Watch:
    """The monitoring saved for a site whose live days are `days` (sorted). A
    day of the calendar with no plan recorded is in the health table too: a lost day shows."""
    if first is None or not days:
        return Watch()
    store = MonitoringStore(live.root.parent)
    saved = store.read(MEANS, first, days[-1])
    columns = ["delivery_day", "subject", "window", *FACTS, *NUMBERS]
    rows = [{c: r.get(c) for c in columns} for r in saved.iter_rows(named=True)]
    inputs_day, inputs = _inputs(store.read(DRIFT, first, days[-1]))
    every = [first + timedelta(days=k) for k in range((days[-1] - first).days + 1)]
    return Watch(
        states=notices.states(saved),
        means=rows,
        inputs=inputs,
        inputs_day=inputs_day,
        health=health(live, every).to_dicts(),
        last_paid=max((d for d in days if live.evaluation(d) is not None), default=None),
    )
