"""The test year of step 4.5 for the public page (D-080): the euros of every day of the
test period (December 2025 to November 2026) for the champion and the base strategies.

The test period was used once, to measure the champion chosen on validation (D-069). The
file kept in the repository holds only euros per day and strategy of the reference
battery, rounded to the cent: no price, nothing of REE or OMIE (test T-14, T-276). It is
made once from the saved results with `electricity-battery site test-year`.
"""

import json
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any

import polars as pl

CHAMPION = "combination_with_mlp"  # D-069
STRATEGIES = (CHAMPION, "mean7", "fixed_rule", "naive", "perfect_foresight")
BATTERY = "reference"
SOURCE = "decision/final/test_official (step 4.5, D-069)"
FILE = "test_year.json"


class TestYearError(ValueError):
    """The test year's results are not what the page expects."""


def extract(days: pl.DataFrame) -> dict[str, Any]:
    """The page's test year from the `days.parquet` of the final run of step 4.5."""
    rows = days.filter(
        (pl.col("battery") == BATTERY) & pl.col("strategy").is_in(list(STRATEGIES))
    ).select("delivery_day", "strategy", "euros")
    found = set(rows["strategy"].unique().to_list())
    if found != set(STRATEGIES):
        raise TestYearError(f"the test year lacks {sorted(set(STRATEGIES) - found)}")
    wide = rows.pivot(on="strategy", index="delivery_day", values="euros").sort("delivery_day")
    if wide.select(pl.any_horizontal(pl.all().is_null()).any()).item():
        raise TestYearError("some days of the test year lack a strategy")
    return {
        "source": SOURCE,
        "battery": BATTERY,
        "champion": CHAMPION,
        "first": wide["delivery_day"][0].isoformat(),
        "last": wide["delivery_day"][-1].isoformat(),
        "strategies": list(STRATEGIES),
        "days": [
            {"delivery_day": row["delivery_day"].isoformat()}
            | {s: round(float(row[s]), 2) for s in STRATEGIES}
            for row in wide.iter_rows(named=True)
        ],
    }


def write(days_parquet: Path, target: Path) -> dict[str, Any]:
    """Write the test year compactly, one day per line (about 30 KB)."""
    made = extract(pl.read_parquet(days_parquet))
    head = {k: v for k, v in made.items() if k != "days"}
    lines = [json.dumps(d, sort_keys=True, separators=(",", ":")) for d in made["days"]]
    text = json.dumps(head, sort_keys=True)[:-1] + ', "days": [\n' + ",\n".join(lines) + "\n]}\n"
    target.write_text(text)
    return made


def load() -> dict[str, Any]:
    """The test year kept in the package."""
    text = resources.files("electricity_battery.public").joinpath(FILE).read_text()
    found: dict[str, Any] = json.loads(text)
    return found


def summary(test_year: dict[str, Any]) -> dict[str, Any]:
    """Euros per day of each strategy, the champion's share of the maximum and its gain
    over the 7-day mean (the numbers of docs/promotion.md)."""
    days = test_year["days"]
    mean = {s: sum(d[s] for d in days) / len(days) for s in test_year["strategies"]}
    best = mean["perfect_foresight"]
    return {
        "days": len(days),
        "first": date.fromisoformat(test_year["first"]).isoformat(),
        "last": date.fromisoformat(test_year["last"]).isoformat(),
        "euros_per_day": {s: round(v, 2) for s, v in mean.items()},
        "capture_rate": round(mean[CHAMPION] / best, 4) if best else None,
        "gain_over_mean7": round(mean[CHAMPION] - mean["mean7"], 2),
    }
