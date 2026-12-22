"""The measurements behind D-094 to D-096 (step 6.3), on validation only.

    python analysis/f6/retraining.py fit <recipe> <YYYY-MM-DD>   # one training outside the calendar
    python analysis/f6/retraining.py tables                      # the tables of docs/retraining.md

`fit` trains and tunes a member of the champion on a day of its own calendar's week, as a
warning would, and forecasts the 28 days after it (the network is slow: two at a time at most,
E-095). Its results are kept with the others (`make results-pull`), in
`decision/retraining/validation_official`. `tables` only reads. T-325 compares the document
with what it gives. DATA_DIR needs the clean and feature tables from 2019.
"""

import sys
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from electricity_battery.backtest import engine
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.compare import latest_run
from electricity_battery.backtest.periods import VALIDATION, check_lock
from electricity_battery.battery.euros import block_bootstrap
from electricity_battery.battery.optimiser import plan_days
from electricity_battery.ingest.tables import RawStore
from electricity_battery.store import data_dir

GBM, MLP, LEAR = "lightgbm_from_2023", "mlp_lear_inputs_from_2019", "lear_ensemble"
KEYS = ["delivery_day", "delivery_start", "resolution_min"]
DAYS = 28
WARNING = date(2025, 5, 10)  # the only one of validation that no tuning day covers
# 28 and 56 days after each tuning day of the calendar (every 91 days).
STARTS = [VALIDATION.first - timedelta(days=1) + timedelta(days=k)
          for k in (28, 56, 119, 147, 210, 238, 301, 329)]  # fmt: skip
Row = tuple[str, int, float, tuple[float, float], float, tuple[float, float]]


def evidence(root: Path) -> Path:
    return root / "decision" / "retraining" / "validation_official"


def fit(root: Path, name: str, start: date) -> Path:
    """Train and tune `name` on `start`, then follow its weekly calendar for 28 days."""
    recipe, data = RECIPES[name], engine.load_data(RawStore(root))
    check_lock(start, start + timedelta(days=DAYS), final=False)
    model, tuning, frames = None, None, []
    for k in range(DAYS):
        decision = start + timedelta(days=k)
        if model is None or k % 7 == 0:
            rows = engine.training_rows(data, recipe, decision, "official")
            model = recipe.fit(rows, tuning)
            tuning = dict(model.tuning)
        rows = engine.prediction_rows(data, decision, "official")
        frames.append(engine.member_day(model, rows))
    target = evidence(root) / f"{name}-{start}.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    pl.concat(frames, how="vertical_relaxed").write_parquet(target)
    return target


class Champion:
    """The champion's validation forecasts, by member, and the euros of any change to them."""

    def __init__(self, root: Path) -> None:
        self.runs = root / "backtests"
        self.parts = {name: self.run(name) for name in (LEAR, GBM, MLP)}
        self.actual = self.parts[LEAR].select(*KEYS, price="target_price")
        self.base = self.score(self.parts)

    def run(self, name: str) -> pl.DataFrame:
        folder = latest_run(self.runs, name, "official", "validation")
        return pl.read_parquet(folder / "predictions.parquet")

    def score(self, parts: dict[str, pl.DataFrame]) -> pl.DataFrame:
        """Euros and MAE of each day with the mean of `parts`, on the days all of them have."""
        mean = self.actual
        for name, part in parts.items():
            mine = part.select("delivery_start", pl.col("prediction").alias(name))
            mean = mean.join(mine, on="delivery_start", how="inner")
        mean = mean.with_columns(forecast=pl.mean_horizontal(*parts))
        euros = plan_days(mean.select(*KEYS, price="forecast"), mean.select(*KEYS, "price")).days
        error = (pl.col("forecast") - pl.col("price")).abs()
        minutes = pl.col("resolution_min")
        mae = mean.group_by("delivery_day").agg(mae=(error * minutes).sum() / minutes.sum())
        return euros.select("delivery_day", "euros").join(mae, on="delivery_day")

    def against(self, name: str, changed: dict[str, pl.DataFrame]) -> Row:
        """The champion with some members `changed`, minus the champion."""
        both = (
            self.score({**self.parts, **changed})
            .join(self.base, on="delivery_day", suffix="_now")
            .sort("delivery_day")
        )
        euros = (both["euros"] - both["euros_now"]).to_numpy()
        mae = (both["mae"] - both["mae_now"]).to_numpy()
        return (name, len(euros), float(euros.mean()), block_bootstrap(euros),
                float(mae.mean()), block_bootstrap(mae))  # fmt: skip


def training(root: Path) -> list[Row]:
    """What training on a warning, or every day, would have changed."""
    champion, folder = Champion(root), evidence(root)

    def saved(name: str, starts: Sequence[date]) -> pl.DataFrame:
        return pl.concat([pl.read_parquet(folder / f"{name}-{d}.parquet") for d in starts])

    gbm, mlp = saved(GBM, STARTS), saved(MLP, STARTS)
    return [
        champion.against("Both, on 8 dates", {GBM: gbm, MLP: mlp}),
        champion.against("Only LightGBM, on 8 dates", {GBM: gbm}),
        champion.against("Only the network, on 8 dates", {MLP: mlp}),
        champion.against(
            "Both, on the warning of 10 May 2025",
            {GBM: saved(GBM, [WARNING]), MLP: saved(MLP, [WARNING])},
        ),
        champion.against("LightGBM every day", {GBM: champion.run(f"{GBM}_refit1")}),
    ]


