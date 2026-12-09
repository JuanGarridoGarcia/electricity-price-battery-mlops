"""Behaviour tests (step 3.6, D-057): does the forecast move where the market's physics says
when one input moves?

A behaviour test changes one input on purpose and checks the direction of the change in the
forecast, not its accuracy: a model that is right by chance but has learnt nothing sensible
fails it. Only the official plan has REE's forecasts for the delivery day to move (D-031).

The changes, each coherent with the rest of the row:
- solar +20 %: `solar_fc` times 1.2, `wind_solar_fc` (REE's own series of wind plus PV)
  up by the same megawatts, and the residual demand (demand - wind - solar) with its daily
  mean and maximum computed again;
- wind +20 %: the same with `wind_fc`;
- demand +5 %: `demand_fc` times 1.05 and the residual demand again;
- gas +20 %: `gas_price` times 1.2, nothing else.

The rules (D-057):
- solar: the mean change of the solar hours (10:00 to 17:59, Madrid) is negative on every
  day, for every member and for their mean;
- wind: the mean change of the day is negative on every day, likewise;
- demand: positive on every day, likewise;
- gas: for the mean of the members, positive on average over the days and on at least 5 of
  8 days. Trees are not monotonic and only LightGBM sees the gas, so the gas is not asked
  day by day (a finding written in D-057);
- holidays: not by switching the flag (a real holiday also lowers REE's demand forecast, so
  a flag alone is not a possible day) but on the real weekday national holidays: the
  candidate's MAE there is below that of the naive forecasts, which treat them as working
  days.
"""

import math
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

import polars as pl

SOLAR_UP = 0.20
WIND_UP = 0.20
DEMAND_UP = 0.05
GAS_UP = 0.20
CHANGES = ("solar", "wind", "demand", "gas")
SOLAR_HOURS = (10, 17)
GAS_MIN_DAYS = 5 / 8  # share of days on which the gas must raise the mean forecast
SEED = 36
PER_SEASON = 2
COMBINATION = "combination"
SEASON_OF = {12: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 2, 7: 2, 8: 2, 9: 3, 10: 3, 11: 3}
DIRECTION = {"solar": -1, "wind": -1, "demand": 1, "gas": 1}


class BehaviourError(ValueError):
    """A change that cannot be made."""


def _residual(rows: pl.DataFrame) -> pl.DataFrame:
    residual = pl.col("demand_fc") - pl.col("wind_fc") - pl.col("solar_fc")
    return rows.with_columns(residual_fc=residual).with_columns(
        residual_fc_mean=pl.col("residual_fc").mean().over("delivery_day"),
        residual_fc_max=pl.col("residual_fc").max().over("delivery_day"),
    )


def perturb(rows: pl.DataFrame, change: str) -> pl.DataFrame:
    """`rows` (the periods to forecast) with one input moved, the others kept coherent."""
    if change == "solar":
        moved = rows.with_columns(
            wind_solar_fc=pl.col("wind_solar_fc") + SOLAR_UP * pl.col("solar_fc"),
            solar_fc=(1 + SOLAR_UP) * pl.col("solar_fc"),
        )
        return _residual(moved)
    if change == "wind":
        moved = rows.with_columns(
            wind_solar_fc=pl.col("wind_solar_fc") + WIND_UP * pl.col("wind_fc"),
            wind_fc=(1 + WIND_UP) * pl.col("wind_fc"),
        )
        return _residual(moved)
    if change == "demand":
        return _residual(rows.with_columns(demand_fc=(1 + DEMAND_UP) * pl.col("demand_fc")))
    if change == "gas":
        return rows.with_columns(gas_price=(1 + GAS_UP) * pl.col("gas_price"))
    raise BehaviourError(f"unknown change {change!r}; known: {', '.join(CHANGES)}")


def sample_days(days: list[date], seed: int = SEED, per_season: int = PER_SEASON) -> list[date]:
    """`per_season` working days (Monday to Friday) of each season, drawn with a seed."""
    by_season: dict[int, list[int]] = {}
    for i, day in enumerate(days):
        if day.weekday() < 5:
            by_season.setdefault(SEASON_OF[day.month], []).append(i)
    rng = random.Random(seed)  # noqa: S311 (a fixed draw, not a secret)
    picks = [rng.sample(found, per_season) for _, found in sorted(by_season.items())]
    chosen = sorted(i for found in picks for i in found)
    return [days[i] for i in chosen]


