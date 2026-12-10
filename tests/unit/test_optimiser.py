"""Step 4.1: the daily battery optimiser (D-062). T-186 plans with a forecast and settles
with the actual prices; T-187 the battery's parameters and scenarios; T-188 the physics of
plans made with a wrong forecast; T-189 the playbook's properties; T-190 tables of days;
T-191 determinism; T-192 solving time. The hand cases are in docs/battery.md, sections 3
and 6."""

import random
import statistics
import time
from dataclasses import replace

import numpy as np
import polars as pl
import pytest

from electricity_battery.battery.model import FOUR_HOURS, REFERENCE, TAXED, Battery
from electricity_battery.battery.optimiser import optimise, plan_days, settle
from electricity_battery.battery.perfect import perfect_foresight
from tests.unit.test_battery import SHAPES, blocks

TOL = 1e-6
BATTERIES = [REFERENCE, FOUR_HOURS, TAXED]


def random_day(pick: random.Random, low: float = -50.0) -> tuple[np.ndarray, float]:
    """Prices of a random day (60 +- 40 EUR/MWh with spikes and negative prices)."""
    periods, dt = pick.choice([*SHAPES, (23, 1.0), (25, 1.0)])
    prices = np.array([pick.gauss(60, 40) for _ in range(periods)])
    for _ in range(pick.randrange(4)):
        prices[pick.randrange(periods)] = pick.choice((low, -5.0, 400.0, 1500.0))
    return np.maximum(prices, low), dt


def noisy(pick: random.Random, prices: np.ndarray) -> np.ndarray:
    """A wrong forecast of `prices`: errors of 25 EUR/MWh and a few hours swapped."""
    forecast: np.ndarray = prices + np.array([pick.gauss(0, 25) for _ in prices])
    for _ in range(pick.randrange(3)):
        i, j = pick.randrange(len(prices)), pick.randrange(len(prices))
        forecast[[i, j]] = forecast[[j, i]]
    return forecast


def table(days: list[tuple[np.ndarray, float]], first: int = 1) -> pl.DataFrame:
    """A price table (delivery_day, delivery_start, resolution_min, price) of `days`."""
    frames = []
    for n, (prices, dt) in enumerate(days):
        start = pl.datetime(2025, 9, first + n, time_zone="UTC")
        frames.append(
            pl.DataFrame({"price": prices}).with_columns(
                delivery_day=pl.date(2025, 9, first + n),
                delivery_start=start + pl.duration(minutes=pl.int_range(pl.len()) * int(dt * 60)),
                resolution_min=pl.lit(int(dt * 60), pl.Int16),
            )
        )
    return pl.concat(frames).select("delivery_day", "delivery_start", "resolution_min", "price")


# T-186
@pytest.mark.parametrize(("periods", "dt"), SHAPES)
def test_t186_a_right_forecast_earns_the_maximum_and_a_reversed_one_loses(
    periods: int, dt: float
) -> None:
    day = blocks(periods, (10, 100))
    plan = optimise(day, dt)
    assert settle(day, plan.charge, plan.discharge, dt) == pytest.approx(
        perfect_foresight(day, dt).euros, abs=0.01
    )
    # docs/battery.md, section 6: forecast 10 then 100, actual 100 then 10.
    # 1.876 x 10 - 2.132 x 100 - 15 x 1.876 = -222.58
    actual = blocks(periods, (100, 10))
    assert settle(actual, plan.charge, plan.discharge, dt) == pytest.approx(-222.58, abs=0.01)


# T-186
def test_t186_the_plan_depends_on_the_forecast_only() -> None:
    pick = random.Random(186)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(20):
        prices, dt = random_day(pick)
        forecast = noisy(pick, prices)
        one = plan_days(table([(forecast, dt)]), table([(prices, dt)])).plans
        other = plan_days(table([(forecast, dt)]), table([(prices * 2 - 30, dt)])).plans
        for column in ("charge_mw", "discharge_mw", "stored_mwh"):
            assert one[column].to_list() == other[column].to_list()


