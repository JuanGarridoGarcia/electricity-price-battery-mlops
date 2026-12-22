"""What is normal (D-086): the champion's own two years of history, scored like a live day.

The history is the calibration history of the daily flow (`daily seed`): the forecasts of
the champion's recipe for every day of validation and of the test year, each made with what
was known then. For each length of window, the limits are the 97.5 % quantile of its
relative error and the 2.5 % quantile of its gain over every full window of the history,
and both quantiles of how often its 80 % interval, calibrated each day as in the daily flow,
held the price (D-090).

They belong to a recipe: when another recipe becomes the champion they are out of date and
nothing is judged with them until its own history is there (test T-297).

This is the one place outside the final run of step 4.5 that reads the test year. That year
was used once, on 11 December 2026, with everything chosen (D-069); here it only says how
much a healthy champion's scores move, and nothing is chosen with it.
"""

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from electricity_battery.backtest import calibrate, probabilistic
from electricity_battery.battery.baselines import run_baselines
from electricity_battery.battery.optimiser import plan_days
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring.metrics import (
    BACKTEST,
    BENCHMARK,
    SCHEMA,
    WINDOWS,
    MonitoringError,
    as_forecast,
    scores,
)
from electricity_battery.monitoring.store import MonitoringStore

TAIL = 0.025
MIN_DAYS = 365  # a full year at least: every season
SEEDED = "seeded_from"  # the footer `daily seed` writes in a past forecast


def history_days(live: LiveStore, plan: str, recipe: str) -> list[date]:
    """The days whose stored forecast is a backtest one of `recipe` for `plan`."""
    folder = live.root / "forecasts" / plan
    days = []
    for path in sorted(folder.glob("*.parquet")) if folder.is_dir() else []:
        origin = pl.read_parquet_metadata(path).get(SEEDED, "")
        if origin.startswith(f"{recipe}-{plan}-"):
            days.append(date.fromisoformat(path.stem))
    return days


def calibrated_history(forecast: pl.DataFrame, actual: pl.DataFrame, window: int) -> pl.DataFrame:
    """The history with its levels calibrated each day on the `window` days before it, as
    the daily flow does (D-054): the history keeps the raw ones. The first days, with too
    few behind them, keep the raw levels, like the first days of the backtest (T-312)."""
    past = forecast.join(
        actual.select("delivery_start", known_price="price"), on="delivery_start", how="left"
    )
    parts = []
    for day in forecast["delivery_day"].unique().sort():
        rows = forecast.filter(pl.col("delivery_day") == day)
        first, last = calibrate.window_days(day, window)
        before = past.filter(pl.col("delivery_day").is_between(first, last))
        made, _ = calibrate.calibrate_day(day, rows, before, window)
        parts.append(made.select(forecast.columns))  # a day not calibrated has fewer columns
    return pl.concat(parts)


def reference(
    live: LiveStore, table: pl.DataFrame, plan: str, recipe: str, window: int
) -> pl.DataFrame:
    """The champion's history as rows of `metrics.day_metrics`: the forecast of `plan`,
    calibrated on `window` days, the simple strategies and the ceiling, marked as backtest."""
    days = history_days(live, plan, recipe)
    if len(days) < MIN_DAYS:
        raise MonitoringError(
            f"{len(days)} days of history of {recipe} ({plan}); {MIN_DAYS} are needed"
        )
    if (days[-1] - days[0]).days + 1 != len(days):
        raise MonitoringError(f"the history of {recipe} ({plan}) has days missing")
    # `final`: the test year has been reported and nothing is chosen here (see above).
    base = run_baselines(table, days[0], days[-1], "official", final=True)
    actual = base.plans.filter(pl.col("strategy") == BENCHMARK).select(
        "delivery_day", "delivery_start", "resolution_min", price="actual_price"
    )
    forecast = pl.concat(
        [
            pl.read_parquet(live.forecast_path(plan, d)).select(
                "delivery_day",
                "delivery_start",
                "resolution_min",
                "prediction",
                *probabilistic.COLUMNS,
            )
            for d in days
        ]
    ).sort("delivery_start")
    forecast = calibrated_history(forecast, actual, window)
    ours = plan_days(forecast.rename({"prediction": "price"}), actual)
    euros = pl.concat(
        [
            ours.days.with_columns(strategy=pl.lit(plan)),
            base.days.select("strategy", pl.exclude("strategy")).select(
                *ours.days.columns, "strategy"
            ),
        ]
    ).select("delivery_day", "strategy", "euros", "max_euros")
    levels = {c: c for c in probabilistic.COLUMNS}
    parts = [as_forecast(plan, forecast, "prediction", levels)] + [
        as_forecast(str(name), rows, "forecast_price", {})
        for (name,), rows in base.plans.group_by("strategy", maintain_order=True)
        if name != "perfect_foresight"
    ]
    scored = scores(actual.join(pl.concat(parts), on="delivery_start", how="inner"))
    return (
        euros.join(scored, on=["delivery_day", "strategy"], how="left")
        .with_columns(used=pl.lit(None, pl.String), origin=pl.lit(BACKTEST))
        .select(list(SCHEMA))
        .cast(pl.Schema(SCHEMA))
        .sort("delivery_day", "strategy")
    )


