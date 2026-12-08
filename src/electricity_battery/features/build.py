"""The feature table (D-035): one row per decision day D, plan (D-031) and period of D+1.

Every input comes from the clean table through `clean.query.as_of_many`, asked at the
plan's hour of day D: a value not known at that hour cannot reach a feature (test T-73).
The backtest asks for many days at once and the daily run for one: it is the same function
(`features`), so both compute the same thing (tests T-74, T-86).

Lags are counted from the delivery day: `lag1` is day D (the decision day), `lag2` is
D - 1, `lag3` is D - 2 and `lag7` is D - 6, the same weekday as the delivery day one week
earlier. "The same period" of an earlier day is looked up by Madrid clock time: an hourly
day (before 1 Oct 2025) gives its hour to the four quarters; 02:00 to 03:00, missing on
the spring clock-change day, takes 01:00 to 02:00; the autumn day's two 02:00 to 03:00 are
averaged (test T-76).

The target (the price of the period) is never here: `labels.py` adds it for training and
evaluation only (test T-81).
"""

from dataclasses import dataclass
from datetime import date, timedelta

import polars as pl

from electricity_battery.clean.calendar import (
    ESIOS_PRICE,
    GAS_PRICE,
    OMIE_ES,
    OMIE_PT,
    REE_DEMAND,
    REE_SOLAR,
    REE_WIND,
    REE_WIND_SOLAR,
)
from electricity_battery.clean.query import PLANS, as_of_many, decision_time
from electricity_battery.features.holidays_es import holiday_frame
from electricity_battery.ingest.timeutil import QUARTER_HOUR_START, days

UTC_TIME = pl.Datetime("us", "UTC")
MADRID = "Europe/Madrid"
IBERIAN_EXCEPTION = (date(2022, 6, 15), date(2023, 12, 31))  # Royal Decree-law 10/2022
WEEK = 7
GAS_WINDOW = 17  # days of gas looked at: the last price and the one 7 days before it


@dataclass(frozen=True)
class Feature:
    """A feature, its group (D-012: groups are switched on and off for ablations), the plans
    that have it, how it is computed and from when it is known (D-032)."""

    name: str
    group: str
    formula: str
    known: str
    plans: tuple[str, ...] = ("fallback", "official")


