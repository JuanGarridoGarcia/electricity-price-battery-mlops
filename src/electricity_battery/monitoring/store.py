"""Where the monitoring keeps its results: `DATA_DIR/live/monitoring/`, inside the area the
daily flow already copies to the bucket (step 6.1).

- `metrics/<delivery day>.parquet`: the scores of that day (`metrics.day_metrics`);
- `means/<delivery day>.parquet`: its means over 7 and 28 days, judged (`metrics.judge`);
- `drift/<delivery day>.parquet`: the drift of each input (`drift.signals`);
- `reference/<plan>.parquet` and `limits/<plan>.json`: the champion's own history and the
  limits taken from it (`limits`).

A day's files are written once (the daily flow never writes a file twice, T-240)."""

import json
import uuid
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.ingest.tables import RawStore

METRICS, MEANS, DRIFT = "metrics", "means", "drift"
KINDS = (METRICS, MEANS, DRIFT)


class MonitoringStore:
    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "live" / "monitoring"

    def path(self, kind: str, day: date) -> Path:
        if kind not in KINDS:
            raise ValueError(f"unknown kind of result {kind!r}; the kinds are {KINDS}")
        return self.root / kind / f"{day.isoformat()}.parquet"

    def has(self, kind: str, day: date) -> bool:
        return self.path(kind, day).exists()

    def save(self, kind: str, day: date, rows: pl.DataFrame) -> None:
        RawStore.write_safely(rows, self.path(kind, day), metadata={})

    def read(self, kind: str, first: date, last: date) -> pl.DataFrame:
        """The rows of `kind` of the days `first` to `last` that have them (maybe none)."""
        folder = self.root / kind
        files = sorted(folder.glob("*.parquet")) if folder.is_dir() else []
        found = [p for p in files if first <= date.fromisoformat(p.stem) <= last]
        if not found:
            return pl.DataFrame()
        # A column added later (D-090) is empty in the days saved before it.
        return pl.concat([pl.read_parquet(p) for p in found], how="diagonal")

    # ------------------------------------------------------------ what is normal

    def save_reference(self, plan: str, rows: pl.DataFrame, limits: Mapping[str, Any]) -> None:
        RawStore.write_safely(rows, self.root / "reference" / f"{plan}.parquet", metadata={})
        target = self.root / "limits" / f"{plan}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        temporary.write_text(json.dumps(limits, indent=1, sort_keys=True) + "\n")
        temporary.replace(target)

    def limits(self, plan: str) -> dict[str, Any] | None:
        path = self.root / "limits" / f"{plan}.json"
        found: dict[str, Any] | None = json.loads(path.read_text()) if path.exists() else None
        return found
