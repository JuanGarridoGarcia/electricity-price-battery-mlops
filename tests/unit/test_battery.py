"""Step 2.5: the most the reference battery could earn in a day, with the actual prices
(perfect foresight, D-037). T-87 checks it against the cases worked by hand in step 0.3
(docs/battery.md, section 3); T-88 checks the physics of its plans on random days."""

import random

import numpy as np
import polars as pl
import pytest

from electricity_battery.battery.perfect import (
    CYCLES,
    ENERGY,
    ETA,
    POWER,
    daily_maximum,
    perfect_foresight,
    settle,
)

# docs/battery.md, section 3: prices in equal blocks over the day, euros worked by hand.
HAND_CASES = [
    ((50,), 0.0),
    ((10, 100), 138.15),
    ((50, 60), 0.0),
    ((-10, 30), 49.46),
    ((10, 26), 0.0),
    ((10, 27), 1.19),
    ((10, 100, 10, 100, 10, 100), 276.30),
]
# Day shapes: periods and hours per period. 96, 92 and 100 quarter-hours (normal day and
# both clock changes) from 1 October 2025; 24 hours before.
SHAPES = [(96, 0.25), (92, 0.25), (100, 0.25), (24, 1.0)]


def blocks(periods: int, values: tuple[float, ...]) -> np.ndarray:
    return np.concatenate(
        [
            np.full(len(part), v)
            for part, v in zip(np.array_split(np.arange(periods), len(values)), values, strict=True)
        ]
    )


# T-87
@pytest.mark.parametrize(("periods", "dt"), SHAPES)
@pytest.mark.parametrize(("values", "euros"), HAND_CASES)
def test_t87_the_hand_cases_of_step_0_3_on_every_kind_of_day(
    values: tuple[float, ...], euros: float, periods: int, dt: float
) -> None:
    plan = perfect_foresight(blocks(periods, values), dt)
    # One cent, the rounding of the hand figures (case 7: 276.31 against 276.30).
    assert plan.euros == pytest.approx(euros, abs=0.01)
    if euros == 0.0:
        assert plan.delivered_mwh == pytest.approx(0.0, abs=1e-6)  # it does nothing


# T-87
def test_t87_case_7_is_held_back_by_the_cycle_cap() -> None:
    plan = perfect_foresight(blocks(96, (10, 100, 10, 100, 10, 100)), 0.25)
    assert plan.cycles == pytest.approx(CYCLES, abs=1e-6)
    uncapped = 3 * perfect_foresight(blocks(96, (10, 100)), 0.25).euros
    assert plan.euros < uncapped


def random_day(pick: random.Random) -> tuple[np.ndarray, float]:
    periods, dt = pick.choice([*SHAPES, (23, 1.0), (25, 1.0)])
    prices = np.array([pick.gauss(60, 40) for _ in range(periods)])
    for _ in range(pick.randrange(4)):  # spikes and negative prices
        prices[pick.randrange(periods)] = pick.choice((-50.0, -5.0, 400.0, 1500.0))
    return prices, dt


# T-88
def test_t88_plans_of_200_random_days_respect_the_battery() -> None:
    pick = random.Random(88)  # noqa: S311 (a fixed sample of days, not a secret)
    tol = 1e-7
    for _ in range(200):
        prices, dt = random_day(pick)
        plan = perfect_foresight(prices, dt)
        c, d, s = plan.charge, plan.discharge, plan.stored
        assert ((c >= 0) & (c <= POWER + tol)).all()
        assert ((d >= 0) & (d <= POWER + tol)).all()
        assert ((s >= -tol) & (s <= ENERGY + tol)).all()
        assert s[-1] == pytest.approx(0.0, abs=1e-6)  # empty at the end of the day
        before = np.concatenate([[0.0], s[:-1]])  # empty at the start
        assert np.allclose(s, before + ETA * c * dt - d * dt / ETA, atol=1e-6)
        assert plan.cycles <= CYCLES + 1e-6
        assert plan.euros >= -1e-6  # doing nothing is always possible
        assert plan.euros == pytest.approx(settle(prices, c, d, dt), abs=1e-9)


# T-88
@pytest.mark.image
def test_t88_every_day_of_a_table_is_solved_on_its_own() -> None:
    pick = random.Random(880)  # noqa: S311 (a fixed sample of days, not a secret)
    days = [random_day(pick) for _ in range(5)]
    frames = []
    for n, (prices, dt) in enumerate(days):
        start = pl.datetime(2025, 3, 1 + n, time_zone="UTC")
        frames.append(
            pl.DataFrame({"price": prices}).with_columns(
                delivery_day=pl.date(2025, 3, 1 + n),
                delivery_start=start + pl.duration(minutes=pl.int_range(pl.len()) * int(dt * 60)),
                resolution_min=pl.lit(int(dt * 60), pl.Int16),
            )
        )
    table = pl.concat(frames).sample(fraction=1.0, shuffle=True, seed=1)  # any row order
    result = daily_maximum(table)
    assert result.height == 5
    for row, (prices, dt) in zip(result.iter_rows(named=True), days, strict=True):
        assert row["euros"] == pytest.approx(perfect_foresight(prices, dt).euros)
    mixed = frames[0].with_columns(
        resolution_min=pl.int_range(pl.len()).cast(pl.Int16) % 2 * 45 + 15
    )
    with pytest.raises(ValueError, match="periods of different lengths"):
        daily_maximum(mixed)
    with pytest.raises(ValueError, match="one per period"):
        perfect_foresight([10.0, float("nan")], 0.25)