_BOTH = ("fallback", "official")
FEATURES = (
    # calendar: known in advance
    Feature("hour", "calendar", "Madrid hour of the period (0-23)", "always"),
    Feature("quarter", "calendar", "quarter within the hour (0-3; 0 for hourly days)", "always"),
    Feature("weekday", "calendar", "weekday of the delivery day (1 Monday to 7 Sunday)", "always"),
    Feature("month", "calendar", "month of the delivery day", "always"),
    Feature("weekend", "calendar", "delivery day is Saturday or Sunday", "always"),
    Feature(
        "holiday_national",
        "calendar",
        "delivery day is a national holiday (D-036)",
        "official gazette, autumn of the year before",
    ),
    Feature(
        "holiday_share",
        "calendar",
        "share of peninsular demand on holiday on the delivery day, REE 2025 weights (D-036)",
        "official gazettes, autumn of the year before",
    ),
    # prices of Spain: OMIE, ESIOS when OMIE is missing (D-014)
    Feature("price_lag1", "prices_es", "price of the same period on D", "15:30 on D - 1"),
    Feature("price_lag2", "prices_es", "price of the same period on D - 1", "15:30 on D - 2"),
    Feature("price_lag3", "prices_es", "price of the same period on D - 2", "15:30 on D - 3"),
    Feature("price_lag7", "prices_es", "price of the same period on D - 6", "15:30 on D - 7"),
    Feature("price_lag1_mean", "prices_es", "time-weighted mean price of D", "15:30 on D - 1"),
    Feature("price_lag1_min", "prices_es", "lowest price of D", "15:30 on D - 1"),
    Feature("price_lag1_max", "prices_es", "highest price of D", "15:30 on D - 1"),
    Feature(
        "price_lag1_std", "prices_es", "standard deviation of the prices of D", "15:30 on D - 1"
    ),
    Feature(
        "price_week_mean", "prices_es", "time-weighted mean price of D - 6 to D", "15:30 on D - 1"
    ),
    # REE's forecasts for the delivery day: the official plan only (D-031)
    Feature(
        "demand_fc",
        "ree_forecasts",
        "REE demand forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "wind_fc",
        "ree_forecasts",
        "REE wind forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "solar_fc",
        "ree_forecasts",
        "REE solar PV forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "wind_solar_fc",
        "ree_forecasts",
        "REE wind + PV forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc",
        "ree_forecasts",
        "demand_fc - wind_fc - solar_fc",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc_mean",
        "ree_forecasts",
        "mean residual demand forecast of the delivery day",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc_max",
        "ree_forecasts",
        "highest residual demand forecast of the delivery day",
        "11:00 on D",
        ("official",),
    ),
    # REE's forecasts for D, both plans
    Feature(
        "demand_fc_lag1",
        "ree_forecasts",
        "REE demand forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    Feature(
        "wind_fc_lag1",
        "ree_forecasts",
        "REE wind forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    Feature(
        "solar_fc_lag1",
        "ree_forecasts",
        "REE solar PV forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    # REE's forecasts for D - 6, the same weekday as the delivery day a week earlier: inputs
    # of LEAR as published (D-045)
    Feature(
        "demand_fc_lag7",
        "ree_forecasts",
        "REE demand forecast for D - 6, same clock hour",
        "11:00 on D - 7",
    ),
    Feature(
        "wind_solar_fc_lag7",
        "ree_forecasts",
        "REE wind + PV forecast for D - 6, same clock hour",
        "11:00 on D - 7",
    ),
    # gas (D-030, D-032)
    Feature(
        "gas_price",
        "gas",
        "last MIBGAS closing price known (delivery day <= D)",
        "09:45 on its delivery day",
    ),
    Feature(
        "gas_age_days", "gas", "D minus the delivery day of that price", "09:45 on its delivery day"
    ),
    Feature(
        "gas_change_7d",
        "gas",
        "that price minus the one 7 delivery days before it",
        "09:45 on its delivery day",
    ),
    # regimes known in advance (the gas crisis and the blackout are not features: their
    # dates were set after the fact; they are for evaluation and weights only, test T-82)
    Feature("quarter_hour_market", "regime", "delivery day from 1 Oct 2025", "always"),
    Feature(
        "iberian_exception",
        "regime",
        "delivery day from 15 Jun 2022 to 31 Dec 2023",
        "Royal Decree-law 10/2022, before it started",
    ),
    # Portugal: off in the base model, for the ablation (D-012)
    Feature(
        "price_pt_lag1", "portugal", "Portuguese price of the same period on D", "15:30 on D - 1"
    ),
    Feature(
        "spread_es_pt_lag1_mean",
        "portugal",
        "mean of Spain minus Portugal over D",
        "15:30 on D - 1",
    ),
    Feature(
        "spread_es_pt_lag1_periods",
        "portugal",
        "periods of D where Spain and Portugal differ",
        "15:30 on D - 1",
    ),
)
GROUPS = ("calendar", "prices_es", "ree_forecasts", "gas", "regime", "portugal")
BASE_GROUPS = ("calendar", "prices_es", "ree_forecasts", "gas", "regime")
KEYS = ("decision_day", "plan", "decision_at", "delivery_day", "delivery_start", "resolution_min")
CONTROLS = ("price_source_lag1",)  # omie, esios (the fallback) or null: not a feature


def columns(plan: str, groups: tuple[str, ...] = BASE_GROUPS) -> list[str]:
    """The feature columns a model of `plan` uses, for the given groups (test T-84)."""
    unknown = set(groups) - set(GROUPS)
    if unknown:
        raise ValueError(f"unknown feature groups {sorted(unknown)}")
    return [f.name for f in FEATURES if f.group in groups and plan in f.plans]


# ---------------------------------------------------------------- periods


def _periods(day_list: list[date], resolution: str = "market") -> pl.DataFrame:
    """Every period of the given Madrid days: day, delivery_start (UTC), resolution_min.
    `market` uses the day-ahead resolution of the day (hours, then quarters); `hour` hours."""
    frame = pl.DataFrame({"day": sorted(set(day_list))}, schema={"day": pl.Date()})
    local = pl.col("day").cast(pl.Datetime("us")).dt.replace_time_zone(MADRID)
    frame = frame.with_columns(
        start=local.dt.convert_time_zone("UTC"),
        end=pl.col("day")
        .dt.offset_by("1d")
        .cast(pl.Datetime("us"))
        .dt.replace_time_zone(MADRID)
        .dt.convert_time_zone("UTC"),
        resolution_min=pl.when(
            (pl.col("day") >= QUARTER_HOUR_START) & pl.lit(resolution == "market")
        )
        .then(15)
        .otherwise(60)
        .cast(pl.Int16),
    )
    parts = []
    for minutes in (15, 60):
        part = frame.filter(pl.col("resolution_min") == minutes)
        if part.height:
            parts.append(
                part.with_columns(
                    delivery_start=pl.datetime_ranges(
                        "start", "end", interval=f"{minutes}m", closed="left"
                    )
                ).explode("delivery_start")
            )
    out = pl.concat(parts) if parts else frame.with_columns(delivery_start=pl.col("start"))
    return out.select("day", pl.col("delivery_start").cast(UTC_TIME), "resolution_min")


def _clock(column: str = "delivery_start") -> list[pl.Expr]:
    local = pl.col(column).dt.convert_time_zone(MADRID)
    return [local.dt.hour().alias("hour"), local.dt.minute().alias("minute")]


def _decisions(first: date, last: date, plans: tuple[str, ...]) -> pl.DataFrame:
    rows = [(d, p, decision_time(d, p)) for d in days(first, last) for p in plans]
    return pl.DataFrame(
        rows,
        schema={"decision_day": pl.Date(), "plan": pl.String(), "decision_at": UTC_TIME},
        orient="row",
    )


def _around(decisions: pl.DataFrame, offsets: range) -> pl.DataFrame:
    """Each decision with the days `decision_day + offset` (column `day`)."""
    return (
        decisions.join(pl.DataFrame({"_offset": list(offsets)}), how="cross")
        .with_columns(day=pl.col("decision_day") + pl.duration(days=pl.col("_offset")))
        .drop("_offset")
    )


def _known(table: pl.DataFrame, wanted: pl.DataFrame, series: list[str]) -> pl.DataFrame:
    """For each row of `wanted` (decision keys, day, delivery_start, at) the value of each
    series as known at `at`, one column per series."""
    requests = (
        wanted.select("delivery_start", "decision_at")
        .unique()
        .join(pl.DataFrame({"series": series}), how="cross")
    )
    answered = as_of_many(table, requests.rename({"decision_at": "at"})).select(
        "series", "delivery_start", pl.col("at").alias("decision_at"), "value"
    )
    wide = answered.pivot(on="series", index=["delivery_start", "decision_at"], values="value")
    for name in series:
        if name not in wide.columns:
            wide = wide.with_columns(pl.lit(None, pl.Float64).alias(name))
    return wanted.join(wide, on=["delivery_start", "decision_at"], how="left")


def _same_period(
    targets: pl.DataFrame, window: pl.DataFrame, lag: int, names: dict[str, str]
) -> pl.DataFrame:
    """Join to each target row the values of the same Madrid clock period `lag` days before
    its delivery day: `names` maps a column of `window` to the feature it becomes."""
    slots = window.group_by("decision_day", "plan", "day", "hour", "minute").agg(
        [pl.col(source).mean().alias(name) for source, name in names.items()]
    )
    day_info = window.group_by("decision_day", "plan", "day").agg(
        pl.col("resolution_min").first().alias("_res"),
        (pl.col("resolution_min").cast(pl.Int32).sum() / 60).alias("_hours"),
    )
    keyed = targets.with_columns(day=pl.col("delivery_day").dt.offset_by(f"-{lag}d")).join(
        day_info, on=["decision_day", "plan", "day"], how="left"
    )
    keyed = keyed.with_columns(
        # Spring clock change: 02:00 to 03:00 does not exist that day, take 01:00.
        _hour=pl.when((pl.col("_hours") == 23) & (pl.col("hour") == 2))
        .then(1)
        .otherwise(pl.col("hour"))
        .cast(pl.Int8),
        # An hourly day gives its hour to the four quarters.
        _minute=pl.when(pl.col("_res") == 60).then(0).otherwise(pl.col("minute")).cast(pl.Int8),
    )
    joined = keyed.join(
        slots.rename({"hour": "_hour", "minute": "_minute"}).with_columns(
            pl.col("_hour").cast(pl.Int8), pl.col("_minute").cast(pl.Int8)
        ),
        on=["decision_day", "plan", "day", "_hour", "_minute"],
        how="left",
    )
    return joined.drop("day", "_res", "_hours", "_hour", "_minute")


def _time_weighted_mean(column: str) -> pl.Expr:
    """Mean of `column` weighing each period by its length (an hour counts as four
    quarter-hours); null, never NaN, when there is no value."""
    weight = pl.col("resolution_min").cast(pl.Float64).filter(pl.col(column).is_not_null())
    total = weight.sum()
    return (
        pl.when(total > 0)
        .then((pl.col(column) * pl.col("resolution_min").cast(pl.Float64)).sum() / total)
        .otherwise(None)
    )


# ---------------------------------------------------------------- the table


def features(
    table: pl.DataFrame,
    first: date,
    last: date,
    plans: tuple[str, ...] = tuple(PLANS),
) -> pl.DataFrame:
    """The feature table of decision days `first` to `last` for `plans`, from the clean
    `table` as known at each plan's hour. One row per decision day, plan and period of the
    next day; columns KEYS, every feature (all groups) and CONTROLS."""
    if first > last:
        raise ValueError(f"the range starts ({first}) after it ends ({last})")
    decisions = _decisions(first, last, plans)
    delivery_days = [d + timedelta(days=1) for d in days(first, last)]
    targets = (
        _periods(delivery_days)
        .rename({"day": "delivery_day"})
        .with_columns(decision_day=pl.col("delivery_day").dt.offset_by("-1d"))
        .join(decisions, on="decision_day")
        .with_columns(_clock())
    )

    # Prices of D - 6 to D, as known at each plan's hour.
    price_days = days(first - timedelta(days=WEEK - 1), last)
    window = _around(decisions, range(-(WEEK - 1), 1)).join(_periods(price_days), on="day")
    window = _known(table, window, [OMIE_ES.name, ESIOS_PRICE.name, OMIE_PT.name])
    window = window.with_columns(
        *_clock(),
        price=pl.coalesce(OMIE_ES.name, ESIOS_PRICE.name),
        price_pt=pl.col(OMIE_PT.name),
    )
    targets = _same_period(targets, window, 1, {"price": "price_lag1", "price_pt": "price_pt_lag1"})
    targets = _same_period(targets, window, 2, {"price": "price_lag2"})
    targets = _same_period(targets, window, 3, {"price": "price_lag3"})
    targets = _same_period(targets, window, 7, {"price": "price_lag7"})

    today = window.filter(pl.col("day") == pl.col("decision_day"))
    stats = today.group_by("decision_day", "plan").agg(
        price_lag1_mean=_time_weighted_mean("price"),
        price_lag1_min=pl.col("price").min(),
        price_lag1_max=pl.col("price").max(),
        price_lag1_std=pl.col("price").std(),
        spread_es_pt_lag1_mean=(pl.col("price") - pl.col("price_pt")).mean(),
        spread_es_pt_lag1_periods=((pl.col("price") - pl.col("price_pt")).abs() > 0.005).sum(),
        price_source_lag1=pl.when(pl.col(OMIE_ES.name).is_not_null().all())
        .then(pl.lit("omie"))
        .when(pl.col("price").is_not_null().any())
        .then(pl.lit("esios"))
        .otherwise(pl.lit(None, pl.String)),
    )
    week = window.group_by("decision_day", "plan").agg(price_week_mean=_time_weighted_mean("price"))
    targets = targets.join(stats, on=["decision_day", "plan"], how="left").join(
        week, on=["decision_day", "plan"], how="left"
    )

    # REE's forecasts for D and for the delivery day (hourly).
    ree = [REE_DEMAND.name, REE_WIND.name, REE_SOLAR.name, REE_WIND_SOLAR.name]
    hours = _around(decisions, range(2)).join(
        _periods(days(first, last + timedelta(days=1)), "hour"), on="day"
    )
    hours = _known(table, hours, ree).with_columns(*_clock())
    tomorrow = (
        hours.filter(pl.col("day") > pl.col("decision_day"))
        .select(
            "decision_day",
            "plan",
            pl.col("delivery_start").alias("_hour_start"),
            demand_fc=REE_DEMAND.name,
            wind_fc=REE_WIND.name,
            solar_fc=REE_SOLAR.name,
            wind_solar_fc=REE_WIND_SOLAR.name,
        )
        .with_columns(residual_fc=pl.col("demand_fc") - pl.col("wind_fc") - pl.col("solar_fc"))
    )
    daily = tomorrow.group_by("decision_day", "plan").agg(
        residual_fc_mean=pl.col("residual_fc").mean(), residual_fc_max=pl.col("residual_fc").max()
    )
    targets = (
        targets.with_columns(_hour_start=pl.col("delivery_start").dt.truncate("1h"))
        .join(tomorrow, on=["decision_day", "plan", "_hour_start"], how="left")
        .join(daily, on=["decision_day", "plan"], how="left")
        .drop("_hour_start")
    )
    # REE's forecasts for D: hourly, so the hourly lookup (resolution 60) gives each quarter
    # its hour.
    today_fc = hours.filter(pl.col("day") == pl.col("decision_day"))
    targets = _same_period(
        targets,
        today_fc,
        1,
        {
            REE_DEMAND.name: "demand_fc_lag1",
            REE_WIND.name: "wind_fc_lag1",
            REE_SOLAR.name: "solar_fc_lag1",
        },
    )

    # REE's forecasts for D - 6 (LEAR's exogenous inputs one week before, D-045).
    week_ago = _around(decisions, range(-(WEEK - 1), -(WEEK - 2))).join(
        _periods(days(first - timedelta(days=WEEK - 1), last - timedelta(days=WEEK - 1)), "hour"),
        on="day",
    )
    week_ago = _known(table, week_ago, [REE_DEMAND.name, REE_WIND_SOLAR.name]).with_columns(
        *_clock()
    )
    targets = _same_period(
        targets,
        week_ago,
        7,
        {REE_DEMAND.name: "demand_fc_lag7", REE_WIND_SOLAR.name: "wind_solar_fc_lag7"},
    )

    # Gas: the last price known with a delivery day up to D, and 7 delivery days before.
    gas_starts = (
        _periods(days(first - timedelta(days=GAS_WINDOW), last), "hour")
        .group_by("day")
        .agg(pl.col("delivery_start").min())
    )
    gas_days = _around(decisions, range(-GAS_WINDOW, 1)).join(gas_starts, on="day")
    gas_days = _known(table, gas_days, [GAS_PRICE.name])
    priced = gas_days.filter(pl.col(GAS_PRICE.name).is_not_null())
    latest = (
        priced.sort("day")
        .group_by("decision_day", "plan")
        .agg(gas_price=pl.col(GAS_PRICE.name).last(), _gas_day=pl.col("day").last())
    )
    week_before = priced.select("decision_day", "plan", "day", _gas_before=pl.col(GAS_PRICE.name))
    latest = (
        latest.with_columns(day=pl.col("_gas_day").dt.offset_by("-7d"))
        .join(week_before, on=["decision_day", "plan", "day"], how="left")
        .drop("day")
        .with_columns(
            gas_age_days=(pl.col("decision_day") - pl.col("_gas_day"))
            .dt.total_days()
            .cast(pl.Int32),
            gas_change_7d=pl.col("gas_price") - pl.col("_gas_before"),
        )
        .drop("_gas_day", "_gas_before")
    )
    targets = targets.join(latest, on=["decision_day", "plan"], how="left")

    # Calendar and regimes.
    holidays = holiday_frame(delivery_days).rename({"day": "delivery_day"})
    targets = targets.join(holidays, on="delivery_day", how="left").with_columns(
        quarter=(pl.col("minute") // 15).cast(pl.Int8),
        weekday=pl.col("delivery_day").dt.weekday(),
        month=pl.col("delivery_day").dt.month(),
        weekend=pl.col("delivery_day").dt.weekday() >= 6,
        quarter_hour_market=pl.col("delivery_day") >= QUARTER_HOUR_START,
        iberian_exception=pl.col("delivery_day").is_between(*IBERIAN_EXCEPTION),
    )
    order = [*KEYS, *(f.name for f in FEATURES), *CONTROLS]
    return targets.select(order).sort("decision_day", "plan", "delivery_start")
