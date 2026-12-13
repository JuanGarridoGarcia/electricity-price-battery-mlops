"""Combinations of finished runs (step 3.4, D-053).

A combination is the plain mean, period by period and level by level, of the saved forecasts
of some runs: no weights, nothing to fit. Each member forecast every day only with what was
known that day (its own leak audit says so), so the mean does too. A period where a member
has no forecast has none in the combination: it is counted as missing, not scored. The mean
of ordered levels is ordered (test T-139).

The engine writes the combination as a run folder of its own (spec, day files, predictions,
summary; `engine.run_combination`), so `compare`, `track` and the documentation read it like
any other run. This module only reads the members' folders and averages their day files.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.backtest import probabilistic

METHOD = "mean of the members, period by period and level by level, equal weights"
# D-053: the classical models alone, and with the network: the network adds something if the
# second beats the first by more than noise (Diebold-Mariano, test T-142).
COMBINATIONS = ("combination_classics", "combination_with_mlp")


class CombineError(ValueError):
    """Runs that cannot be combined."""


@dataclass(frozen=True)
class Member:
    folder: Path
    spec: dict[str, Any]
    audit: dict[str, Any]

    @property
    def run_id(self) -> str:
        return self.folder.name

    @classmethod
    def read(cls, folder: Path) -> Member:
        if not (folder / "summary.json").exists():
            raise CombineError(f"{folder.name} has not finished: no summary.json")
        spec = json.loads((folder / "spec.json").read_text())
        audit = json.loads((folder / "audit.json").read_text())
        return cls(folder, spec, audit)


def check(members: list[Member]) -> None:
    """Refuse runs of different plans, periods or data, or without a passed leak audit."""
    if len(members) < 2:
        raise CombineError("a combination needs at least two runs")
    for key in ("plan", "period", "first", "last", "data_version"):
        values = {m.spec[key] for m in members}
        if len(values) > 1:
            raise CombineError(f"the runs to combine differ in {key}: {sorted(values)}")
    for m in members:
        if m.audit.get("result") != "passed":
            raise CombineError(f"{m.run_id} has no passed leak audit")


def combine_day(frames: list[pl.DataFrame], keys: Sequence[str]) -> pl.DataFrame:
    """The mean of the members' day files (`keys`: the columns that describe each period,
    kept from the first): null where a member has no forecast."""
    base = frames[0].select(*keys)
    has_quantiles = all(set(probabilistic.COLUMNS) <= set(f.columns) for f in frames)
    values = ["prediction", *(probabilistic.COLUMNS if has_quantiles else ())]
    joined = base
    for i, frame in enumerate(frames):
        joined = joined.join(
            frame.select("delivery_start", *[pl.col(c).alias(f"{c}__{i}") for c in values]),
            on="delivery_start",
            how="left",
        )
    n = len(frames)
    # A sum with a null is null: a missing member leaves the period without a forecast.
    means = [
        (pl.sum_horizontal([pl.col(f"{c}__{i}") for i in range(n)], ignore_nulls=False) / n).alias(
            c
        )
        for c in values
    ]
    out = joined.select(*keys, *means).with_columns(note=pl.lit(None, pl.String))
    return out.select(*keys, "prediction", "note", *values[1:])
