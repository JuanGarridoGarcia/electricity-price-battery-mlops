"""The scores of each live day and their means over 7 and 28 days (D-086, D-087).

An error in EUR/MWh says little on its own: in November 2026 the forecast missed by three
times as much as a year before, with prices three times as high, and earned more over the
simple strategies than ever. So a day is judged against those strategies on the same days:

- the **relative error**: the forecast's mean absolute error over that of the 7-day mean;
- the **gain**: the euros per day earned over those of the 7-day mean.

The error in EUR/MWh, the capture rate, the pinball loss and how often the calibrated
intervals held the price are kept as information.

The model and the battery are judged apart (test T-296): `official` and `fallback` are the
two forecasts of the champion, each day it made them; `used` is what the battery did, with
whichever plan it had.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import polars as pl

from electricity_battery.backtest import probabilistic
from electricity_battery.battery.baselines import BaselineError, actual_prices, run_baselines
from electricity_battery.ingest import timeutil
from electricity_battery.live.state import KINDS, LiveStore

WINDOWS = (7, 28)  # D-087
BENCHMARK = "mean7"  # D-086: the best of the simple strategies (step 4.2)
MODELS = ("official", "fallback")
SUBJECTS = (*MODELS, "used")
# Of a window's days, the share that must be there to judge it: one morning without REE's
# forecasts must not leave the 28-day mean unjudged for four weeks.
ENOUGH = 0.75
LIVE, BACKTEST = "live", "backtest"
NARROW, WIDE, IN_PLACE = "narrow", "wide", "ok"  # the 80 % interval of a window (D-090)
HELD = tuple(f"held_{size}" for size in probabilistic.INTERVALS)
SCORES = ("mae", "bias", "pinball", *HELD)
SCHEMA: dict[str, Any] = {
    "delivery_day": pl.Date,
    "strategy": pl.String,
    "used": pl.String,
    "euros": pl.Float64,
    "max_euros": pl.Float64,
    **dict.fromkeys(SCORES, pl.Float64),
    "origin": pl.String,
}


class MonitoringError(RuntimeError):
    """The monitoring was asked for something that would mislead."""


def scores(periods: pl.DataFrame) -> pl.DataFrame:
    """The scores of each delivery day and strategy of `periods` (columns delivery_day,
    strategy, resolution_min, price, forecast and, null when there are none, the levels),
    each period weighing its length. A day with any missing value is not scored."""
    weight = pl.col("resolution_min").cast(pl.Float64)
    price, levels = pl.col("price"), probabilistic.COLUMNS

    def mean(value: pl.Expr) -> pl.Expr:
        whole = value.is_null().any().not_()
        return pl.when(whole).then((value * weight).sum() / weight.sum())

    error = pl.col("forecast") - price
    losses = [
        probabilistic.pinball(pl.col(c), price, q)
        for c, q in zip(levels, probabilistic.QUANTILES, strict=True)
    ]
    held = {
        f"held_{size}": price.is_between(
            pl.col(probabilistic.column(low)), pl.col(probabilistic.column(high))
        ).cast(pl.Float64)
        for size, (low, high) in probabilistic.INTERVALS.items()
    }
    return (
        # In a fixed order: a sum in another order differs in its last digit.
        periods.sort("delivery_day", "strategy", "delivery_start")
        .group_by("delivery_day", "strategy", maintain_order=True)
        .agg(
            mae=mean(error.abs()),
            bias=mean(error),
            # `sum` and not `mean_horizontal`, which would skip a missing level.
            pinball=mean(pl.sum_horizontal(losses, ignore_nulls=False) / len(levels)),
            **{name: mean(value) for name, value in held.items()},
        )
        .sort("delivery_day", "strategy")
    )


def as_forecast(
    strategy: str, forecast: pl.DataFrame, column: str, levels: Mapping[str, str]
) -> pl.DataFrame:
    """`forecast` as rows of `scores`: its `column` as the forecast and its levels by name."""
    return forecast.select(
        "delivery_start",
        strategy=pl.lit(strategy),
        forecast=pl.col(column),
        **{
            c: pl.col(levels[c]) if c in levels else pl.lit(None, pl.Float64)
            for c in probabilistic.COLUMNS
        },
    )


def day_metrics(live: LiveStore, table: pl.DataFrame, day: date) -> pl.DataFrame | None:
    """The scores and euros of a delivery day: one row per plan made, one for the plan used
    and one per simple strategy. None while the day has no evaluation or lacks any of its
    prices: a pending day is never a zero (test T-294)."""
    evaluation = live.evaluation(day)
    if evaluation is None:
        return None
    try:
        actual = actual_prices(table, day, day)
        base = run_baselines(table, day, day, "official")
    except BaselineError:
        return None
    if int(actual["resolution_min"].sum()) != _minutes(day):
        return None
    calibrated = {c: f"calibrated_{c}" for c in probabilistic.COLUMNS}
    parts = [
        as_forecast(str(name), rows, "forecast_price", {})
        for (name,), rows in base.plans.group_by("strategy", maintain_order=True)
        if name != "perfect_foresight"
    ]
    for kind in KINDS:
        plan = live.plan(kind, day)
        forecast = live.forecast(kind, day) if kind in MODELS else None
        if forecast is not None:
            parts.append(as_forecast(kind, forecast, "prediction", calibrated))
        elif plan is not None:
            parts.append(as_forecast(kind, plan.rows, "forecast_price", {}))
    names = [p["strategy"][0] for p in parts]
    grid = actual.join(pl.DataFrame({"strategy": names}), how="cross")
    scored = scores(grid.join(pl.concat(parts), on=["delivery_start", "strategy"], how="left"))
    rows = evaluation.select("delivery_day", "strategy", "used", "euros", "max_euros").join(
        scored.drop("delivery_day"), on="strategy", how="left", maintain_order="left"
    )
    used = evaluation.filter(pl.col("strategy") == "used")["used"].item()
    of_used = scored.filter(pl.col("strategy") == used)
    for name in SCORES:  # the plan used has the scores of the forecast behind it, if any
        value = of_used[name].item() if of_used.height else None
        rows = rows.with_columns(
            pl.when(pl.col("strategy") == "used")
            .then(pl.lit(value, pl.Float64))
            .otherwise(pl.col(name))
            .alias(name)
        )
    return rows.with_columns(origin=pl.lit(LIVE)).select(list(SCHEMA)).cast(pl.Schema(SCHEMA))


def _minutes(day: date) -> int:
    length = timeutil.day_end_utc(day) - timeutil.day_start_utc(day)
    return int(length.total_seconds() // 60)


# ---------------------------------------------------------------- windows


@dataclass(frozen=True)
class Window:
    """The means of a subject over the `size` days that end on `last`."""

    subject: str
    size: int
    last: date
    days: int  # days with euros of the subject and of the benchmark
    missing: tuple[date, ...]
    relative_error: float | None
    gain: float | None  # EUR/day over the benchmark
    # Information, never judged (D-086).
    mae: float | None
    euros: float | None
    capture: float | None
    pinball: float | None
    # How often the calibrated 80 % interval held the price, and on how many days (D-090).
    held_80: float | None
    held_days: int = 0

    @property
    def complete(self) -> bool:
        return self.days == self.size

    @property
    def enough(self) -> bool:
        return self.days >= self.needed

    @property
    def needed(self) -> int:
        """The days without which nothing is judged."""
        return needed(self.size)


def needed(size: int) -> int:
    return math.ceil(ENOUGH * size)


def window(daily: pl.DataFrame, subject: str, last: date, size: int) -> Window:
    """The means of `subject` over the `size` calendar days up to `last` in `daily` (rows of
    `day_metrics`). Sums over sums, not a mean of ratios; a day that is not there is named,
    never filled (test T-295)."""
    first = last - timedelta(days=size - 1)
    wanted = [first + timedelta(days=k) for k in range(size)]
    rows = daily.filter(pl.col("delivery_day").is_between(first, last)) if daily.height else daily
    if rows.height and rows["origin"].n_unique() > 1:
        raise MonitoringError(f"the {size} days to {last} mix live days with backtest days")
    if not rows.height:
        empty = (None,) * 7
        return Window(subject, size, last, 0, tuple(wanted), *empty)
    ours = rows.filter(pl.col("strategy") == subject)
    pairs = ours.join(
        rows.filter(pl.col("strategy") == BENCHMARK).select(
            "delivery_day", benchmark_mae="mae", benchmark_euros="euros"
        ),
        on="delivery_day",
        how="inner",
    )
    there = set(pairs["delivery_day"].to_list())
    both = pairs.drop_nulls(["mae", "benchmark_mae"])
    return Window(
        subject=subject,
        size=size,
        last=last,
        days=len(there),
        missing=tuple(d for d in wanted if d not in there),
        relative_error=_ratio(both["mae"].sum(), both["benchmark_mae"].sum()),
        gain=_mean(pairs["euros"] - pairs["benchmark_euros"]),
        mae=_mean(pairs["mae"]),
        euros=_mean(pairs["euros"]),
        capture=_ratio(pairs["euros"].sum(), pairs["max_euros"].sum()),
        pinball=_mean(pairs["pinball"]),
        held_80=_mean(pairs["held_80"]),
        held_days=int(pairs["held_80"].count()),
    )


def _mean(values: pl.Series) -> float | None:
    values = values.drop_nulls()
    return float(values.sum()) / len(values) if len(values) else None


def _ratio(top: Any, bottom: Any) -> float | None:
    return float(top) / float(bottom) if float(bottom) > 1e-9 else None


def judge(found: Window, limits: Mapping[str, Any] | None, why_not: str = "") -> dict[str, Any]:
    """A window as a row, with whether it is outside what is normal. `outside` is None, with
    the reason in `note`, when it cannot be judged: no valid limits or too few days. The
    interval is judged apart (D-090): `interval` is narrow, wide or ok, None when it cannot
    be."""
    row: dict[str, Any] = {
        "delivery_day": found.last,
        "subject": found.subject,
        "window": found.size,
        "days": found.days,
        "complete": found.complete,
        "relative_error": found.relative_error,
        "gain": found.gain,
        "mae": found.mae,
        "euros": found.euros,
        "capture": found.capture,
        "pinball": found.pinball,
        "held_80": found.held_80,
        "relative_error_limit": None,
        "gain_limit": None,
        "held_80_low": None,
        "held_80_high": None,
        "interval": None,
        "outside": None,
        "note": "",
    }
    if limits is None:
        return {**row, "note": why_not or "no limits"}
    of_size = limits["windows"][str(found.size)]
    row["relative_error_limit"] = of_size["relative_error"]
    row["gain_limit"] = of_size["gain"]
    row["held_80_low"], row["held_80_high"] = of_size["held_80"]
    if found.held_80 is not None and found.held_days >= found.needed:
        low, high = of_size["held_80"]
        row["interval"] = (
            NARROW if found.held_80 < low else WIDE if found.held_80 > high else IN_PLACE
        )
    if not found.enough:
        return {**row, "note": f"only {found.days} of {found.size} days"}
    reasons = []
    if found.relative_error is not None and found.relative_error > of_size["relative_error"]:
        reasons.append("relative error above its limit")
    if found.gain is not None and found.gain < of_size["gain"]:
        reasons.append("gain below its limit")
    note = "; ".join(reasons)
    if found.missing:
        note = "; ".join(filter(None, [note, f"{len(found.missing)} days missing"]))
    return {**row, "outside": bool(reasons), "note": note}


WINDOW_SCHEMA: dict[str, Any] = {
    "delivery_day": pl.Date,
    "subject": pl.String,
    "window": pl.Int64,
    "days": pl.Int64,
    "complete": pl.Boolean,
    **dict.fromkeys(
        ("relative_error", "gain", "mae", "euros", "capture", "pinball", "held_80",
         "relative_error_limit", "gain_limit", "held_80_low", "held_80_high"),
        pl.Float64,
    ),
    "interval": pl.String,
    "outside": pl.Boolean,
    "note": pl.String,
}  # fmt: skip


def as_table(rows: Sequence[Mapping[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=WINDOW_SCHEMA)