# T-187
@pytest.mark.parametrize(
    ("battery", "values", "euros"),
    [
        (FOUR_HOURS, (10, 100), 276.31),
        (FOUR_HOURS, (10, 100, 10, 100, 10, 100), 552.62),
        (TAXED, (10, 100), 125.02),
        (TAXED, (-10, 30), 45.52),
        (TAXED, (10, 27), 0.0),  # 27 x 0.93 no longer covers 10 / 0.88 + 15
    ],
)
def test_t187_the_hand_cases_of_the_scenarios(
    battery: Battery, values: tuple[float, ...], euros: float
) -> None:
    plan = optimise(blocks(96, values), 0.25, battery)
    assert plan.euros == pytest.approx(euros, abs=0.01)
    if euros == 0.0:
        assert plan.delivered_mwh == pytest.approx(0.0, abs=TOL)
    if len(values) == 6:  # the cap moves with the energy: 2 cycles of 4 MWh
        assert plan.cycles == pytest.approx(2.0, abs=TOL)
        assert plan.discharge.sum() * 0.25 / FOUR_HOURS.eta == pytest.approx(8.0, abs=TOL)


# T-187
def test_t187_more_wear_less_cycling_more_energy_more_euros_tax_fewer_euros() -> None:
    pick = random.Random(187)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(200):
        prices, dt = random_day(pick)
        cycles = [
            optimise(prices, dt, replace(REFERENCE, degradation_eur_per_mwh=w)).cycles
            for w in (0.0, 15.0, 30.0)
        ]
        assert cycles[0] >= cycles[1] - TOL
        assert cycles[1] >= cycles[2] - TOL
        euros = [optimise(prices, dt, b).euros for b in (REFERENCE, FOUR_HOURS, TAXED)]
        assert euros[1] >= euros[0] - TOL
        assert euros[2] <= euros[0] + TOL


