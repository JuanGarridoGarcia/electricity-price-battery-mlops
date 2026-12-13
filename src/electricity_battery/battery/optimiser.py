"""The daily battery optimiser of step 4.1: prices in, plan out (D-062).

The linear programme of docs/battery.md, section 2, written with HiGHS's own modelling
layer (`highspy`). For each period t of length `dt` hours: power bought `c_t` and
delivered `d_t` (MW, grid side) and energy stored `s_t` (MWh) at its end:

    maximise   sum_t [sale_t * d_t - price_t * c_t - degradation * d_t] * dt
    subject to s_t = s_{t-1} + eta * c_t * dt - d_t * dt / eta,   s_0 = 0 (empty at 00:00)
               0 <= c_t, d_t <= power,  0 <= s_t <= energy,  s_last = 0
               sum_t d_t * dt / eta <= cycles * energy

where `sale_t` is the price net of the sales tax when the price is positive (D-006). The
plan is chosen with the prices given (a forecast, or the actual prices for perfect
foresight) and its euros are always settled with the actual prices (`settle`).

Charging and discharging in the same period only pays below about -110 EUR/MWh with the
reference battery (docs/battery.md, section 6); `Plan.simultaneous_periods` counts it.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import highspy
import numpy as np
import polars as pl

from electricity_battery.battery.model import REFERENCE, Battery

TIME_LIMIT_S = 10.0  # a day takes milliseconds (T-192); this only stops a runaway solve
FLOW_TOL = 1e-6  # MW: below this a flow counts as zero
ALPHA = 0.1  # step 4.4: the worst 10 % of scenarios (D-067)
PRICE_COLUMNS = ("delivery_day", "delivery_start", "resolution_min", "price")


@dataclass(frozen=True)
class Plan:
    """A day's plan: MW bought and delivered and MWh stored at the end of each period.
    `euros` are the euros at the prices the plan was chosen with."""

    euros: float
    charge: np.ndarray
    discharge: np.ndarray
    stored: np.ndarray
    dt: float
    battery: Battery = REFERENCE

    @property
    def cycles(self) -> float:
        """Equivalent full cycles, counted on the battery side."""
        return float(self.discharge.sum() * self.dt / self.battery.eta / self.battery.energy_mwh)

    @property
    def bought_mwh(self) -> float:
        return float(self.charge.sum() * self.dt)

    @property
    def delivered_mwh(self) -> float:
        return float(self.discharge.sum() * self.dt)

    @property
    def simultaneous_periods(self) -> int:
        """Periods that charge and discharge at once (only pays at very negative prices)."""
        return int((np.minimum(self.charge, self.discharge) > FLOW_TOL).sum())


def _prices(prices: np.ndarray | list[float]) -> np.ndarray:
    price = np.asarray(prices, dtype=float)
    if price.ndim != 1 or len(price) == 0 or not np.isfinite(price).all():
        raise ValueError("prices must be a non-empty list of numbers, one per period")
    return price


def sale_prices(prices: np.ndarray, battery: Battery = REFERENCE) -> np.ndarray:
    """What a MWh sold earns in each period: the price, less the tax when it is positive."""
    return np.where(prices > 0, prices * (1 - battery.sales_tax), prices)


def settle(
    prices: np.ndarray | list[float],
    charge: np.ndarray,
    discharge: np.ndarray,
    dt: float,
    battery: Battery = REFERENCE,
) -> float:
    """The euros of a plan at the given prices (docs/battery.md, section 2)."""
    price = _prices(prices)
    sold = sale_prices(price, battery) * discharge
    return float(((sold - price * charge - battery.degradation_eur_per_mwh * discharge) * dt).sum())


def _programme(n: int, dt: float, battery: Battery) -> tuple[highspy.Highs, Any, Any, Any]:
    """The battery's side of the linear programme, the same for every way of choosing a plan
    (one formulation, T-194, T-225): `n` periods of `dt` hours, flows and stored energy
    within the battery's limits, empty at the start and end of the day, the cycle cap."""
    if not dt > 0:
        raise ValueError("dt must be above 0 hours")
    eta = battery.eta
    h = highspy.Highs()  # type: ignore[no-untyped-call]  # highspy has no annotations here
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", TIME_LIMIT_S)
    c = h.addVariables(n, lb=0.0, ub=battery.power_mw, out_array=True)
    d = h.addVariables(n, lb=0.0, ub=battery.power_mw, out_array=True)
    s = h.addVariables(n, lb=0.0, ub=battery.energy_mwh, out_array=True)
    h.addConstr(s[0] == eta * dt * c[0] - dt / eta * d[0])  # empty at 00:00
    if n > 1:
        h.addConstrs(s[1:] == s[:-1] + eta * dt * c[1:] - dt / eta * d[1:])
    h.addConstr(s[n - 1] == 0)  # empty at the end of the day (D-010)
    h.addConstr(h.qsum(d) * (dt / eta) <= battery.max_discharge_mwh)  # cycle cap (D-011)
    return h, c, d, s


