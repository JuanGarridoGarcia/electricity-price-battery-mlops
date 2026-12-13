"""Step 4.4: does planning on the price scenarios earn more euros than planning on the point
forecast? (docs/uncertainty.md, D-067).

For each day with scenarios (the 100 days of D-055 drawn over the calibrated ranges of
D-054), the scenario optimiser of `optimiser.optimise_scenarios` chooses one plan for a
grid of risk weights: 0 maximises the mean over the scenarios, 1 the mean of the worst 10 %
of them (CVaR). Every plan is settled with the actual prices, beside the plan of the point
forecast the scenarios were drawn around and the perfect-foresight ceiling, and compared
with the point plan on the same days with the block bootstrap of step 4.3.

D-067 keeps the point forecast in production; this is the experiment that says what the
scenarios are worth. A day without scenarios (the first 28 days of a calibration window
have none) leaves the comparison and is counted (T-226).
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from electricity_battery.backtest.periods import check_lock
from electricity_battery.battery import baselines, euros
from electricity_battery.battery.model import Battery
from electricity_battery.battery.optimiser import (
    ALPHA,
    Plan,
    optimise,
    optimise_scenarios,
    settle,
    tail_mean,
)

RISKS = (0.0, 0.1, 0.3, 0.5, 0.7, 1.0)
POINT = "point"
SOURCE = "combination_with_mlp"  # the candidate of F3 (D-053), calibrated in step 3.5


class UncertaintyError(RuntimeError):
    """The scenarios cannot be compared with the runs at hand."""


def strategy_name(risk: float) -> str:
    """How a risk weight is named in the tables: risk_0.0 is the mean over the scenarios."""
    return f"risk_{risk:.1f}"


def scenario_tables(folder: Path) -> dict[date, pl.DataFrame]:
    """The scenarios of a finished calibrated run, by delivery day: columns scenario,
    delivery_start, price."""
    if not (folder / "summary.json").exists():
        raise UncertaintyError(f"{folder.name} has not finished: no summary.json")
    out = {}
    for path in sorted((folder / "scenarios").glob("*.parquet")):
        table = pl.read_parquet(path)
        out[date.fromisoformat(path.stem)] = table.select("scenario", "delivery_start", "price")
    if not out:
        raise UncertaintyError(f"{folder.name} has no scenarios")
    return out


def scenario_matrix(scenarios: pl.DataFrame, periods: pl.Series, day: date) -> np.ndarray:
    """The scenarios of a day as a table, one row per scenario and one column per period of
    `periods` (the day's actual periods, in order). Missing periods, extra periods or
    prices that are not numbers are an error, not a guess (T-226)."""
    wanted = periods.to_list()
    rows = []
    for (_,), part in scenarios.sort("scenario", "delivery_start").group_by(
        "scenario", maintain_order=True
    ):
        if part["delivery_start"].to_list() != wanted:
            raise UncertaintyError(
                f"{day}: a scenario has {part.height} periods that are not the day's {len(wanted)}"
            )
        rows.append(part["price"].to_numpy())
    table = np.vstack(rows).astype(float)
    if not np.isfinite(table).all():
        raise UncertaintyError(f"{day}: a scenario has a price that is not a number")
    return table


@dataclass(frozen=True)
class UncertaintyRun:
    """Euros per battery, strategy and day (`days`), the plans per period (`plans`), the days
    left out for lack of scenarios or point forecast (`excluded`), and the runs used."""

    days: pl.DataFrame
    plans: pl.DataFrame
    excluded: dict[str, list[str]]
    sources: dict[str, str]
    period: str
    use: str
    risks: tuple[float, ...]
    alpha: float


DAY_SCHEMA = {
    "battery": pl.String(),
    "strategy": pl.String(),
    "risk": pl.Float64(),
    "delivery_day": pl.Date(),
    "euros": pl.Float64(),
    "max_euros": pl.Float64(),
    "planned_mean": pl.Float64(),
    "planned_cvar": pl.Float64(),
    "cycles": pl.Float64(),
}


def run_uncertainty(
    table: pl.DataFrame,
    first: date,
    last: date,
    point: pl.DataFrame,
    scenarios: Mapping[date, pl.DataFrame],
    batteries: Mapping[str, Battery] = euros.BATTERIES,
    risks: Sequence[float] = RISKS,
    alpha: float = ALPHA,
    *,
    sources: Mapping[str, str] | None = None,
    final: bool = False,
) -> UncertaintyRun:
    """The point plan and one scenario plan per risk weight for every day of `first` to
    `last` that has scenarios and a complete point forecast, for each battery, settled with
    the actual prices. The test period is refused without `final` (D-039)."""
    check_lock(first, last, final=final)
    actual = baselines.actual_prices(table, first, last)
    days_all = actual["delivery_day"].unique().sort().to_list()
    no_scenarios = [d for d in days_all if d not in scenarios]
    incomplete = euros.incomplete_days({POINT: point}, actual)[POINT]
    left_out = set(no_scenarios) | set(incomplete)
    actual = actual.filter(~pl.col("delivery_day").is_in(sorted(left_out)))
    if actual.is_empty():
        raise UncertaintyError(f"no day of {first} to {last} has scenarios and a point forecast")
    forecast = actual.select("delivery_start").join(
        point.select("delivery_start", "price"), on="delivery_start", how="left"
    )["price"]
    actual = actual.with_columns(point_price=forecast)
    day_rows, plan_parts = [], []
    for (day,), part in actual.sort("delivery_start").group_by("delivery_day", maintain_order=True):
        dt = part["resolution_min"][0] / 60
        real = part["price"].to_numpy()
        matrix = scenario_matrix(scenarios[day], part["delivery_start"], day)
        for name, battery in batteries.items():
            best = optimise(real, dt, battery).euros
            point_plan = optimise(part["point_price"].to_numpy(), dt, battery)
            at_point = np.array(
                [
                    settle(row, point_plan.charge, point_plan.discharge, dt, battery)
                    for row in matrix
                ]
            )
            chosen: list[tuple[str, float | None, Plan, np.ndarray]] = [
                (POINT, None, point_plan, at_point)
            ]
            for risk in risks:
                found = optimise_scenarios(matrix, dt, battery, risk, alpha)
                chosen.append((strategy_name(risk), risk, found.plan, found.scenario_euros))
            for strategy, weight, plan, at_scenarios in chosen:
                euros_real = settle(real, plan.charge, plan.discharge, dt, battery)
                day_rows.append(
                    (
                        name,
                        strategy,
                        weight,
                        day,
                        euros_real,
                        best,
                        float(at_scenarios.mean()),
                        tail_mean(at_scenarios, alpha),
                        plan.cycles,
                    )
                )
                plan_parts.append(
                    part.select("delivery_day", "delivery_start", "resolution_min").with_columns(
                        battery=pl.lit(name),
                        strategy=pl.lit(strategy),
                        actual_price=pl.Series(real),
                        charge_mw=pl.Series(plan.charge),
                        discharge_mw=pl.Series(plan.discharge),
                    )
                )
    name, use = baselines.period_use(first, last)
    front = ["battery", "strategy"]
    return UncertaintyRun(
        days=pl.DataFrame(day_rows, schema=DAY_SCHEMA, orient="row").sort(
            "battery", "strategy", "delivery_day"
        ),
        plans=pl.concat(plan_parts).select(*front, pl.exclude(front)),
        excluded={
            "no scenarios": [str(d) for d in no_scenarios],
            "point forecast incomplete": [str(d) for d in incomplete],
        },
        sources=dict(sources or {}),
        period=name,
        use=use,
        risks=tuple(risks),
        alpha=alpha,
    )


def summarise(run: UncertaintyRun) -> pl.DataFrame:
    """One row per battery and strategy: euros per day, capture of the ceiling, the mean of
    the worst 10 % of days, the worst day, cycles, and what the plans expected over the
    scenarios (mean and CVaR, averaged over days)."""
    rows = []
    for (battery, strategy), part in run.days.group_by("battery", "strategy", maintain_order=True):
        values = part["euros"].to_numpy()
        rows.append(
            {
                "battery": battery,
                "strategy": strategy,
                "risk": part["risk"][0],
                "days": part.height,
                "euros_per_day": float(values.mean()),
                "capture_rate": float(values.sum() / part["max_euros"].to_numpy().sum()),
                "worst_tenth_days": tail_mean(values, 0.1),
                "worst_day": float(values.min()),
                "cycles_per_day": float(part["cycles"].to_numpy().mean()),
                "planned_mean": float(part["planned_mean"].to_numpy().mean()),
                "planned_cvar": float(part["planned_cvar"].to_numpy().mean()),
            }
        )
    order = {POINT: -1.0}
    return pl.DataFrame(rows).sort(
        "battery",
        pl.col("strategy").replace_strict(order, default=0.0, return_dtype=pl.Float64),
        "risk",
    )


def report(run: UncertaintyRun) -> dict[str, object]:
    """Everything docs/uncertainty.md shows, as one JSON-ready dictionary."""
    batteries = run.days["battery"].unique(maintain_order=True).to_list()
    pairs = [
        euros.paired(run.days, strategy_name(risk), POINT, battery)
        for battery in batteries
        for risk in run.risks
    ]
    paired = []
    for battery, pair in zip([b for b in batteries for _ in run.risks], pairs, strict=True):
        paired.append({"battery": battery, **pair.__dict__, "clear": pair.clear})
    return {
        "period": run.period,
        "use": run.use,
        "first": str(run.days["delivery_day"].min()),
        "last": str(run.days["delivery_day"].max()),
        "days": run.days["delivery_day"].n_unique(),
        "excluded_days": {k: len(v) for k, v in run.excluded.items()},
        "sources": run.sources,
        "risks": list(run.risks),
        "alpha": run.alpha,
        "strategies": summarise(run).to_dicts(),
        "paired": paired,
        "block_days": euros.BLOCK_DAYS,
        "draws": euros.DRAWS,
        "seed": euros.SEED,
    }


def save(run: UncertaintyRun, folder: Path, plan: str, window: int, data_version: str) -> Path:
    """Write a run to `folder/<period>_<plan>_w<window>/`: days.parquet, plans.parquet and
    summary.json (written last: the run is finished when it is there, D-065)."""
    target = folder / f"{run.period}_{plan}_w{window}"
    target.mkdir(parents=True, exist_ok=True)
    run.days.write_parquet(target / "days.parquet")
    run.plans.write_parquet(target / "plans.parquet")
    summary = {
        "plan": plan,
        "window": window,
        "data_version": data_version,
        "excluded": run.excluded,
        **report(run),
    }
    text = json.dumps(summary, indent=2, default=str) + "\n"
    (target / "summary.json").write_text(text, encoding="utf-8")
    return target
