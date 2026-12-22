"""Drift of the inputs (D-088): has the model ever seen weeks like these?

For each input, the last 7 or 28 days are compared with every earlier stretch of the same
length since 2023, and the distance to the most alike is kept. Comparing with the most
alike, and not with the mix of all the past, is what makes seasons harmless: a normal
January is close to another January. Each stretch is described by its deciles in each of the
six four-hour blocks of the day, so solar power at the wrong hours shows even when the
amounts are right. The distance is the mean gap between the two sets of deciles, the
Wasserstein distance on a coarse grid, in standard deviations of the input.

A distance is a signal when it is above what was normal before: the 97.5 % quantile of the
distances of two years of windows. The limit leaves out the last 28 days, so that a fault
does not raise its own (test T-302).

The two windows take turns with a fault that lasts. The 7-day one sees it appear, and from
the second week it may go quiet, because the week before is already faulty; by then the
28-day one sees it. Comparing the 7-day window only with stretches 28 days back was
measured and is worse: a fault stands out less from the past, and there are more signals
with no fault (D-088).

What is watched is the champion's own list of inputs (its signature, test T-299): an input
that joins the model is watched from that day on. Only the calendar and the market regimes
are left out, since they are known in advance.

A signal is not a fault: with 24 inputs, and prices and solar power that keep changing, some
input was out on nine days of ten of the last year. It explains a bad week; what warns is
for step 6.2.
"""

import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import polars as pl

from electricity_battery.features.catalogue import FEATURES
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.monitoring.metrics import WINDOWS
from electricity_battery.registry.forecaster import IDENTITY

LEFT_OUT = max(WINDOWS)  # the last days, that no limit is taken from
KNOWN_FROM = date(2023, 1, 1)  # every member of the champion has learnt from here on
LIMIT_DAYS = 730
MIN_DAYS = 365  # of past stretches to compare with, and of distances to take a limit from
TAIL = 0.025
MISSING = 0.20  # with more of a window missing, it cannot be measured
BLOCKS, HOURS = 6, 4
LEVELS = np.linspace(0.05, 0.95, 10)
IN_ADVANCE = ("calendar", "regime")
GROUPS = {f.name: f.group for f in FEATURES}

SCHEMA: dict[str, Any] = {
    "delivery_day": pl.Date,
    "plan": pl.String,
    "window": pl.Int64,
    "input": pl.String,
    "group": pl.String,
    "distance": pl.Float64,
    "limit": pl.Float64,
    "signal": pl.Boolean,
    "alike_from": pl.Date,
    "alike_to": pl.Date,
    "mean_now": pl.Float64,
    "mean_alike": pl.Float64,
    "note": pl.String,
}

type Cube = np.ndarray[Any, np.dtype[np.float64]]  # days x 24 Madrid hours


def watched(schema: Mapping[str, str]) -> list[str]:
    """The inputs to watch, from the champion's signature (name -> type): every one that is
    not the identity of the row, the calendar or a regime. An input the feature list does
    not know is watched too."""
    return [name for name in schema if name not in IDENTITY and GROUPS.get(name) not in IN_ADVANCE]


def cubes(rows: pl.DataFrame, inputs: Iterable[str]) -> tuple[date, dict[str, Cube]]:
    """The first day and, per input, a table of days by Madrid hour. Quarters are averaged
    into hours, and so is the repeated hour of the autumn change; the hour the spring change
    skips and the days that are not there stay empty."""
    names = list(inputs)
    hourly = rows.group_by(
        "delivery_day",
        hour=pl.col("delivery_start").dt.convert_time_zone(MADRID.key).dt.hour(),
    ).agg(pl.col(names).cast(pl.Float64).mean())
    first, last = hourly["delivery_day"].min(), hourly["delivery_day"].max()
    if not isinstance(first, date) or not isinstance(last, date):
        raise ValueError("there are no rows to measure the drift of")
    day = hourly.select((pl.col("delivery_day") - first).dt.total_days())["delivery_day"].to_numpy()
    hour = hourly["hour"].to_numpy()
    out = {}
    for name in names:
        cube = np.full(((last - first).days + 1, 24), np.nan)
        cube[day, hour] = hourly[name].to_numpy()
        out[name] = cube
    return first, out