def _earnings(
    h: highspy.Highs, price: np.ndarray, c: Any, d: Any, dt: float, battery: Battery
) -> Any:
    """The day's euros at `price` as an expression of the flows (what `settle` computes)."""
    sale = sale_prices(price, battery)
    return h.qsum((sale - battery.degradation_eur_per_mwh) * dt * d) - h.qsum(price * dt * c)


def _solved(h: highspy.Highs, c: Any, d: Any, s: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    status = h.getModelStatus()
    if status != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"the battery programme was not solved: {h.modelStatusToString(status)}")
    charge, discharge, stored = (np.clip(np.asarray(h.vals(v)), 0.0, None) for v in (c, d, s))
    return charge, discharge, stored


def optimise(prices: np.ndarray | list[float], dt: float, battery: Battery = REFERENCE) -> Plan:
    """The best plan of one day for the `prices` given, each period `dt` hours long (0.25 from
    1 October 2025, 1.0 before)."""
    price = _prices(prices)
    h, c, d, s = _programme(len(price), dt, battery)
    h.maximize(_earnings(h, price, c, d, dt, battery))
    charge, discharge, stored = _solved(h, c, d, s)
    euros = settle(price, charge, discharge, dt, battery)
    return Plan(euros, charge, discharge, stored, dt, battery)


def tail_mean(values: np.ndarray | list[float], alpha: float = ALPHA) -> float:
    """The mean of the worst `alpha` share of equally likely `values` (the CVaR of euros at
    level `alpha`): with 100 values and alpha 0.1, the mean of the 10 lowest. When
    alpha times their number is not whole, the next value counts in part."""
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be above 0 and at most 1")
    ordered = np.sort(np.asarray(values, dtype=float))
    k = alpha * len(ordered)
    whole = int(np.floor(k + 1e-9))
    total = ordered[:whole].sum()
    if whole < len(ordered) and k - whole > 1e-9:
        total += (k - whole) * ordered[whole]
    return float(total / k)


@dataclass(frozen=True)
class ScenarioPlan:
    """A day's single plan chosen over price scenarios (step 4.4, D-067): the plan (whose
    `euros` are its mean over the scenarios), its euros in each scenario, their mean of the
    worst `alpha` share (`cvar`), the risk weight it was chosen with and the solver's
    objective."""

    plan: Plan
    scenario_euros: np.ndarray
    cvar: float
    risk: float
    alpha: float
    objective: float


def _scenarios(scenarios: np.ndarray | list[list[float]]) -> np.ndarray:
    table = np.asarray(scenarios, dtype=float)
    if table.ndim != 2 or table.shape[0] == 0 or table.shape[1] == 0:
        raise ValueError(
            "scenarios must be a table of prices: one row per scenario, one column per period"
        )
    if not np.isfinite(table).all():
        raise ValueError("scenarios must be numbers, with no gaps")
    return table


def optimise_scenarios(
    scenarios: np.ndarray | list[list[float]],
    dt: float,
    battery: Battery = REFERENCE,
    risk: float = 0.0,
    alpha: float = ALPHA,
) -> ScenarioPlan:
    """One plan for the day chosen over equally likely price `scenarios` (one row each):

        maximise (1 - risk) * mean_k E_k + risk * CVaR_alpha(E)

    where E_k are the plan's euros in scenario k and CVaR_alpha the mean of the worst
    `alpha` share of them, written as a linear programme (Rockafellar and Uryasev, 2000):
    z - sum_k u_k / (alpha * S) with u_k >= z - E_k, u_k >= 0. With `risk` 0 it is the
    plan of the mean scenario (the euros are linear in the prices); with 1 it only looks at
    the bad scenarios. The battery's limits are those of `optimise` (T-225)."""
    table = _scenarios(scenarios)
    if not 0 <= risk <= 1:
        raise ValueError("risk must be between 0 and 1")
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be above 0 and at most 1")
    count, n = table.shape
    h, c, d, s = _programme(n, dt, battery)
    each = [_earnings(h, row, c, d, dt, battery) for row in table]
    mean = h.qsum(each) * (1.0 / count) if count > 1 else each[0]
    if risk > 0:
        z = h.addVariable(lb=-highspy.kHighsInf, ub=highspy.kHighsInf)
        u = h.addVariables(count, lb=0.0, out_array=True)
        for k in range(count):
            h.addConstr(u[k] >= z - each[k])
        cvar = z - h.qsum(u) * (1.0 / (alpha * count))
        h.maximize(mean * (1 - risk) + cvar * risk if risk < 1 else cvar)
    else:
        h.maximize(mean)
    charge, discharge, stored = _solved(h, c, d, s)
    euros = np.array([settle(row, charge, discharge, dt, battery) for row in table])
    plan = Plan(float(euros.mean()), charge, discharge, stored, dt, battery)
    objective = float(h.getInfo().objective_function_value)
    return ScenarioPlan(plan, euros, tail_mean(euros, alpha), risk, alpha, objective)


