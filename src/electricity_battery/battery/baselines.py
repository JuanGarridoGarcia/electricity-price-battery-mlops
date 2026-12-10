"""The baseline decision strategies of step 4.2: the euros that every forecast is compared
with (docs/strategies.md).

- `perfect_foresight`: the plan made with the actual prices, the 100 % (D-037).
- `fixed_rule`: no forecast at all (D-063). A table of the mean price of each month and
  Madrid clock hour over the December to November year before the strategy's own year,
  as known the day before that year starts; each day is planned on its month's row.
- `naive`: tomorrow's prices are today's, period by period (F3's daily naive).
- `mean7`: the mean of the last seven days, period by period (D-005).

Each strategy gives a price for every period of the delivery day; the optimiser of step
4.1 plans on it and the plan is settled with the actual (final) prices. The periods of
the test are refused unless the run is the final one (D-039, D-064).
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from electricity_battery.backtest.periods import PERIODS, check_lock
from electricity_battery.battery.model import REFERENCE, Battery
from electricity_battery.battery.optimiser import plan_days, settle
from electricity_battery.clean.calendar import ESIOS_PRICE, OMIE_ES
from electricity_battery.clean.query import as_of, decision_time
from electricity_battery.features.store import recent_prices

STRATEGIES = ("perfect_foresight", "fixed_rule", "naive", "mean7")
MADRID = "Europe/Madrid"
PRICE_COLUMNS = ["delivery_day", "delivery_start", "resolution_min", "price"]


class BaselineError(RuntimeError):
    """A baseline cannot be computed with the data at hand."""


def rule_year(day: date) -> tuple[date, date]:
    """The December to November year whose prices make the fixed rule's table for
    delivery day `day`: the one before the year `day` belongs to."""
    start = day.year if day.month == 12 else day.year - 1  # December of `day`'s own year
    return date(start - 1, 12, 1), date(start, 11, 30)


def rule_table(table: pl.DataFrame, first: date, last: date, at: datetime) -> pl.DataFrame:
    """Mean price of each month and Madrid clock hour of delivery days `first` to `last`, as
    known at `at` (OMIE's price, ESIOS's where OMIE's is missing): columns month, hour,
    price. Refused unless all 12 x 24 cells have a price."""
    known = as_of(
        table.filter(pl.col("delivery_day").is_between(first, last)),
        at,
        [OMIE_ES.name, ESIOS_PRICE.name],
    )
    wide = known.pivot(on="series", index="delivery_start", values="value")
    for name in (OMIE_ES.name, ESIOS_PRICE.name):
        if name not in wide.columns:
            wide = wide.with_columns(pl.lit(None, pl.Float64).alias(name))
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    cells = (
        wide.with_columns(
            price=pl.coalesce(OMIE_ES.name, ESIOS_PRICE.name),
            month=local.dt.month(),
            hour=local.dt.hour(),
        )
        .drop_nulls("price")
        .group_by("month", "hour")
        .agg(pl.col("price").mean())
        .sort("month", "hour")
    )
    if cells.height != 12 * 24:
        raise BaselineError(
            f"the fixed rule needs a price for every month and hour of {first} to {last}; "
            f"{12 * 24 - cells.height} of the 288 cells are empty"
        )
    return cells


def _periods(actual: pl.DataFrame) -> pl.DataFrame:
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    return actual.select("delivery_day", "delivery_start", "resolution_min").with_columns(
        month=local.dt.month(), hour=local.dt.hour()
    )


def fixed_rule_prices(table: pl.DataFrame, actual: pl.DataFrame, plan: str) -> pl.DataFrame:
    """The fixed rule's price for every period of `actual` (its delivery days): the row of
    the period's month and hour in the table of its rule year (D-063)."""
    periods = _periods(actual).with_columns(
        rule_start=pl.col("delivery_day").map_elements(
            lambda d: rule_year(d)[0], return_dtype=pl.Date
        )
    )
    parts = []
    for (start,), part in periods.group_by("rule_start", maintain_order=True):
        first, last = start, date(start.year + 1, 11, 30)
        # Known the day before the strategy's own year starts, at the plan's hour.
        cells = rule_table(table, first, last, decision_time(last, plan))
        parts.append(part.join(cells, on=["month", "hour"], how="left"))
    return pl.concat(parts).sort("delivery_start").select(PRICE_COLUMNS)


def recent_mean_prices(
    table: pl.DataFrame, actual: pl.DataFrame, plan: str, lags: int
) -> pl.DataFrame:
    """The mean of the same period on the last `lags` days (1: the naive, 7: the 7-day
    mean), as known at the decision time of `plan`, for every period of `actual`."""
    delivery_days: list[date] = actual["delivery_day"].unique().sort().to_list()
    first, last = delivery_days[0] - timedelta(days=1), delivery_days[-1] - timedelta(days=1)
    recent = recent_prices(table, first, last, plan)
    columns = [f"price_lag{k}" for k in range(1, lags + 1)]
    prices = recent.select(
        "delivery_start", price=pl.mean_horizontal(columns) if lags > 1 else pl.col(columns[0])
    )
    out = _periods(actual).join(prices, on="delivery_start", how="left")
    if out["price"].null_count():
        missing = out.filter(pl.col("price").is_null())["delivery_day"].unique().sort()
        raise BaselineError(f"no recent prices known for the days {missing.to_list()}")
    return out.select(PRICE_COLUMNS)


def actual_prices(table: pl.DataFrame, first: date, last: date) -> pl.DataFrame:
    """The final OMIE price of every period of delivery days `first` to `last`: what the
    battery is paid with (as the backtest scores, T-93)."""
    prices = (
        table.filter(
            (pl.col("series") == OMIE_ES.name) & pl.col("delivery_day").is_between(first, last)
        )
        .sort("delivery_start", "known_at", "revision")
        .unique(subset=["delivery_start"], keep="last", maintain_order=True)
        .select("delivery_day", "delivery_start", "resolution_min", price="value")
    )
    expected = (last - first).days + 1
    if prices["delivery_day"].n_unique() != expected:
        raise BaselineError(f"OMIE's prices are missing for some days of {first} to {last}")
    return prices


@dataclass(frozen=True)
class BaselineRun:
    """Euros per day and strategy (`days`), the plans per period (`plans`) and a summary per
    strategy (`summary`). `use` says what the period may be used for (D-039)."""

    days: pl.DataFrame
    plans: pl.DataFrame
    summary: pl.DataFrame
    period: str
    use: str


def period_use(first: date, last: date) -> tuple[str, str]:
    """The name of the backtest period that is exactly `first` to `last`, and its use."""
    for period in PERIODS.values():
        if (period.first, period.last) == (first, last):
            return period.name, period.use
    return "custom", "custom range"


def summarise(days: pl.DataFrame) -> pl.DataFrame:
    """One row per strategy: days, mean euros per day, capture rate (total euros / total
    maximum), mean cycles, share of days that lose money, worst day."""
    return (
        days.group_by("strategy", maintain_order=True)
        .agg(
            days=pl.len(),
            euros_per_day=pl.col("euros").mean(),
            capture_rate=pl.col("euros").sum() / pl.col("max_euros").sum(),
            cycles_per_day=pl.col("cycles").mean(),
            losing_days=(pl.col("euros") < -1e-6).mean(),
            worst_day=pl.col("euros").min(),
        )
        .sort(pl.col("strategy").replace_strict(STRATEGIES, list(range(len(STRATEGIES)))))
    )


def run_baselines(
    table: pl.DataFrame,
    first: date,
    last: date,
    plan: str = "official",
    battery: Battery = REFERENCE,
    *,
    final: bool = False,
) -> BaselineRun:
    """Every baseline strategy over delivery days `first` to `last` of the clean `table`.
    The test period is refused without `final` (D-039, D-064)."""
    check_lock(first, last, final=final)
    actual = actual_prices(table, first, last)
    forecasts = {
        "perfect_foresight": actual,
        "fixed_rule": fixed_rule_prices(table, actual, plan),
        "naive": recent_mean_prices(table, actual, plan, 1),
        "mean7": recent_mean_prices(table, actual, plan, 7),
    }
    day_parts, plan_parts = [], []
    for name in STRATEGIES:
        result = plan_days(forecasts[name], actual, battery)
        day_parts.append(result.days.with_columns(strategy=pl.lit(name)))
        plan_parts.append(result.plans.with_columns(strategy=pl.lit(name)))
    days = pl.concat(day_parts).select("strategy", pl.exclude("strategy"))
    name, use = period_use(first, last)
    return BaselineRun(
        days=days,
        plans=pl.concat(plan_parts).select("strategy", pl.exclude("strategy")),
        summary=summarise(days),
        period=name,
        use=use,
    )


def save(run: BaselineRun, folder: Path, plan: str, data_version: str) -> Path:
    """Write a run to `folder/<period>_<plan>/`: days.parquet, plans.parquet and
    summary.json (the summary with the period, its use, the plan and the data version)."""
    target = folder / f"{run.period}_{plan}"
    target.mkdir(parents=True, exist_ok=True)
    run.days.write_parquet(target / "days.parquet")
    run.plans.write_parquet(target / "plans.parquet")
    summary = {
        "period": run.period,
        "use": run.use,
        "plan": plan,
        "data_version": data_version,
        "first": str(run.days["delivery_day"].min()),
        "last": str(run.days["delivery_day"].max()),
        "strategies": run.summary.to_dicts(),
    }
    (target / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return target


def resettle(plans: pl.DataFrame, battery: Battery = REFERENCE) -> pl.DataFrame:
    """The euros of each strategy and day recomputed from stored plans and their actual
    prices (test T-202; step 4.3 builds on it)."""
    rows = []
    for (strategy, day), part in plans.sort("delivery_start").group_by(
        "strategy", "delivery_day", maintain_order=True
    ):
        euros = settle(
            part["actual_price"].to_numpy(),
            part["charge_mw"].to_numpy(),
            part["discharge_mw"].to_numpy(),
            part["resolution_min"][0] / 60,
            battery,
        )
        rows.append((strategy, day, euros))
    return pl.DataFrame(
        rows,
        schema={"strategy": pl.String(), "delivery_day": pl.Date(), "euros": pl.Float64()},
        orient="row",
    )
