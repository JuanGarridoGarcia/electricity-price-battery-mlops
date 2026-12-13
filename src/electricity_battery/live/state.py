"""What the daily flow keeps between runs, under `DATA_DIR/live/` (D-074).

- `forecasts/<plan>/<delivery day>.parquet`: the champion's forecast of a plan, with its
  calibrated levels;
- `plans/<kind>/<delivery day>.parquet`: a battery plan, kind official, fallback or safety,
  with the moment it was made in its footer;
- `choices/<delivery day>.json`: which plan the battery used and why;
- `evaluations/<delivery day>.parquet`: the euros of every plan and baseline that day;
- `runs/<run id>.json`: the record of every run (test T-252).

Every file is written once, beside its final name and then renamed, so a reader never sees
half a file; a step that finds its file already there does nothing (test T-240).
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.ingest.tables import RawStore

# The chain of plans of D-074, best first; the battery stays idle when none is ready.
KINDS = ("official", "fallback", "safety")
IDLE = "idle"
MADE_AT = "made_at"


@dataclass(frozen=True)
class StoredPlan:
    kind: str
    delivery_day: date
    made_at: datetime
    rows: pl.DataFrame
    meta: dict[str, str]


def _write_json(target: Path, payload: Mapping[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, indent=1, sort_keys=True, default=str) + "\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


class LiveStore:
    """The files of the daily flow in `data_dir/live`."""

    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "live"

    # ------------------------------------------------------------ forecasts

    def forecast_path(self, plan: str, day: date) -> Path:
        return self.root / "forecasts" / plan / f"{day.isoformat()}.parquet"

    def save_forecast(
        self, plan: str, day: date, rows: pl.DataFrame, meta: Mapping[str, str]
    ) -> Path:
        path = self.forecast_path(plan, day)
        RawStore.write_safely(rows, path, metadata=dict(meta))
        return path

    def forecast(self, plan: str, day: date) -> pl.DataFrame | None:
        path = self.forecast_path(plan, day)
        return pl.read_parquet(path) if path.exists() else None

    def forecasts(self, plan: str) -> pl.DataFrame:
        """Every stored forecast of `plan` (the history of the calibration, D-054)."""
        folder = self.root / "forecasts" / plan
        files = sorted(folder.glob("*.parquet")) if folder.is_dir() else []
        if not files:
            return pl.DataFrame()
        return pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed")

    # ------------------------------------------------------------ plans

    def plan_path(self, kind: str, day: date) -> Path:
        if kind not in KINDS:
            raise ValueError(f"unknown kind of plan {kind!r}; the kinds are {KINDS}")
        return self.root / "plans" / kind / f"{day.isoformat()}.parquet"

    def save_plan(
        self, kind: str, day: date, rows: pl.DataFrame, made_at: datetime, meta: Mapping[str, str]
    ) -> Path:
        path = self.plan_path(kind, day)
        footer = {**meta, MADE_AT: made_at.astimezone(UTC).isoformat()}
        RawStore.write_safely(rows, path, metadata=footer)
        return path

    def plan(self, kind: str, day: date) -> StoredPlan | None:
        path = self.plan_path(kind, day)
        if not path.exists():
            return None
        meta = pl.read_parquet_metadata(path)
        return StoredPlan(
            kind, day, datetime.fromisoformat(meta[MADE_AT]), pl.read_parquet(path), meta
        )

    # ------------------------------------------------------------ choices

    def choice_path(self, day: date) -> Path:
        return self.root / "choices" / f"{day.isoformat()}.json"

    def save_choice(self, day: date, choice: Mapping[str, Any]) -> None:
        _write_json(self.choice_path(day), choice)

    def choice(self, day: date) -> dict[str, Any] | None:
        path = self.choice_path(day)
        found: dict[str, Any] | None = json.loads(path.read_text()) if path.exists() else None
        return found

    # ------------------------------------------------------------ evaluations

    def evaluation_path(self, day: date) -> Path:
        return self.root / "evaluations" / f"{day.isoformat()}.parquet"

    def save_evaluation(self, day: date, rows: pl.DataFrame, meta: Mapping[str, str]) -> None:
        RawStore.write_safely(rows, self.evaluation_path(day), metadata=dict(meta))

    def evaluation(self, day: date) -> pl.DataFrame | None:
        path = self.evaluation_path(day)
        return pl.read_parquet(path) if path.exists() else None

    # ------------------------------------------------------------ run records

    def runs_dir(self) -> Path:
        return self.root / "runs"

    def save_run(self, run_id: str, record: Mapping[str, Any]) -> Path:
        path = self.runs_dir() / f"{run_id}.json"
        _write_json(path, record)
        return path

    def runs(self) -> list[dict[str, Any]]:
        folder = self.runs_dir()
        if not folder.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]

    # ------------------------------------------------------------ alerts

    def alerts_path(self) -> Path:
        return self.root / "alerts.json"

    def open_alerts(self) -> dict[str, int]:
        """Problem key -> number of its open issue."""
        path = self.alerts_path()
        found: dict[str, int] = json.loads(path.read_text()) if path.exists() else {}
        return found

    def save_alerts(self, alerts: Mapping[str, int]) -> None:
        _write_json(self.alerts_path(), alerts)


def choose(plans: Mapping[str, StoredPlan | None], deadline: datetime) -> tuple[str, str]:
    """The plan the battery uses on a day (D-074): the first of official, fallback and
    safety that was made before the deadline; idle when none was. Returns the kind and the
    reason (test T-241, T-242)."""
    skipped = []
    for kind in KINDS:
        found = plans.get(kind)
        if found is None:
            skipped.append(f"no {kind} plan")
        elif found.made_at >= deadline:
            skipped.append(f"{kind} plan made after the deadline")
        else:
            reason = "the official plan" if kind == "official" else "; ".join(skipped)
            return kind, reason
    return IDLE, "; ".join(skipped)