def _days(prices: pl.DataFrame, name: str) -> Iterator[tuple[date, pl.DataFrame, float]]:
    """Each delivery day of a price table, in order, with its period length in hours."""
    missing = [c for c in PRICE_COLUMNS if c not in prices.columns]
    if missing:
        raise ValueError(f"{name} prices lack the columns {missing}")
    price = prices["price"]
    if price.null_count() or not price.cast(pl.Float64).is_finite().all():
        raise ValueError(f"{name} prices must be numbers, one per period")
    if prices["delivery_start"].is_duplicated().any():
        raise ValueError(f"{name} prices repeat a period")
    ordered = prices.sort("delivery_start")
    for (day,), part in ordered.group_by("delivery_day", maintain_order=True):
        resolutions = part["resolution_min"].unique().to_list()
        if len(resolutions) != 1:
            raise ValueError(f"{day}: periods of different lengths {resolutions}")
        yield day, part, resolutions[0] / 60


def daily_maximum(prices: pl.DataFrame, battery: Battery = REFERENCE) -> pl.DataFrame:
    """Perfect foresight for every delivery day of `prices` (columns delivery_day,
    delivery_start, resolution_min, price): day, euros, MWh bought and delivered, cycles."""
    rows = []
    for day, part, dt in _days(prices, "actual"):
        plan = optimise(part["price"].to_numpy(), dt, battery)
        rows.append((day, plan.euros, plan.bought_mwh, plan.delivered_mwh, plan.cycles))
    return pl.DataFrame(
        rows,
        schema={
            "delivery_day": pl.Date(),
            "euros": pl.Float64(),
            "bought_mwh": pl.Float64(),
            "delivered_mwh": pl.Float64(),
            "cycles": pl.Float64(),
        },
        orient="row",
    )


@dataclass(frozen=True)
class DayResults:
    """The result of planning every day with a forecast and settling it with the actual
    prices: one row per day (`days`) and one per period (`plans`)."""

    days: pl.DataFrame
    plans: pl.DataFrame


def plan_days(
    forecast: pl.DataFrame, actual: pl.DataFrame, battery: Battery = REFERENCE
) -> DayResults:
    """Plan each delivery day with the `forecast` prices and settle it with the `actual`
    ones; both tables have the columns delivery_day, delivery_start, resolution_min, price
    and must cover the same periods. Each day also gets its perfect-foresight maximum and
    its capture rate (euros / maximum, empty when the maximum is 0)."""
    keys = ["delivery_day", "delivery_start", "resolution_min"]
    days_f, days_a = list(_days(forecast, "forecast")), list(_days(actual, "actual"))
    same = len(days_f) == len(days_a) and all(
        f[1].select(keys).equals(a[1].select(keys)) for f, a in zip(days_f, days_a, strict=True)
    )
    if not same:
        raise ValueError("forecast and actual prices do not cover the same periods")
    if not days_a:
        raise ValueError("there are no days to plan")
    day_rows, plan_parts = [], []
    for (day, part_f, dt), (_, part_a, _) in zip(days_f, days_a, strict=True):
        actual_price = part_a["price"].to_numpy()
        plan = optimise(part_f["price"].to_numpy(), dt, battery)
        best = optimise(actual_price, dt, battery)
        euros = settle(actual_price, plan.charge, plan.discharge, dt, battery)
        capture = euros / best.euros if best.euros > 1e-9 else None
        day_rows.append(
            (
                day,
                euros,
                best.euros,
                capture,
                plan.euros,
                plan.bought_mwh,
                plan.delivered_mwh,
                plan.cycles,
                plan.simultaneous_periods,
            )
        )
        plan_parts.append(
            part_f.select(
                "delivery_day", "delivery_start", "resolution_min", forecast_price="price"
            ).with_columns(
                actual_price=pl.Series(actual_price),
                charge_mw=pl.Series(plan.charge),
                discharge_mw=pl.Series(plan.discharge),
                stored_mwh=pl.Series(plan.stored),
            )
        )
    days = pl.DataFrame(
        day_rows,
        schema={
            "delivery_day": pl.Date(),
            "euros": pl.Float64(),
            "max_euros": pl.Float64(),
            "capture_rate": pl.Float64(),
            "planned_euros": pl.Float64(),
            "bought_mwh": pl.Float64(),
            "delivered_mwh": pl.Float64(),
            "cycles": pl.Float64(),
            "simultaneous_periods": pl.Int64(),
        },
        orient="row",
    )
    return DayResults(days, pl.concat(plan_parts))
