"""The health of the flow (step 6.1): one row per delivery day with what the run records,
the plans and the choices say. It measures nothing new (test T-303)."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live import slots
from electricity_battery.live.state import LiveStore

OK, PROBLEMS, NO_RUN = "ok", "problems", "no run"
SCHEMA: dict[str, Any] = {
    "delivery_day": pl.Date,
    "status": pl.String,
    "used": pl.String,
    "official_in_time": pl.Boolean,
    "official_made_at": pl.String,
    "fallback_made_at": pl.String,
    "morning_runs": pl.Int64,
    "evening_runs": pl.Int64,
    "download_minutes": pl.Float64,
    "compute_minutes": pl.Float64,
    "problems": pl.String,
}


def health(live: LiveStore, days: Iterable[date]) -> pl.DataFrame:
    """A row per delivery day of `days`: the morning and evening runs of the day before, when
    its plans were made (Madrid), the plan used and the problems. A day whose eve had no
    run says so."""
    by_day: dict[str, list[dict[str, Any]]] = {}
    for record in live.runs():
        if day_of := record.get("decision_day"):
            by_day.setdefault(day_of, []).append(record)
    rows = []
    for day in days:
        runs = by_day.get((day - timedelta(days=1)).isoformat(), [])
        made = {kind: live.plan(kind, day) for kind in ("official", "fallback")}
        official = made["official"]
        problems = sorted({key for r in runs for key in r.get("problems", {})})
        rows.append(
            {
                "delivery_day": day,
                "status": NO_RUN if not runs else PROBLEMS if problems else OK,
                "used": (live.choice(day) or {}).get("used"),
                "official_in_time": official is not None and official.made_at < slots.deadline(day),
                **{
                    f"{kind}_made_at": _clock(plan.made_at) if plan is not None else None
                    for kind, plan in made.items()
                },
                "morning_runs": sum(r.get("slot") == slots.MORNING for r in runs),
                "evening_runs": sum(r.get("slot") == slots.EVENING for r in runs),
                "download_minutes": _minutes(runs, "download_seconds"),
                "compute_minutes": _minutes(runs, "compute_seconds"),
                "problems": ", ".join(problems),
            }
        )
    return pl.DataFrame(rows, schema=SCHEMA)


def _clock(moment: datetime) -> str:
    return moment.astimezone(MADRID).strftime("%H:%M")


def _minutes(runs: list[dict[str, Any]], key: str) -> float | None:
    """The runs' time under `key`, in minutes; None when no record has it (the records of
    before D-084 do not split the downloads)."""
    found = [float(r[key]) for r in runs if r.get(key) is not None]
    return round(sum(found) / 60, 1) if found else None
