"""Candidates to replace the quarter-hour profile of D-044, compared in euros (D-096).

The champion forecasts hours and gives the quarters back with the usual shape of the last 56
days. Three other shapes were written on 22 December 2026, before the live days that will
judge them existed, so that none can be fitted to them afterwards:

- `daily`: the same 56 days, but recomputed every day in every member (the champion does so
  only in LEAR; LightGBM and the network keep the one of their weekly refit, E-096);
- `recent`: the same, with a weight that halves every 7 days;
- `year_before`: the four weeks around the same date of the year before.

Nothing here touches the champion or a plan. A shape comes only from prices known at the
plan's hour: those of delivery days before the one forecast. `compare` puts each on the
hours the champion forecast and gives the euros against it. Under `YEAR` days there is no
verdict, and days of the test period are refused (D-039). A candidate that earns more is a
new recipe and goes through the rule of D-068.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import polars as pl

from electricity_battery.backtest.periods import TEST, check_lock
from electricity_battery.backtest.quarters import PROFILE_DAYS, PROFILE_MIN_DAYS
from electricity_battery.battery.euros import Paired, block_bootstrap
from electricity_battery.battery.optimiser import plan_days
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring.limits import SEEDED
from electricity_battery.registry.rules import EVALUATION_DAYS

YEAR = EVALUATION_DAYS  # 365 days, as in D-068
MADRID = "Europe/Madrid"
KEYS = ["delivery_day", "delivery_start", "resolution_min"]
CHAMPION, FLAT = "champion", "no_profile"


class ProfileError(RuntimeError):
    """The profiles cannot be compared with the days at hand."""


@dataclass(frozen=True)
class Shape:
    """Which past days a profile averages, counted back from the delivery day."""

    name: str
    nearest: int  # the last day used is this many days before
    days: int
    half_life: float | None = None  # days in which the weight halves; None: all the same

    def window(self, day: date) -> tuple[date, date]:
        last = day - timedelta(days=self.nearest)
        return last - timedelta(days=self.days - 1), last

    def __post_init__(self) -> None:
        if self.nearest < 1:
            raise ValueError("a profile may only use days before the one it is for")


SHAPES = (
    Shape("daily", 1, PROFILE_DAYS),
    Shape("recent", 1, PROFILE_DAYS, half_life=7.0),
    Shape("year_before", 351, 28),  # 364 days before (the same weekday), 13 after and 14 before
)


def _quarters(rows: pl.DataFrame) -> pl.DataFrame:
    """The rows of quarter-hour days, with their hour (in UTC, to tell the two 02:00 of the
    autumn apart) and their place in the day (Madrid hour and minute)."""
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    return (
        rows.filter(pl.col("resolution_min") == 15)
        .sort("delivery_start")
        .with_columns(
            in_hour=pl.col("delivery_start").dt.truncate("1h"),
            hour=local.dt.hour(),
            minute=local.dt.minute(),
        )
    )


def deviations(prices: pl.DataFrame) -> pl.DataFrame:
    """How far each quarter was from the mean of its hour, on quarter-hour days."""
    return _quarters(prices).select(
        "delivery_day",
        "hour",
        "minute",
        deviation=pl.col("price") - pl.col("price").mean().over("in_hour"),
    )


def offsets(past: pl.DataFrame, shape: Shape, day: date) -> pl.DataFrame | None:
    """The profile of `shape` for delivery day `day`, from `past` (`deviations`): hour, minute
    and offset, the four quarters of an hour adding up to zero. None with fewer than 14
    quarter-hour days, as in D-044."""
    first, last = shape.window(day)
    used = past.filter(pl.col("delivery_day").is_between(first, last))
    if used["delivery_day"].n_unique() < PROFILE_MIN_DAYS:
        return None
    age = (pl.lit(day) - pl.col("delivery_day")).dt.total_days()
    weight = pl.lit(1.0) if shape.half_life is None else pl.lit(0.5) ** (age / shape.half_life)
    return (
        used.with_columns(weight=weight)
        .group_by("hour", "minute")
        .agg(offset=(pl.col("deviation") * pl.col("weight")).sum() / pl.col("weight").sum())
        .with_columns(offset=pl.col("offset") - pl.col("offset").mean().over("hour"))
        .sort("hour", "minute")
    )


def reshaped(
    forecast: pl.DataFrame, prices: pl.DataFrame, shape: Shape | None
) -> tuple[pl.DataFrame, int]:
    """The champion's hours of `forecast` (KEYS and price) with the profile of `shape` in
    place of its own (None: no profile), and how many days had one. A day with too little
    past keeps its hours flat."""
    ours = _quarters(forecast).with_columns(price=pl.col("price").mean().over("in_hour"))
    if shape is None:
        return ours.select(*KEYS, "price"), 0
    past, parts, with_profile = deviations(prices), [], 0
    for (day,), rows in ours.group_by("delivery_day", maintain_order=True):
        found = offsets(past, shape, day)
        if found is not None:
            with_profile += 1
            rows = rows.join(found, on=["hour", "minute"], how="left", maintain_order="left")
            rows = rows.with_columns(price=pl.col("price") + pl.col("offset").fill_null(0.0))
        parts.append(rows.select(*KEYS, "price"))
    return pl.concat(parts), with_profile


@dataclass(frozen=True)
class Comparison:
    first: date
    last: date
    days: int
    champion: float  # euros per day
    rows: tuple[tuple[Paired, int], ...]  # against the champion; days that had a profile

    @property
    def verdict(self) -> str:
        if self.days < YEAR:
            return f"{self.days} of {YEAR} days: not a year yet, so nothing is chosen (D-096)"
        better = [p.first for p, _ in self.rows if p.low > 0 and p.first != FLAT]
        if not better:
            return "none earns clearly more than the champion: its profile stays (D-096)"
        return f"earn clearly more: {', '.join(better)}. Each is a new recipe for D-068"


def live_forecasts(live: LiveStore, plan: str = "official") -> pl.DataFrame:
    """The point forecasts the daily flow made itself (KEYS and price): not the backtest ones
    it started with, which cover the test year."""
    folder = live.root / "forecasts" / plan
    made = [
        path
        for path in (sorted(folder.glob("*.parquet")) if folder.is_dir() else [])
        if SEEDED not in pl.read_parquet_metadata(path)
        and date.fromisoformat(path.stem) > TEST.last
    ]
    if not made:
        raise ProfileError(f"no live forecast of the {plan} plan in {folder}")
    return pl.concat([pl.read_parquet(p).select(*KEYS, price="prediction") for p in made])


def compare(forecast: pl.DataFrame, prices: pl.DataFrame) -> Comparison:
    """The euros per day of each shape against the champion's own profile, on the
    quarter-hour days of `forecast` that have all their prices. Both tables have KEYS and
    price; `prices` also holds the past days the shapes are made from."""
    ours = _quarters(forecast).select(*KEYS, "price")
    actual = ours.select(KEYS).join(
        prices.select("delivery_start", "price"), on="delivery_start", how="left"
    )
    whole = (
        actual.group_by("delivery_day")
        .agg(missing=pl.col("price").null_count())
        .filter(pl.col("missing") == 0)["delivery_day"]
    )
    ours = ours.filter(pl.col("delivery_day").is_in(whole.implode()))
    actual = actual.filter(pl.col("delivery_day").is_in(whole.implode()))
    if ours.is_empty():
        raise ProfileError("no quarter-hour day with a forecast and all its prices")
    days = ours["delivery_day"].unique().sort()
    check_lock(days[0], days[-1], final=False)

    def euros(plan: pl.DataFrame) -> np.ndarray:
        found: np.ndarray = plan_days(plan, actual).days.sort("delivery_day")["euros"].to_numpy()
        return found

    base = euros(ours)
    rows = []
    for shape in (None, *SHAPES):
        plan, with_profile = reshaped(ours, prices, shape)
        gain = euros(plan) - base
        name = FLAT if shape is None else shape.name
        low, high = block_bootstrap(gain)
        pair = Paired(name, CHAMPION, len(gain), float(gain.mean()), low, high)
        rows.append((pair, with_profile))
    return Comparison(days[0], days[-1], len(days), float(base.mean()), tuple(rows))


def report(found: Comparison) -> str:
    """The comparison as text: what `electricity-battery profiles` prints."""
    lines = [
        f"{found.first} to {found.last}, {found.days} quarter-hour days: "
        f"the champion earns {found.champion:.2f} EUR/day",
        f"{'profile':<12} {'EUR/day more':>12}  {'95 % interval':<16} days with a profile",
    ]
    for pair, with_profile in found.rows:
        interval = f"[{pair.low:.2f}; {pair.high:.2f}]"
        if pair.first != FLAT and with_profile == 0:
            lines.append(f"{pair.first:<12} not measurable: no quarter-hours that far back")
            continue
        lines.append(f"{pair.first:<12} {pair.mean:>+12.2f}  {interval:<16} {with_profile}")
    return "\n".join([*lines, found.verdict])


def past_from(first: date) -> date:
    """The first day whose prices a shape may need for delivery day `first`."""
    return min(shape.window(first)[0] for shape in SHAPES)
