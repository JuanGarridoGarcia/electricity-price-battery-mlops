"""The steps of the evening run that watch the system (step 6.1), and the check that every
live day has been watched (tests T-305 and T-316)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import drift, limits
from electricity_battery.monitoring.health import NO_RUN, health
from electricity_battery.monitoring.metrics import (
    MODELS,
    SUBJECTS,
    WINDOWS,
    MonitoringError,
    as_table,
    day_metrics,
    judge,
    window,
)
from electricity_battery.monitoring.store import DRIFT, KINDS, MEANS, METRICS, MonitoringStore


def save_metrics(
    data_dir: Path,
    table: pl.DataFrame,
    days: Iterable[date],
    recipes: Mapping[str, str | None],
) -> str:
    """The scores of each of `days` that has none yet, and its means over 7 and 28 days
    judged with the limits of the champion of each plan (`recipes`: plan -> recipe spec).
    The plan used is judged with the official plan's limits."""
    live, store = LiveStore(data_dir), MonitoringStore(data_dir)
    done, pending = [], []
    normal: dict[str, tuple[Mapping[str, Any] | None, str]] = {}
    for day in sorted(days):
        if store.has(METRICS, day) and store.has(MEANS, day):
            continue
        rows = day_metrics(live, table, day)
        if rows is None:
            pending.append(day.isoformat())
            continue
        if not normal:
            normal = {p: limits.ensure(data_dir, table, p, recipes.get(p)) for p in MODELS}
        store.save(METRICS, day, rows)
        daily = store.read(METRICS, day - timedelta(days=max(WINDOWS) - 1), day)
        judged = [
            judge(
                window(daily, subject, day, size),
                *normal[subject if subject in MODELS else "official"],
            )
            for subject in SUBJECTS
            for size in WINDOWS
        ]
        store.save(MEANS, day, as_table(judged))
        done.append(day.isoformat())
    missing = [f"{plan}: {why}" for plan, (_, why) in normal.items() if why]
    return "; ".join(
        [f"metrics of {', '.join(done) or 'nothing new'}"]
        + ([f"pending {', '.join(pending)}"] if pending else [])
        + missing
    )


def save_drift(
    data_dir: Path,
    features: pl.DataFrame,
    days: Iterable[date],
    schemas: Mapping[str, Mapping[str, str] | None],
) -> str:
    """The drift of the champion's inputs on each of `days` that has none yet (`schemas`:
    plan -> the champion's signature, None without a champion)."""
    store = MonitoringStore(data_dir)
    todo = [d for d in sorted(days) if not store.has(DRIFT, d)]
    there = {plan: schema for plan, schema in schemas.items() if schema is not None}
    if not todo or not there:
        return "skipped: nothing new" if there else "skipped: no champion"
    found = pl.concat(
        [
            drift.signals(features.filter(pl.col("plan") == plan), plan, schema, todo)
            for plan, schema in there.items()
        ]
    )
    for day in todo:
        store.save(DRIFT, day, found.filter(pl.col("delivery_day") == day))
    measured = found["signal"].drop_nulls()
    return (
        f"drift of {', '.join(d.isoformat() for d in todo)}: {int(measured.sum())} signals of "
        f"{len(measured)} measured, {len(found) - len(measured)} not measurable"
    )


def _lacking(store: MonitoringStore, days: Iterable[date]) -> list[str]:
    return [f"{day}: no {kind}" for day in days for kind in KINDS if not store.has(kind, day)]


def confirm(data_dir: Path, days: Iterable[date]) -> str:
    """The evening's own check that nothing is missing from the evaluated days (T-316): it
    says only which days and kinds, never a value, and fails when one is missing. A day
    whose eve had no run is a fact of the flow, not something left to watch."""
    wanted = sorted(days)
    lacking = _lacking(MonitoringStore(data_dir), wanted)
    if lacking:
        raise MonitoringError(f"live days not watched: {'; '.join(lacking)}")
    if not wanted:
        return "skipped: no live day evaluated yet"
    return f"every evaluated day from {wanted[0]} to {wanted[-1]} is watched ({len(wanted)})"


@dataclass(frozen=True)
class Watched:
    days: list[date]  # the evaluated live days asked about
    lacking: list[str]  # what is missing, one line each

    @property
    def accepted(self) -> bool:
        return bool(self.days) and not self.lacking


def check(data_dir: Path, days: Iterable[date]) -> Watched:
    """Whether every evaluated day of `days` has its scores, its means, its drift and the
    record of its run (test T-305)."""
    live, store = LiveStore(data_dir), MonitoringStore(data_dir)
    evaluated = [d for d in days if live.evaluation(d) is not None]
    lacking = _lacking(store, evaluated)
    status = health(live, evaluated)
    lacking += [
        f"{day}: no run recorded"
        for day in status.filter(pl.col("status") == NO_RUN)["delivery_day"]
    ]
    return Watched(evaluated, sorted(lacking))