def _outside(relative: np.ndarray, gain: np.ndarray, high: np.ndarray, low: np.ndarray,
             first: int) -> np.ndarray:  # fmt: skip
    """The days with a warning on (D-089): the third day outside in a row and those after it."""
    out, on, run = (relative > high) | (gain < low), np.zeros(len(gain), bool), 0
    for i in range(first, len(gain)):
        run = run + 1 if out[i] else 0
        on[i] = run >= 3
    return on


def _means(ours: pl.DataFrame, simple: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """The 7-day means of D-086 for every day: relative error and gain (none for the first 6)."""

    def week(values: np.ndarray) -> np.ndarray:
        return np.concatenate([np.full(6, np.nan), np.convolve(values, np.ones(7), "valid")])

    euros = ours["euros"].to_numpy() - simple["euros"].to_numpy()
    return week(ours["mae"].to_numpy()) / week(simple["mae"].to_numpy()), week(euros) / 7


def _strategy(history: pl.DataFrame, name: str) -> pl.DataFrame:
    return history.filter(pl.col("strategy") == name).sort("delivery_day")


def switching(official: pl.DataFrame, fallback: pl.DataFrame) -> list[tuple[str, int, float]]:
    """EUR/day more than the champion with another plan on the validation days a warning was
    on. `official` and `fallback` are the two years of history of each plan (D-086)."""
    ours, simple = _strategy(official, "official"), _strategy(official, "mean7")
    relative, gain = _means(ours, simple)
    size = len(gain)
    high = np.full(size, np.nanquantile(relative, 0.975))
    low = np.full(size, np.nanquantile(gain, 0.025))
    on = _outside(relative, gain, high, low, 0)
    on = np.concatenate([[False], on[:-1]])  # a day's warning is known for the next plan
    on &= (ours["delivery_day"] <= VALIDATION.last).to_numpy()
    others = {
        "The fallback plan": _strategy(fallback, "fallback"),
        "The 7-day mean": simple,
        "The naive forecast": _strategy(official, "naive"),
    }
    return [
        (name, int(on.sum()), float((o["euros"] - ours["euros"]).to_numpy()[on].mean()))
        for name, o in others.items()
    ]


def ageing(official: pl.DataFrame, fallback: pl.DataFrame) -> list[tuple[str, int, int, int]]:
    """Limits from the first year judging the second, fixed or renewed every day with the 365
    days before (the last 28 left out): warnings of a healthy model, and days under warning
    of one replaced for the whole year by the naive forecast and by the fallback model."""
    ours, simple = _strategy(official, "official"), _strategy(official, "mean7")
    year, size = 365, ours.height
    models = {
        "healthy": ours,
        "naive": pl.concat([ours[:year], _strategy(official, "naive")[year:]]),
        "fallback": pl.concat([ours[:year], _strategy(fallback, "fallback")[year:]]),
    }
    rows = []
    for kind in ("fixed", "renewed every day"):
        found = {}
        for name, model in models.items():
            relative, gain = _means(model, simple)
            high, low = np.full(size, np.nan), np.full(size, np.nan)
            for i in range(year, size):
                a, b = (0, year) if kind == "fixed" else (max(i - 28 - year, 0), i - 28)
                high[i] = np.nanquantile(relative[a:b], 0.975)
                low[i] = np.nanquantile(gain[a:b], 0.025)
            on = _outside(relative, gain, high, low, year)
            starts = int((on[1:] & ~on[:-1]).sum())
            found[name] = starts if name == "healthy" else int(on.sum())
        rows.append((kind, found["healthy"], found["naive"], found["fallback"]))
    return rows


def signed(value: float) -> str:
    return f"{value:+.2f}".replace("-0.00", "+0.00")


def as_cells(row: Row) -> list[str]:
    name, days, euros, (low, high), mae, (mae_low, mae_high) = row
    return [name, str(days), signed(euros), f"[{low:.2f}; {high:.2f}]", signed(mae),
            f"[{mae_low:.2f}; {mae_high:.2f}]"]  # fmt: skip


def histories(root: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The two years of each plan, as the daily flow keeps them (`live/monitoring`)."""
    folder = root / "live" / "monitoring" / "reference"
    return pl.read_parquet(folder / "official.parquet"), pl.read_parquet(
        folder / "fallback.parquet"
    )


def main(args: list[str]) -> int:
    root = data_dir()
    if len(args) == 3 and args[0] == "fit":
        print(fit(root, args[1], date.fromisoformat(args[2])))
        return 0
    if args != ["tables"]:
        print(__doc__)
        return 2
    for row in training(root):
        print("| " + " | ".join(as_cells(row)) + " |")
    official, fallback = histories(root)
    for name, days, euros in switching(official, fallback):
        print(f"| {name} | {days} | {signed(euros)} |")
    for kind, *counts in ageing(official, fallback):
        print(f"| {kind} | " + " | ".join(map(str, counts)) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
