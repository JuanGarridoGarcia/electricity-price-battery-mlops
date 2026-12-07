"""The most a battery could earn in a day: its plan chosen with the actual prices
(perfect foresight, D-037). It is the 100 % that any forecast is measured against.

The linear programme is the one of docs/battery.md, section 2, solved with HiGHS. For each
period t of length `dt` hours: power bought `c_t` and delivered `d_t` (MW, grid side) and
energy stored `s_t` (MWh) at its end:

    maximise   sum_t [price_t * (d_t - c_t) - DEGRADATION * d_t] * dt
    subject to s_t = s_{t-1} + ETA * c_t * dt - d_t * dt / ETA,   s_0 = 0 (empty at 00:00)
               0 <= c_t, d_t <= POWER,  0 <= s_t <= ENERGY,  s_last = 0
               sum_t d_t * dt / ETA <= CYCLES * ENERGY

Step 4.1 builds the daily optimiser on this function: it chooses the plan with forecast
prices and settles it with the actual ones (`settle`).
"""

import math
from dataclasses import dataclass
from datetime import date

import highspy
import numpy as np
import polars as pl

POWER = 1.0  # MW, charge and discharge (D-008)
ENERGY = 2.0  # MWh usable (D-008)
ROUND_TRIP = 0.88  # (D-009)
ETA = math.sqrt(ROUND_TRIP)  # one way, on charge and on discharge
DEGRADATION = 15.0  # EUR per MWh delivered to the grid (D-009)
CYCLES = 2.0  # equivalent full cycles per day, battery side (D-011)


@dataclass(frozen=True)
class Plan:
    """A day's plan: MW bought and delivered and MWh stored at the end of each period."""

    euros: float
    charge: np.ndarray
    discharge: np.ndarray
    stored: np.ndarray
    dt: float

    @property
    def cycles(self) -> float:
        """Equivalent full cycles, counted on the battery side."""
        return float(self.discharge.sum() * self.dt / ETA / ENERGY)

    @property
    def bought_mwh(self) -> float:
        return float(self.charge.sum() * self.dt)

    @property
    def delivered_mwh(self) -> float:
        return float(self.discharge.sum() * self.dt)


def settle(prices: np.ndarray, charge: np.ndarray, discharge: np.ndarray, dt: float) -> float:
    """The euros of a plan at the given prices (docs/battery.md, section 2)."""
    return float(((prices * (discharge - charge) - DEGRADATION * discharge) * dt).sum())


def _programme(prices: np.ndarray, dt: float) -> highspy.HighsLp:
    n = len(prices)
    lp = highspy.HighsLp()
    lp.num_col_ = 3 * n  # c_0..c_n-1, d_0..d_n-1, s_0..s_n-1
    lp.num_row_ = n + 1  # n energy balances, then the cycle cap
    lp.sense_ = highspy.ObjSense.kMinimize
    lp.col_cost_ = np.concatenate([prices * dt, -(prices - DEGRADATION) * dt, np.zeros(n)])
    lp.col_lower_ = np.zeros(3 * n)
    upper = np.concatenate([np.full(2 * n, POWER), np.full(n, ENERGY)])
    upper[-1] = 0.0  # empty at the end of the day
    lp.col_upper_ = upper
    lp.row_lower_ = np.concatenate([np.zeros(n), [-highspy.kHighsInf]])
    lp.row_upper_ = np.concatenate([np.zeros(n), [CYCLES * ENERGY]])

    starts, index, value = [0], [], []
    for t in range(n):  # c_t: energy balance of t
        index.append(t)
        value.append(-ETA * dt)
        starts.append(len(index))
    for t in range(n):  # d_t: energy balance of t and the cycle cap
        index += [t, n]
        value += [dt / ETA, dt / ETA]
        starts.append(len(index))
    for t in range(n):  # s_t: + in the balance of t, - in that of t + 1
        index.append(t)
        value.append(1.0)
        if t + 1 < n:
            index.append(t + 1)
            value.append(-1.0)
        starts.append(len(index))
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = np.array(starts, dtype=np.int32)
    lp.a_matrix_.index_ = np.array(index, dtype=np.int32)
    lp.a_matrix_.value_ = np.array(value)
    return lp


def perfect_foresight(prices: np.ndarray | list[float], dt: float) -> Plan:
    """The best plan of one day with its actual `prices`, each period `dt` hours long
    (0.25 from 1 October 2025, 1.0 before)."""
    price = np.asarray(prices, dtype=float)
    if price.ndim != 1 or len(price) == 0 or not np.isfinite(price).all():
        raise ValueError("prices must be a non-empty list of numbers, one per period")
    solver = highspy.Highs()  # type: ignore[no-untyped-call]  # highspy has no annotations here
    solver.setOptionValue("output_flag", False)
    solver.passModel(_programme(price, dt))
    solver.run()
    status = solver.getModelStatus()
    if status != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(
            f"the battery programme was not solved: {solver.modelStatusToString(status)}"
        )
    x = np.asarray(solver.getSolution().col_value)
    n = len(price)
    charge, discharge, stored = (np.clip(x[k * n : (k + 1) * n], 0.0, None) for k in range(3))
    return Plan(settle(price, charge, discharge, dt), charge, discharge, stored, dt)


def daily_maximum(prices: pl.DataFrame) -> pl.DataFrame:
    """Perfect foresight for every delivery day of `prices` (columns delivery_day,
    delivery_start, resolution_min, price): day, euros, MWh bought and delivered, cycles."""
    rows: list[tuple[date, float, float, float, float]] = []
    ordered = prices.sort("delivery_start")
    for (day,), part in ordered.group_by("delivery_day", maintain_order=True):
        resolutions = part["resolution_min"].unique().to_list()
        if len(resolutions) != 1:
            raise ValueError(f"{day}: periods of different lengths {resolutions}")
        plan = perfect_foresight(part["price"].to_numpy(), resolutions[0] / 60)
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