def changes_of(
    rows: pl.DataFrame, predict: Callable[[pl.DataFrame], pl.Series], model: str
) -> pl.DataFrame:
    """For one model and the rows of one day: the forecast before and after each change.
    Columns: model, change, delivery_day, delivery_start, local_hour, before, after."""
    before = predict(rows)
    out = []
    for change in CHANGES:
        after = predict(perturb(rows, change))
        out.append(
            rows.select("delivery_day", "delivery_start").with_columns(
                model=pl.lit(model),
                change=pl.lit(change),
                before=before.cast(pl.Float64),
                after=after.cast(pl.Float64),
            )
        )
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour()
    return pl.concat(out).with_columns(local_hour=local.cast(pl.Int8))


def with_combination(table: pl.DataFrame) -> pl.DataFrame:
    """`table` of `changes_of` for the members, plus their mean as the model `combination`."""
    mean = table.group_by("change", "delivery_day", "delivery_start", "local_hour").agg(
        pl.col("before").mean(), pl.col("after").mean()
    )
    return pl.concat([table, mean.with_columns(model=pl.lit(COMBINATION)).select(table.columns)])


def daily_changes(table: pl.DataFrame) -> pl.DataFrame:
    """The mean change of each model, change and day, over the hours each change is judged
    on (the solar hours for the solar, the whole day otherwise), weighted equally by period
    (periods of one day have the same length)."""
    solar = pl.col("local_hour").is_between(*SOLAR_HOURS)
    judged = table.filter((pl.col("change") != "solar") | solar)
    return (
        judged.group_by("model", "change", "delivery_day")
        .agg(delta=(pl.col("after") - pl.col("before")).mean())
        .sort("model", "change", "delivery_day")
    )


@dataclass(frozen=True)
class BehaviourResult:
    model: str
    change: str
    days: int
    mean: float
    wrong_days: int
    passed: bool
    rule: str


def judge(daily: pl.DataFrame) -> list[BehaviourResult]:
    """The verdicts of D-057 from `daily_changes`. The gas is judged only on the mean."""
    out = []
    for (model, change), part in sorted(
        daily.partition_by("model", "change", as_dict=True).items(), key=lambda kv: kv[0]
    ):
        deltas = part.get_column("delta")
        sign = DIRECTION[str(change)]
        right = int((deltas * sign > 0).sum())
        mean = float(deltas.mean())  # type: ignore[arg-type]
        n = len(deltas)
        if change == "gas":
            if model != COMBINATION:
                continue
            ok = mean > 0 and right >= GAS_MIN_DAYS * n
            rule = f"up on average and on at least {math.ceil(GAS_MIN_DAYS * n)} of {n} days"
        else:
            ok = right == n
            rule = ("down" if sign < 0 else "up") + " on every day"
        out.append(BehaviourResult(str(model), str(change), n, mean, n - right, ok, rule))
    return out


# ---------------------------------------------------------------- holidays on real days


@dataclass(frozen=True)
class HolidayResult:
    days: list[date]
    candidate_mae: float
    naive_mae: dict[str, float]
    passed: bool


def weekday_holidays(calendar: pl.DataFrame) -> list[date]:
    """The national holidays from Monday to Friday of `calendar` (delivery_start,
    holiday_national, weekend)."""
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.date()
    found = calendar.filter(pl.col("holiday_national") & ~pl.col("weekend")).select(local)
    return sorted(set(found.to_series().to_list()))


def _mae(frame: pl.DataFrame) -> float:
    scored = frame.filter(pl.col("prediction").is_not_null(), pl.col("target_price").is_not_null())
    w = scored.get_column("resolution_min").cast(pl.Float64)
    error = (scored.get_column("prediction") - scored.get_column("target_price")).abs()
    return float((w * error).sum()) / float(w.sum())


def holiday_check(
    candidate: pl.DataFrame, naives: Mapping[str, pl.DataFrame], calendar: pl.DataFrame
) -> HolidayResult:
    """On the weekday national holidays of the candidate's days, its MAE against the naive
    runs' (predictions with target_price)."""
    scored_days = set(candidate.get_column("delivery_day").to_list())
    days = [d for d in weekday_holidays(calendar) if d in scored_days]
    if not days:
        raise BehaviourError("no weekday national holiday among the scored days")

    def on_days(frame: pl.DataFrame) -> pl.DataFrame:
        return frame.filter(pl.col("delivery_day").is_in(days))

    mae = _mae(on_days(candidate))
    naive = {name: _mae(on_days(frame)) for name, frame in naives.items()}
    return HolidayResult(days, mae, naive, all(mae < v for v in naive.values()))