def rolling(daily: pl.DataFrame, subject: str, size: int) -> pl.DataFrame:
    """The relative error, the gain and how often the 80 % interval held the price in every
    full window of `size` days of a history without gaps (delivery_day is its last day)."""
    ours = daily.filter(pl.col("strategy") == subject).select(
        "delivery_day", "mae", "euros", "held_80"
    )
    other = daily.filter(pl.col("strategy") == BENCHMARK).select(
        "delivery_day", other_mae="mae", other_euros="euros"
    )
    both = ours.join(other, on="delivery_day").sort("delivery_day")
    return both.select(
        "delivery_day",
        relative_error=pl.col("mae").rolling_sum(size) / pl.col("other_mae").rolling_sum(size),
        gain=(pl.col("euros") - pl.col("other_euros")).rolling_mean(size),
        held_80=pl.col("held_80").rolling_mean(size),
    ).drop_nulls()


def limits_of(daily: pl.DataFrame, subject: str, recipe_spec: str) -> dict[str, Any]:
    """The limits of `subject`, with the days and the recipe they come from."""
    days = daily["delivery_day"].unique().sort()
    out: dict[str, Any] = {
        "plan": subject,
        "recipe_spec": recipe_spec,
        "first": days[0].isoformat(),
        "last": days[-1].isoformat(),
        "days": len(days),
        "tail": TAIL,
        "windows": {},
    }
    for size in WINDOWS:
        found = rolling(daily, subject, size)
        out["windows"][str(size)] = {
            "relative_error": float(np.quantile(found["relative_error"].to_numpy(), 1 - TAIL)),
            "gain": float(np.quantile(found["gain"].to_numpy(), TAIL)),
            "held_80": [float(q) for q in np.quantile(found["held_80"], [TAIL, 1 - TAIL])],
        }
    return out


def valid(
    limits: Mapping[str, Any] | None, recipe_spec: str | None
) -> tuple[Mapping[str, Any] | None, str]:
    """The limits if they belong to the champion's recipe, or None and why not."""
    if recipe_spec is None:
        return None, "no champion"
    if limits is None:
        return None, "no limits yet: the champion's recipe has no history"
    if limits["recipe_spec"] != recipe_spec:
        return None, "the limits are of another recipe: out of date"
    if any("held_80" not in of_size for of_size in limits["windows"].values()):
        return None, "the limits have none for the interval: out of date"  # made in step 6.1
    return limits, ""


def ensure(
    data_dir: Path, table: pl.DataFrame, plan: str, recipe_spec: str | None
) -> tuple[Mapping[str, Any] | None, str]:
    """The champion's limits, made the first time its recipe is seen and kept; None and why
    not when that recipe has no history to take them from."""
    store = MonitoringStore(data_dir)
    found, why = valid(store.limits(plan), recipe_spec)
    if found is not None or recipe_spec is None:
        return found, why
    try:
        recipe = json.loads(recipe_spec)
        rows = reference(
            LiveStore(data_dir), table, plan, recipe["name"], recipe["calibration_window"]
        )
    except MonitoringError as error:
        return None, f"{why} ({error})"
    made = limits_of(rows, plan, recipe_spec)
    store.save_reference(plan, rows, made)
    return made, ""
