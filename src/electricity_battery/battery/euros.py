"""The decision backtest in euros of step 4.3 (docs/euros.md): every forecast turned into a
battery plan and settled with the actual prices, day by day.

Each forecast run of F3 gives its point forecast (`prediction`, the column its MAE scores,
so "lower MAE against more euros" compares the same numbers; calibration does not move it,
D-054). The optimiser of step 4.1 plans on it and the plan is settled with the final OMIE
price, as the baselines of step 4.2 are, which run alongside on the same days. A day where a
forecast misses a period is not planned blind: it leaves the comparison for every strategy
and is counted (test T-215).

Comparisons are paired, on the same days, with a block bootstrap: weeks of days are drawn
whole, since days in a row are alike (T-212, T-213). The report breaks the days into the
segments of D-066: those of D-056 that apply to whole days, and thirds of the money at
stake (the ceiling of each day). A segment of fewer than 30 days is shown but does not
decide.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from electricity_battery.backtest import model_tests
from electricity_battery.backtest.periods import check_lock
from electricity_battery.battery import baselines
from electricity_battery.battery.model import FOUR_HOURS, REFERENCE, TAXED, Battery
from electricity_battery.battery.optimiser import plan_days, settle

BATTERIES: dict[str, Battery] = {"reference": REFERENCE, "four_hours": FOUR_HOURS, "taxed": TAXED}
# The forecast runs of F3 compared in euros, by plan: the best recipe of each family in that
# plan (docs/backtest.md) and the two combinations of D-053 built from them.
FORECASTS = {
    "official": (
        "lear_ensemble",
        "lightgbm_from_2023",
        "mlp_lear_inputs_from_2019",
        "combination_classics",
        "combination_with_mlp",
    ),
    "fallback": (
        "lear_from_2023",
        "lightgbm_from_2019_weighted",
        "mlp_extended_from_2019",
        "combination_classics",
        "combination_with_mlp",
    ),
}
BLOCK_DAYS = 7
DRAWS = 5000
SEED = 2026
MIN_DAYS = model_tests.MIN_DAYS  # 30: a smaller segment is shown but does not decide
THIRDS = ("low stake", "middle stake", "high stake")


class EuroError(RuntimeError):
    """The euros cannot be computed with the runs at hand."""


def forecast_prices(folder: Path) -> pl.DataFrame:
    """The point forecast of a finished run: delivery_day, delivery_start, price."""
    if not (folder / "summary.json").exists():
        raise EuroError(f"{folder.name} has not finished: no summary.json")
    predictions = pl.read_parquet(folder / "predictions.parquet")
    return predictions.select("delivery_day", "delivery_start", price="prediction")


def incomplete_days(
    forecasts: Mapping[str, pl.DataFrame], actual: pl.DataFrame
) -> dict[str, list[date]]:
    """The delivery days of `actual` where each forecast misses a period or has no number,
    by forecast (empty lists when every forecast is complete)."""
    periods = actual.select("delivery_day", "delivery_start")
    out = {}
    for name, forecast in forecasts.items():
        joined = periods.join(
            forecast.select("delivery_start", "price"), on="delivery_start", how="left"
        )
        bad = joined.filter(pl.col("price").is_null() | ~pl.col("price").is_finite())
        out[name] = bad["delivery_day"].unique().sort().to_list()
    return out


@dataclass(frozen=True)
class EuroRun:
    """Euros per battery, strategy and day (`days`), the plans per period (`plans`), the
    days left out because a forecast missed them (`excluded`, by forecast) and the source
    run of each forecast (`sources`)."""

    days: pl.DataFrame
    plans: pl.DataFrame
    excluded: dict[str, list[str]]
    sources: dict[str, str]
    period: str
    use: str


def run_euros(
    table: pl.DataFrame,
    first: date,
    last: date,
    forecasts: Mapping[str, pl.DataFrame],
    plan: str = "official",
    batteries: Mapping[str, Battery] = BATTERIES,
    *,
    sources: Mapping[str, str] | None = None,
    final: bool = False,
) -> EuroRun:
    """Every forecast in `forecasts` and every baseline of step 4.2 over delivery days
    `first` to `last`, on the days where every forecast is complete, for each battery. The
    test period is refused without `final` (D-039, D-064)."""
    check_lock(first, last, final=final)
    actual = baselines.actual_prices(table, first, last)
    excluded = incomplete_days(forecasts, actual)
    left_out = sorted({d for days in excluded.values() for d in days})
    actual = actual.filter(~pl.col("delivery_day").is_in(left_out))
    if actual.is_empty():
        raise EuroError(f"no day of {first} to {last} has every forecast complete")
    prices = {
        "perfect_foresight": actual,
        "fixed_rule": baselines.fixed_rule_prices(table, actual, plan),
        "naive": baselines.recent_mean_prices(table, actual, plan, 1),
        "mean7": baselines.recent_mean_prices(table, actual, plan, 7),
    }
    periods = actual.select("delivery_day", "delivery_start", "resolution_min")
    for name, forecast in forecasts.items():
        prices[name] = periods.join(
            forecast.select("delivery_start", "price"), on="delivery_start", how="left"
        )
    day_parts, plan_parts = [], []
    for battery_name, battery in batteries.items():
        for name, forecast in prices.items():
            result = plan_days(forecast, actual, battery)
            tags = {"battery": pl.lit(battery_name), "strategy": pl.lit(name)}
            day_parts.append(result.days.with_columns(**tags))
            plan_parts.append(result.plans.with_columns(**tags))
    name, use = baselines.period_use(first, last)
    front = ["battery", "strategy"]
    return EuroRun(
        days=pl.concat(day_parts).select(*front, pl.exclude(front)),
        plans=pl.concat(plan_parts).select(*front, pl.exclude(front)),
        excluded={k: [str(d) for d in v] for k, v in excluded.items()},
        sources=dict(sources or {}),
        period=name,
        use=use,
    )


# ---------------------------------------------------------------- paired comparison


def block_bootstrap(
    values: np.ndarray, block: int = BLOCK_DAYS, draws: int = DRAWS, seed: int = SEED
) -> tuple[float, float]:
    """The 95 % interval of the mean of `values` (in day order) by a moving-block bootstrap:
    each draw strings together blocks of `block` days in a row, started at random, until it
    is as long as the series (T-213)."""
    n = len(values)
    if n == 0:
        raise EuroError("no day to compare")
    block = min(block, n)
    rng = np.random.default_rng(seed)
    per_draw = -(-n // block)
    starts = rng.integers(0, n - block + 1, size=(draws, per_draw))
    index = (starts[:, :, None] + np.arange(block)).reshape(draws, -1)[:, :n]
    means = values[index].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


@dataclass(frozen=True)
class Paired:
    first: str
    second: str
    days: int
    mean: float  # euros per day of `first` minus `second`
    low: float
    high: float

    @property
    def clear(self) -> bool:
        """The interval leaves out zero."""
        return self.low > 0 or self.high < 0


def paired(days: pl.DataFrame, first: str, second: str, battery: str = "reference") -> Paired:
    """Euros per day of strategy `first` minus `second`, on the days both have (T-212)."""
    mine = days.filter(pl.col("battery") == battery)
    a = mine.filter(pl.col("strategy") == first).select("delivery_day", a="euros")
    b = mine.filter(pl.col("strategy") == second).select("delivery_day", b="euros")
    both = a.join(b, on="delivery_day", how="inner").sort("delivery_day")
    if both.is_empty():
        raise EuroError(f"{first} and {second} have no day in common")
    diff = (both["a"] - both["b"]).to_numpy()
    low, high = block_bootstrap(diff)
    return Paired(first, second, len(diff), float(diff.mean()), low, high)


# ---------------------------------------------------------------- segments (D-066)


def day_tags(actual: pl.DataFrame, calendar: pl.DataFrame, ceiling: pl.DataFrame) -> pl.DataFrame:
    """One row per delivery day with its segments: season, working day, a price at or below
    0, spike day (D-056's rules), hourly or quarter-hour, and its third of the money at
    stake (`ceiling`: delivery_day, max_euros; thirds by rank, the extra days going to the
    upper thirds)."""
    periods = actual.select(
        "delivery_day", "delivery_start", "resolution_min", target_price="price"
    )
    tagged = model_tests.tag(periods, calendar)
    days = tagged.group_by("delivery_day").agg(
        pl.col("season").first(),
        pl.col("working").first(),
        pl.col("price_at_or_below_0").first(),
        pl.col("spike").first(),
        pl.col("resolution_min").min(),
    )
    ranked = ceiling.sort(["max_euros", "delivery_day"]).with_row_index("rank")
    n = ranked.height
    cuts = [n // 3, n - (n - n // 3) // 2]  # sizes n//3, then the rest split, larger last
    third = (
        pl.when(pl.col("rank") < cuts[0])
        .then(pl.lit(THIRDS[0]))
        .when(pl.col("rank") < cuts[1])
        .then(pl.lit(THIRDS[1]))
        .otherwise(pl.lit(THIRDS[2]))
    )
    stakes = ranked.select("delivery_day", stake=third)
    return days.join(stakes, on="delivery_day", how="left").sort("delivery_day")


def segment_filters(tags: pl.DataFrame) -> dict[str, pl.Expr]:
    """The segments of D-066 as filters of `day_tags`, every day first."""
    out: dict[str, pl.Expr] = {model_tests.ALL: pl.lit(True)}
    for name in tags.get_column("season").unique(maintain_order=True):
        out[name] = pl.col("season") == name
    out |= {
        "working days": pl.col("working"),
        "weekends and holidays": ~pl.col("working"),
        "days with a price at or below 0": pl.col("price_at_or_below_0"),
        f"spike days (top {model_tests.SPIKE_SHARE:.0%})": pl.col("spike"),
        "hourly days": pl.col("resolution_min") == 60,
        "quarter-hour days": pl.col("resolution_min") == 15,
    }
    out |= {third: pl.col("stake") == third for third in THIRDS}
    return out


def by_segment(days: pl.DataFrame, tags: pl.DataFrame, battery: str = "reference") -> pl.DataFrame:
    """Per segment and strategy: days, euros per day, capture rate and whether the segment
    decides (at least 30 days)."""
    mine = days.filter(pl.col("battery") == battery).join(tags, on="delivery_day", how="left")
    rows = []
    for segment, mask in segment_filters(tags).items():
        part = mine.filter(mask)
        summary = part.group_by("strategy", maintain_order=True).agg(
            days=pl.len(),
            euros_per_day=pl.col("euros").mean(),
            capture_rate=pl.col("euros").sum() / pl.col("max_euros").sum(),
        )
        rows.append(summary.with_columns(segment=pl.lit(segment)))
    out = pl.concat(rows).select("segment", pl.exclude("segment"))
    return out.with_columns(decides=pl.col("days") >= MIN_DAYS)


# ---------------------------------------------------------------- summaries


def summarise(days: pl.DataFrame) -> pl.DataFrame:
    """One row per battery and strategy, as the baselines of step 4.2 report them."""
    return days.group_by("battery", "strategy", maintain_order=True).agg(
        days=pl.len(),
        euros_per_day=pl.col("euros").mean(),
        capture_rate=pl.col("euros").sum() / pl.col("max_euros").sum(),
        cycles_per_day=pl.col("cycles").mean(),
        losing_days=(pl.col("euros") < -1e-6).mean(),
        worst_day=pl.col("euros").min(),
        simultaneous_periods=pl.col("simultaneous_periods").sum(),
    )


def mae_and_euros(
    plans: pl.DataFrame, days: pl.DataFrame, battery: str = "reference"
) -> pl.DataFrame:
    """Per strategy (every one with a forecast): the MAE of its forecast over the days
    compared (weighted by minutes, as F3 scores), its euros per day and capture rate, and
    the correlation over days between the daily MAE and the euros lost against the ceiling."""
    mine = plans.filter(pl.col("battery") == battery)
    minutes = pl.col("resolution_min")
    daily_mae = mine.group_by("strategy", "delivery_day").agg(
        day_mae=((pl.col("forecast_price") - pl.col("actual_price")).abs() * minutes).sum()
        / minutes.sum(),
        weight=minutes.sum(),
    )
    lost = days.filter(pl.col("battery") == battery).select(
        "strategy", "delivery_day", "euros", lost=pl.col("max_euros") - pl.col("euros")
    )
    both = daily_mae.join(lost, on=["strategy", "delivery_day"])
    out = (
        both.group_by("strategy")
        .agg(
            mae=(pl.col("day_mae") * pl.col("weight")).sum() / pl.col("weight").sum(),
            euros_per_day=pl.col("euros").mean(),
            lost_per_day=pl.col("lost").mean(),
            daily_correlation=pl.corr("day_mae", "lost"),
        )
        .filter(pl.col("strategy") != "perfect_foresight")
        .sort("mae")
    )
    return out


def rank_correlation(table: pl.DataFrame) -> float:
    """Spearman's correlation between MAE and euros per day over the strategies (negative:
    a lower MAE goes with more euros)."""
    value = table.select(pl.corr("mae", "euros_per_day", method="spearman")).item()
    return float("nan") if value is None else float(value)


def resettle(plans: pl.DataFrame, batteries: Mapping[str, Battery] = BATTERIES) -> pl.DataFrame:
    """The euros of each battery, strategy and day recomputed from the stored plans and
    their actual prices (T-211)."""
    rows = []
    for (battery, strategy, day), part in plans.sort("delivery_start").group_by(
        "battery", "strategy", "delivery_day", maintain_order=True
    ):
        euros = settle(
            part["actual_price"].to_numpy(),
            part["charge_mw"].to_numpy(),
            part["discharge_mw"].to_numpy(),
            part["resolution_min"][0] / 60,
            batteries[str(battery)],
        )
        rows.append((battery, strategy, day, euros))
    return pl.DataFrame(
        rows,
        schema={
            "battery": pl.String(),
            "strategy": pl.String(),
            "delivery_day": pl.Date(),
            "euros": pl.Float64(),
        },
        orient="row",
    )


def report(run: EuroRun, tags: pl.DataFrame) -> dict[str, object]:
    """Everything docs/euros.md shows, as one JSON-ready dictionary."""
    strategies = run.days["strategy"].unique(maintain_order=True).to_list()
    forecasts = [s for s in strategies if s not in baselines.STRATEGIES]
    pairs = [paired(run.days, f, b) for f in forecasts for b in ("naive", "fixed_rule", "mean7")]
    pairs += [paired(run.days, a, b) for i, a in enumerate(forecasts) for b in forecasts[i + 1 :]]
    pairs += [paired(run.days, a, "naive") for a in ("fixed_rule", "mean7")]
    table = mae_and_euros(run.plans, run.days)
    return {
        "period": run.period,
        "use": run.use,
        "first": str(run.days["delivery_day"].min()),
        "last": str(run.days["delivery_day"].max()),
        "days": run.days["delivery_day"].n_unique(),
        "excluded_days": run.excluded,
        "sources": run.sources,
        "strategies": summarise(run.days).to_dicts(),
        "paired": [{**pair.__dict__, "clear": pair.clear} for pair in pairs],
        "segments": by_segment(run.days, tags).to_dicts(),
        "mae_and_euros": table.to_dicts(),
        "rank_correlation": rank_correlation(table),
        "block_days": BLOCK_DAYS,
        "draws": DRAWS,
        "seed": SEED,
    }


def save(run: EuroRun, tags: pl.DataFrame, folder: Path, plan: str, data_version: str) -> Path:
    """Write a run to `folder/<period>_<plan>/`: days.parquet, plans.parquet, tags.parquet
    and summary.json (written last: the run is finished when it is there, D-065)."""
    target = folder / f"{run.period}_{plan}"
    target.mkdir(parents=True, exist_ok=True)
    run.days.write_parquet(target / "days.parquet")
    run.plans.write_parquet(target / "plans.parquet")
    tags.write_parquet(target / "tags.parquet")
    summary = {"plan": plan, "data_version": data_version, **report(run, tags)}
    text = json.dumps(summary, indent=2, default=str) + "\n"
    (target / "summary.json").write_text(text, encoding="utf-8")
    return target