# T-187
@pytest.mark.parametrize(
    "change",
    [
        {"power_mw": 0.0},
        {"energy_mwh": -1.0},
        {"round_trip": 1.1},
        {"round_trip": 0.0},
        {"degradation_eur_per_mwh": -1.0},
        {"cycles_per_day": 0.0},
        {"sales_tax": 1.0},
        {"sales_tax": -0.1},
        {"energy_mwh": float("nan")},
    ],
)
def test_t187_impossible_batteries_are_refused(change: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must"):
        replace(REFERENCE, **change)


# T-187
def test_t187_the_tax_pays_nothing_back_at_negative_prices() -> None:
    pick = random.Random(1870)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(200):
        prices, dt = random_day(pick, low=-100.0)
        plan = optimise(prices, dt, TAXED)
        assert plan.simultaneous_periods == 0
    # a sale at -10 EUR/MWh costs the same with or without the tax
    charge, discharge = np.zeros(4), np.array([0.0, 0.0, 0.0, 1.0])
    prices = np.array([5.0, 5.0, 5.0, -10.0])
    assert settle(prices, charge, discharge, 1.0, TAXED) == settle(prices, charge, discharge, 1.0)


# T-188
@pytest.mark.parametrize("battery", BATTERIES, ids=["reference", "four_hours", "taxed"])
def test_t188_plans_from_a_wrong_forecast_respect_the_battery_and_never_beat_the_maximum(
    battery: Battery,
) -> None:
    pick = random.Random(188)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(200):
        prices, dt = random_day(pick)
        forecast = noisy(pick, prices)
        plan = optimise(forecast, dt, battery)
        c, d, s = plan.charge, plan.discharge, plan.stored
        assert ((c >= 0) & (c <= battery.power_mw + TOL)).all()
        assert ((d >= 0) & (d <= battery.power_mw + TOL)).all()
        assert ((s >= -TOL) & (s <= battery.energy_mwh + TOL)).all()
        assert s[-1] == pytest.approx(0.0, abs=TOL)
        before = np.concatenate([[0.0], s[:-1]])
        assert np.allclose(s, before + battery.eta * c * dt - d * dt / battery.eta, atol=TOL)
        assert plan.cycles <= battery.cycles_per_day + TOL
        assert plan.euros == pytest.approx(settle(forecast, c, d, dt, battery), abs=1e-9)
        earned = settle(prices, c, d, dt, battery)
        assert earned <= optimise(prices, dt, battery).euros + TOL


# T-189
@pytest.mark.parametrize("level", [0.0, 50.0, -50.0])
@pytest.mark.parametrize("battery", BATTERIES, ids=["reference", "four_hours", "taxed"])
def test_t189_flat_prices_do_nothing(level: float, battery: Battery) -> None:
    plan = optimise(np.full(96, level), 0.25, battery)
    assert plan.bought_mwh == pytest.approx(0.0, abs=TOL)
    assert plan.delivered_mwh == pytest.approx(0.0, abs=TOL)


# T-189
def test_t189_it_charges_when_paid_to_and_never_charges_and_discharges_at_once() -> None:
    plan = optimise(blocks(96, (-10, 30)), 0.25)
    assert plan.charge[:48].sum() * 0.25 == pytest.approx(2 / REFERENCE.eta, abs=1e-4)
    assert plan.charge[48:].sum() == pytest.approx(0.0, abs=TOL)
    pick = random.Random(189)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(200):
        prices, dt = random_day(pick, low=-100.0)
        for battery in BATTERIES:
            assert optimise(prices, dt, battery).simultaneous_periods == 0


# T-190
def test_t190_each_day_of_a_table_is_planned_on_its_own_in_any_order() -> None:
    pick = random.Random(190)  # noqa: S311 (a fixed sample of days, not a secret)
    # hourly days before 1 October 2025 and quarter-hours after, clock changes included
    shapes = [(24, 1.0), (23, 1.0), (96, 0.25), (92, 0.25), (100, 0.25)]
    actual_days = [(np.array([pick.gauss(60, 40) for _ in range(n)]), dt) for n, dt in shapes]
    forecast_days = [(noisy(pick, p), dt) for p, dt in actual_days]
    forecast, actual = table(forecast_days), table(actual_days)
    result = plan_days(
        forecast.sample(fraction=1.0, shuffle=True, seed=1),
        actual.sample(fraction=1.0, shuffle=True, seed=2),
    )
    assert result.days["delivery_day"].is_sorted()
    assert result.plans.height == sum(n for n, _ in shapes)
    for row, (f, dt), (a, _) in zip(
        result.days.iter_rows(named=True), forecast_days, actual_days, strict=True
    ):
        plan = optimise(f, dt)
        assert row["euros"] == pytest.approx(settle(a, plan.charge, plan.discharge, dt))
        assert row["max_euros"] == pytest.approx(perfect_foresight(a, dt).euros)
        assert row["planned_euros"] == pytest.approx(plan.euros)
        assert row["capture_rate"] == pytest.approx(row["euros"] / row["max_euros"])
        assert row["simultaneous_periods"] == 0


# T-190
def test_t190_a_day_with_nothing_to_earn_has_no_capture_rate() -> None:
    flat = [(np.full(96, 50.0), 0.25)]
    days = plan_days(table(flat), table(flat)).days
    assert days["max_euros"][0] == pytest.approx(0.0, abs=TOL)
    assert days["capture_rate"][0] is None


# T-190
def test_t190_forecast_and_actual_must_cover_the_same_periods() -> None:
    days = [(np.full(96, 50.0), 0.25), (np.full(96, 60.0), 0.25)]
    actual = table(days)
    broken = {
        "missing": actual.slice(1),
        "extra": pl.concat([actual, table([(np.full(1, 1.0), 0.25)], first=20)]),
        "repeated": pl.concat([actual, actual.head(1)]),
        "shifted": actual.with_columns(pl.col("delivery_start") + pl.duration(minutes=15)),
    }
    for name, forecast in broken.items():
        with pytest.raises(ValueError, match=r"same periods|repeat"):
            plan_days(forecast, actual)
        with pytest.raises(ValueError, match=r"same periods|repeat"):  # either way round
            plan_days(actual, forecast)
        assert forecast.height, name
    for bad in (None, float("nan"), float("inf")):
        forecast = actual.with_columns(
            price=pl.when(pl.int_range(pl.len()) == 5).then(bad).otherwise(pl.col("price"))
        )
        with pytest.raises(ValueError, match="numbers"):
            plan_days(forecast, actual)
    with pytest.raises(ValueError, match="lack the columns"):
        plan_days(actual.drop("resolution_min"), actual)
    with pytest.raises(ValueError, match="no days"):
        plan_days(actual.head(0), actual.head(0))
    with pytest.raises(ValueError, match="dt"):
        optimise([10.0, 20.0], 0.0)


# T-191
def test_t191_the_same_input_gives_the_same_plan_bit_for_bit() -> None:
    pick = random.Random(191)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(50):
        prices, dt = random_day(pick)
        first, second = optimise(prices, dt), optimise(prices.copy(), dt)
        for a, b in ((first.charge, second.charge), (first.discharge, second.discharge)):
            assert np.array_equal(a, b)
        assert first.euros == second.euros


# T-192
def test_t192_a_day_is_solved_in_milliseconds() -> None:
    pick = random.Random(192)  # noqa: S311 (a fixed sample of days, not a secret)
    days = [np.array([pick.gauss(60, 40) for _ in range(100)]) for _ in range(100)]
    times = []
    for prices in days:
        start = time.perf_counter()
        optimise(prices, 0.25)
        times.append(time.perf_counter() - start)
    assert statistics.median(times) < 0.050  # about 3 ms measured on the cloud machine