def describe(cube: Cube, size: int) -> tuple[np.ndarray, np.ndarray]:
    """The deciles by block of every stretch of `size` days (stretch x 60), and whether
    each has enough data to be measured."""
    stretches = np.lib.stride_tricks.sliding_window_view(cube, size, axis=0)
    enough = np.isnan(stretches).mean(axis=(1, 2)) <= MISSING
    parts = []
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice", category=RuntimeWarning)
        for block in range(BLOCKS):
            values = stretches[:, block * HOURS : (block + 1) * HOURS].reshape(len(stretches), -1)
            whole = not np.isnan(values).any()
            take = np.quantile if whole else np.nanquantile
            parts.append(take(values, LEVELS, axis=1).T)
    return np.concatenate(parts, axis=1), enough


@dataclass(frozen=True)
class Nearest:
    distance: float  # in the input's own units
    index: int  # the stretch it is closest to


def nearest(deciles: np.ndarray, enough: np.ndarray, index: int, size: int) -> Nearest | None:
    """The earlier stretch most like stretch `index`, among those that end before it
    begins; None without a year of them, or when `index` cannot be measured."""
    past = np.flatnonzero(enough[: max(index - size + 1, 0)])
    if not enough[index] or len(past) < MIN_DAYS:
        return None
    gaps = np.nanmean(np.abs(deciles[past] - deciles[index]), axis=1)
    best = int(np.argmin(gaps))
    return Nearest(float(gaps[best]), int(past[best]))


def signals(
    rows: pl.DataFrame, plan: str, schema: Mapping[str, str], days: Iterable[date]
) -> pl.DataFrame:
    """The drift of every watched input on each of `days`, for each window. `rows` are the
    feature rows of `plan`; nothing after a day is used for it."""
    wanted = sorted(days)
    names = watched(schema)
    if not wanted or not names:
        return pl.DataFrame(schema=SCHEMA)
    known = rows.filter(pl.col("delivery_day").is_between(KNOWN_FROM, wanted[-1]))
    first, tables = cubes(known, names)
    out = []
    for name in names:
        for size in WINDOWS:
            out += _of_input(name, tables[name], first, wanted, size)
    return pl.DataFrame(
        [{"plan": plan, "group": GROUPS.get(r["input"], "other"), **r} for r in out],
        schema=SCHEMA,
    ).sort("delivery_day", "window", "input")


def _of_input(
    name: str, cube: Cube, first: date, days: list[date], size: int
) -> list[dict[str, Any]]:
    blank = {"distance": None, "limit": None, "signal": None, "alike_from": None,
             "alike_to": None, "mean_now": None, "mean_alike": None}  # fmt: skip
    base = {"window": size, "input": name}
    if len(cube) < size:
        note = "not measurable: not enough history"
        return [{**base, **blank, "delivery_day": day, "note": note} for day in days]
    deciles, enough = describe(cube, size)
    found: dict[int, Nearest | None] = {}

    def at(index: int) -> Nearest | None:
        if index not in found:
            found[index] = nearest(deciles, enough, index, size)
        return found[index]

    out = []
    for day in days:
        index = (day - first).days - size + 1
        row = {**base, **blank, "delivery_day": day}
        if not 0 <= index < len(deciles) or not enough[index]:
            out.append({**row, "note": "not measurable: too much data missing"})
            continue
        now = at(index)
        # The two years of windows that ended before the last 28 days began.
        before = range(max(index - LEFT_OUT + 1 - LIMIT_DAYS, 0), max(index - LEFT_OUT + 1, 0))
        normal = [n.distance for k in before if (n := at(k)) is not None]
        if now is None or len(normal) < MIN_DAYS:
            out.append({**row, "note": "not measurable: not enough history"})
            continue
        limit = float(np.quantile(normal, 1 - TAIL))
        scale = float(np.nanstd(cube[: index + size - LEFT_OUT])) or 1.0
        start = first + timedelta(days=now.index)
        out.append(
            {
                **row,
                "distance": now.distance / scale,
                "limit": limit / scale,
                "signal": now.distance > limit + 1e-9 * scale,
                "alike_from": start,
                "alike_to": start + timedelta(days=size - 1),
                "mean_now": float(np.nanmean(cube[index : index + size])),
                "mean_alike": float(np.nanmean(cube[now.index : now.index + size])),
                "note": "",
            }
        )
    return out
