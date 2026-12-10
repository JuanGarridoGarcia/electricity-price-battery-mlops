"""Step 4.4: plans on the price scenarios (D-067). T-220 one scenario equal to the actual
prices gives the ceiling; T-221 identical scenarios give the deterministic plan; T-222
the mean over the scenarios is the plan of the mean price; T-223 the CVaR by hand; T-224
the properties of the CVaR; T-225 the battery's limits and one formulation; T-226 bad
scenarios and days without them; T-227 the comparison, its storage and the lock; T-228
the time of a day. The real-data parts (T-220, T-221, T-229, T-230) are in
tests/network/test_real_uncertainty.py."""

import ast
import json
import random
import statistics
import time
from datetime import date
from itertools import pairwise
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.battery import baselines, euros, uncertainty
from electricity_battery.battery.model import FOUR_HOURS, REFERENCE, TAXED, Battery
from electricity_battery.battery.optimiser import (
    optimise,
    optimise_scenarios,
    settle,
    tail_mean,
)
from tests.unit.test_optimiser import noisy, random_day
from tests.unit.test_strategies import price_table, wobbly

TOL = 1e-6
CENT = 0.005
BATTERIES = [REFERENCE, FOUR_HOURS, TAXED]
IDS = ["reference", "four_hours", "taxed"]
FIRST, LAST = date(2025, 9, 25), date(2025, 10, 5)  # hourly days, then quarter-hours
HAND = np.array([[0.0, 50.0, 150.0], [0.0, 50.0, 10.0]])  # T-223: two scenarios, 3 hours


def spread(pick: random.Random, prices: np.ndarray, count: int = 100) -> np.ndarray:
    """`count` scenarios around `prices`: a common level shift and errors per period."""
    rows = [
        prices + pick.gauss(0, 15) + np.array([pick.gauss(0, 20) for _ in prices])
        for _ in range(count)
    ]
    return np.vstack(rows)


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return price_table(date(2025, 9, 1), date(2026, 1, 31), wobbly)


def scenarios_around(
    actual: pl.DataFrame, count: int = 20, seed: int = 0, skip: tuple[date, ...] = ()
) -> dict[date, pl.DataFrame]:
    """Scenario tables for every day of `actual` but `skip`: the actual price plus noise."""
    pick = np.random.default_rng(seed)
    out = {}
    for (day,), part in actual.group_by("delivery_day", maintain_order=True):
        if day in skip:
            continue
        n = part.height
        prices = part["price"].to_numpy()[None, :] + pick.normal(0, 15, size=(count, n))
        out[day] = pl.DataFrame(
            {
                "scenario": np.repeat(np.arange(count), n),
                "delivery_start": np.tile(part["delivery_start"].to_numpy(), count),
                "price": prices.ravel(),
            }
        ).with_columns(pl.col("delivery_start").dt.replace_time_zone("UTC"))
    return out


def point_of(actual: pl.DataFrame, shift: float = 5.0) -> pl.DataFrame:
    return actual.select("delivery_day", "delivery_start", price=pl.col("price") + shift)


# T-220
@pytest.mark.parametrize("battery", BATTERIES, ids=IDS)
def test_t220_one_scenario_equal_to_the_actual_prices_gives_the_ceiling(battery: Battery) -> None:
    pick = random.Random(220)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(30):
        prices, dt = random_day(pick)
        best = optimise(prices, dt, battery).euros
        for risk in uncertainty.RISKS:
            found = optimise_scenarios(prices[None, :], dt, battery, risk)
            assert settle(prices, found.plan.charge, found.plan.discharge, dt, battery) == (
                pytest.approx(best, abs=CENT)
            )
            assert found.plan.euros == pytest.approx(best, abs=CENT)


# T-220
def test_t220_in_a_run_one_true_scenario_earns_the_ceiling_every_day(table: pl.DataFrame) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    true = {
        day: actual.filter(pl.col("delivery_day") == day).select(
            scenario=pl.lit(0), delivery_start="delivery_start", price="price"
        )
        for day in actual["delivery_day"].unique().to_list()
    }
    run = uncertainty.run_uncertainty(table, FIRST, LAST, point_of(actual), true)
    scenario_days = run.days.filter(pl.col("strategy") != uncertainty.POINT)
    gap = (scenario_days["max_euros"] - scenario_days["euros"]).abs().to_numpy().max()
    assert gap < CENT


# T-221
@pytest.mark.parametrize("battery", BATTERIES, ids=IDS)
def test_t221_identical_scenarios_give_the_deterministic_plan(battery: Battery) -> None:
    pick = random.Random(221)  # noqa: S311 (a fixed sample of days, not a secret)
    gaps = []
    for _ in range(20):
        prices, dt = random_day(pick)
        forecast = noisy(pick, prices)
        same = np.tile(forecast, (100, 1))
        deterministic = optimise(forecast, dt, battery)
        real = settle(prices, deterministic.charge, deterministic.discharge, dt, battery)
        for risk in uncertainty.RISKS:
            found = optimise_scenarios(same, dt, battery, risk)
            assert found.plan.euros == pytest.approx(deterministic.euros, abs=CENT)
            assert found.objective == pytest.approx(deterministic.euros, abs=CENT)
            plan = found.plan
            gaps.append(settle(prices, plan.charge, plan.discharge, dt, battery) - real)
    # ties between equally good plans may settle differently on a day; not on average
    assert abs(statistics.mean(gaps)) < 0.05


# T-222
@pytest.mark.parametrize("battery", [REFERENCE, FOUR_HOURS], ids=IDS[:2])
def test_t222_the_mean_over_the_scenarios_is_the_plan_of_the_mean_price(battery: Battery) -> None:
    pick = random.Random(222)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(20):
        prices, dt = random_day(pick)
        sample = spread(pick, prices)
        found = optimise_scenarios(sample, dt, battery, 0.0)
        assert found.plan.euros == pytest.approx(
            optimise(sample.mean(0), dt, battery).euros, abs=CENT
        )


# T-222
def test_t222_with_the_tax_the_mean_plan_earns_at_least_the_plan_of_the_mean_price() -> None:
    pick = random.Random(2222)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(20):
        prices, dt = random_day(pick)
        sample = spread(pick, prices - 40)  # many prices near zero: the tax bites unevenly
        found = optimise_scenarios(sample, dt, TAXED, 0.0)
        of_mean = optimise(sample.mean(0), dt, TAXED)
        mean_of_mean = np.mean(
            [settle(row, of_mean.charge, of_mean.discharge, dt, TAXED) for row in sample]
        )
        assert found.plan.euros >= mean_of_mean - TOL


# T-223
@pytest.mark.parametrize(
    ("risk", "expected"),
    [
        (0.0, (128.18, -11.82)),  # buy 1 MWh free and 0.136 at 50, sell 1 MWh in hour 3
        (0.1, (128.18, -11.82)),
        (0.3, (118.80, -4.40)),  # buy only the free MWh, sell 0.88 in hour 3
        (0.5, (30.80, 30.80)),  # sell 0.88 in hour 2: 0.88 x (50 - 15) in both
        (1.0, (30.80, 30.80)),
    ],
)
def test_t223_the_cvar_by_hand(risk: float, expected: tuple[float, float]) -> None:
    found = optimise_scenarios(HAND, 1.0, REFERENCE, risk, alpha=0.5)
    assert tuple(found.scenario_euros) == pytest.approx(expected, abs=CENT)
    assert found.cvar == pytest.approx(min(expected), abs=CENT)
    assert found.plan.euros == pytest.approx(sum(expected) / 2, abs=CENT)


# T-223
def test_t223_the_plan_changes_where_the_lines_cross() -> None:
    # objective of each plan: mean - risk x (mean - worst); crossings at 0.98/8.4 and 26.4/61.6
    for risk, euros_ in ((0.11, 128.18), (0.125, 118.80), (0.42, 118.80), (0.44, 30.80)):
        found = optimise_scenarios(HAND, 1.0, REFERENCE, risk, alpha=0.5)
        assert found.scenario_euros[0] == pytest.approx(euros_, abs=CENT)


# T-224
@pytest.mark.parametrize("battery", BATTERIES, ids=IDS)
def test_t224_more_risk_weight_never_raises_the_mean_nor_lowers_the_cvar(battery: Battery) -> None:
    pick = random.Random(224)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(15):
        prices, dt = random_day(pick)
        sample = spread(pick, prices)
        found = [optimise_scenarios(sample, dt, battery, risk) for risk in uncertainty.RISKS]
        means = [f.plan.euros for f in found]
        tails = [f.cvar for f in found]
        assert all(b <= a + 0.01 for a, b in pairwise(means))
        assert all(b >= a - 0.01 for a, b in pairwise(tails))


# T-224
def test_t224_the_solvers_cvar_is_the_mean_of_the_worst_tenth_and_order_does_not_matter() -> None:
    pick = random.Random(2240)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(10):
        prices, dt = random_day(pick)
        sample = spread(pick, prices)
        found = optimise_scenarios(sample, dt, REFERENCE, 1.0)
        worst = np.sort(found.scenario_euros)[:10].mean()
        assert found.objective == pytest.approx(worst, abs=CENT)
        assert found.cvar == pytest.approx(worst, abs=1e-9)
        shuffled = sample[pick.sample(range(100), 100)]
        again = optimise_scenarios(shuffled, dt, REFERENCE, 1.0)
        assert again.objective == pytest.approx(found.objective, abs=CENT)


# T-224
def test_t224_the_tail_mean_by_hand_and_bad_weights_are_refused() -> None:
    values = np.arange(1.0, 11.0)
    assert tail_mean(values, 0.1) == 1.0
    assert tail_mean(values, 0.25) == pytest.approx((1 + 2 + 0.5 * 3) / 2.5)
    assert tail_mean(values, 1.0) == pytest.approx(5.5)
    for risk in (-0.1, 1.1):
        with pytest.raises(ValueError, match="risk"):
            optimise_scenarios(HAND, 1.0, REFERENCE, risk)
    for alpha in (0.0, 1.5):
        with pytest.raises(ValueError, match="alpha"):
            optimise_scenarios(HAND, 1.0, REFERENCE, 0.5, alpha)
        with pytest.raises(ValueError, match="alpha"):
            tail_mean(values, alpha)


# T-225
@pytest.mark.parametrize("battery", BATTERIES, ids=IDS)
def test_t225_scenario_plans_respect_the_battery(battery: Battery) -> None:
    pick = random.Random(225)  # noqa: S311 (a fixed sample of days, not a secret)
    for _ in range(20):
        prices, dt = random_day(pick)
        sample = spread(pick, prices, 30)
        for risk in (0.0, 0.5, 1.0):
            found = optimise_scenarios(sample, dt, battery, risk)
            c, d, s = found.plan.charge, found.plan.discharge, found.plan.stored
            assert ((c >= 0) & (c <= battery.power_mw + TOL)).all()
            assert ((d >= 0) & (d <= battery.power_mw + TOL)).all()
            assert ((s >= -TOL) & (s <= battery.energy_mwh + TOL)).all()
            assert s[-1] == pytest.approx(0.0, abs=TOL)
            before = np.concatenate([[0.0], s[:-1]])
            assert np.allclose(s, before + battery.eta * c * dt - d * dt / battery.eta, atol=TOL)
            assert found.plan.cycles <= battery.cycles_per_day + TOL
            each = [settle(row, c, d, dt, battery) for row in sample]
            assert found.scenario_euros == pytest.approx(each, abs=1e-9)


# T-225
def test_t225_the_tax_is_paid_scenario_by_scenario_only_on_positive_prices() -> None:
    negative = np.array([[-60.0, -20.0, -20.0, -5.0], [-70.0, -30.0, -20.0, -2.0]])
    for risk in (0.0, 1.0):
        plain = optimise_scenarios(negative, 1.0, REFERENCE, risk)
        taxed = optimise_scenarios(negative, 1.0, TAXED, risk)
        assert plain.plan.euros > 0
        assert taxed.scenario_euros == pytest.approx(plain.scenario_euros, abs=CENT)
    mixed = np.array([[0.0, 0.0, 100.0], [0.0, 0.0, -10.0]])
    found = optimise_scenarios(mixed, 1.0, TAXED, 0.0)
    assert found.scenario_euros[0] == pytest.approx(
        settle(mixed[0], found.plan.charge, found.plan.discharge, 1.0, TAXED), abs=1e-9
    )
    assert found.scenario_euros[0] < settle(
        mixed[0], found.plan.charge, found.plan.discharge, 1.0, REFERENCE
    )


# T-225
def test_t225_one_formulation_for_both_optimisers() -> None:
    source = Path(optimise_scenarios.__code__.co_filename).read_text(encoding="utf-8")
    tree = ast.parse(source)
    calls = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in ("optimise", "optimise_scenarios"):
            names = {
                n.func.id
                for n in ast.walk(node)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            }
            calls[node.name] = names
    assert all({"_programme", "_earnings", "_solved"} <= names for names in calls.values())
    assert source.count("addVariables(n,") == 3  # charge, discharge, stored: once
    assert source.count("s[n - 1] == 0") == 1


# T-226
def test_t226_bad_scenarios_are_refused(table: pl.DataFrame) -> None:
    day = date(2025, 10, 2)
    actual = baselines.actual_prices(table, day, day)
    good = scenarios_around(actual, 5)[day]
    periods = actual["delivery_start"]
    assert uncertainty.scenario_matrix(good, periods, day).shape == (5, 96)
    short = good.filter(pl.col("delivery_start") != periods[10])
    extra = pl.concat(
        [good, good.filter(pl.col("scenario") == 0).with_columns(scenario=pl.lit(9, pl.Int64))]
    )
    late = good.with_columns(pl.col("delivery_start") + pl.duration(minutes=15))
    blank = good.with_columns(
        price=pl.when(pl.col("scenario") == 2).then(float("nan")).otherwise("price")
    )
    for bad in (short, late):
        with pytest.raises(uncertainty.UncertaintyError, match="periods"):
            uncertainty.scenario_matrix(bad, periods, day)
    assert uncertainty.scenario_matrix(extra, periods, day).shape == (6, 96)
    with pytest.raises(uncertainty.UncertaintyError, match="not a number"):
        uncertainty.scenario_matrix(blank, periods, day)


# T-226
def test_t226_bad_scenario_tables_and_runs_are_refused(tmp_path: Path) -> None:
    bad: object
    for bad in ([1.0, 2.0], [[]], [[1.0, float("nan")]], [[1.0, float("inf")]]):
        with pytest.raises(ValueError, match="scenarios"):
            optimise_scenarios(bad, 1.0)  # type: ignore[arg-type]
    with pytest.raises(uncertainty.UncertaintyError, match="not finished"):
        uncertainty.scenario_tables(tmp_path)
    (tmp_path / "summary.json").write_text("{}")
    with pytest.raises(uncertainty.UncertaintyError, match="no scenarios"):
        uncertainty.scenario_tables(tmp_path)
    (tmp_path / "scenarios").mkdir()
    sample = pl.DataFrame(
        {"delivery_day": [date(2025, 10, 2)], "scenario": [0], "source_day": [date(2025, 9, 1)]}
    ).with_columns(delivery_start=pl.datetime(2025, 10, 1, 22, time_zone="UTC"), price=pl.lit(5.0))
    sample.write_parquet(tmp_path / "scenarios" / "2025-10-02.parquet")
    tables = uncertainty.scenario_tables(tmp_path)
    assert list(tables) == [date(2025, 10, 2)]
    assert tables[date(2025, 10, 2)].columns == ["scenario", "delivery_start", "price"]


# T-226
@pytest.mark.parametrize(("day", "count"), [(date(2025, 10, 26), 100), (date(2025, 3, 30), 23)])
def test_t226_clock_change_days_have_their_own_number_of_periods(day: date, count: int) -> None:
    table = price_table(day, day, wobbly)
    actual = baselines.actual_prices(table, day, day)
    matrix = uncertainty.scenario_matrix(
        scenarios_around(actual, 3)[day], actual["delivery_start"], day
    )
    assert matrix.shape == (3, count)
    with pytest.raises(uncertainty.UncertaintyError, match="periods"):
        uncertainty.scenario_matrix(
            scenarios_around(actual, 3)[day].head(3 * count - 1), actual["delivery_start"], day
        )


# T-226
def test_t226_days_without_scenarios_leave_the_comparison_and_are_counted(
    table: pl.DataFrame,
) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    skip = (date(2025, 9, 27), date(2025, 10, 3))
    run = uncertainty.run_uncertainty(
        table, FIRST, LAST, point_of(actual), scenarios_around(actual, skip=skip),
        batteries={"reference": REFERENCE}, risks=(0.0, 1.0),
    )  # fmt: skip
    assert run.excluded["no scenarios"] == [str(d) for d in skip]
    assert run.days["delivery_day"].n_unique() == 9
    assert run.days.group_by("strategy").len()["len"].unique().to_list() == [9]
    with pytest.raises(uncertainty.UncertaintyError, match="no day"):
        uncertainty.run_uncertainty(table, FIRST, FIRST, point_of(actual), {})


# T-227
def test_t227_the_comparison_is_recomputed_paired_saved_and_repeatable(
    table: pl.DataFrame, tmp_path: Path
) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    args = (table, FIRST, LAST, point_of(actual, 20.0), scenarios_around(actual))
    run = uncertainty.run_uncertainty(*args)
    again = uncertainty.run_uncertainty(*args)
    assert run.days.equals(again.days)
    resettled = euros.resettle(run.plans)
    joined = run.days.join(resettled, on=["battery", "strategy", "delivery_day"], suffix="_again")
    assert joined.height == run.days.height == 11 * 3 * 7
    assert (joined["euros"] - joined["euros_again"]).abs().max() < CENT  # type: ignore[operator]
    folder = uncertainty.save(run, tmp_path, "official", 182, "data-test")
    assert folder.name == f"{run.period}_official_w182"
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["risks"] == list(uncertainty.RISKS)
    assert summary["alpha"] == 0.1
    assert summary["days"] == 11
    pairs = {(p["battery"], p["first"]): p for p in summary["paired"]}
    assert len(pairs) == 3 * len(uncertainty.RISKS)
    days = run.days.filter(pl.col("battery") == "reference")
    a = days.filter(pl.col("strategy") == "risk_0.0").sort("delivery_day")["euros"]
    b = days.filter(pl.col("strategy") == "point").sort("delivery_day")["euros"]
    assert pairs[("reference", "risk_0.0")]["mean"] == pytest.approx(float((a - b).mean()))  # type: ignore[arg-type]
    assert pairs[("reference", "risk_0.0")]["second"] == "point"


# T-227
def test_t227_the_test_period_is_locked(
    table: pl.DataFrame,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    day = date(2026, 1, 10)
    actual = baselines.actual_prices(table, day, day)
    with pytest.raises(LockedPeriodError, match="D-039"):
        uncertainty.run_uncertainty(table, day, day, point_of(actual), scenarios_around(actual))
    run = uncertainty.run_uncertainty(
        table, day, day, point_of(actual), scenarios_around(actual), final=True
    )
    assert run.days["delivery_day"].unique().to_list() == [day]
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "read_clean", lambda store: type("C", (), {"table": table})())
    (tmp_path / "spec.json").write_text(json.dumps({"params": {"source": "x"}}))
    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", lambda *args: tmp_path)
    monkeypatch.setattr(
        "electricity_battery.cli.euros.forecast_prices", lambda folder: point_of(actual)
    )
    monkeypatch.setattr(
        "electricity_battery.cli.uncertainty.scenario_tables",
        lambda folder: scenarios_around(actual),
    )
    assert cli.main(["uncertainty", "--period", "test", "--window", "182"]) == 1
    assert "D-039" in capsys.readouterr().err


# T-227
def test_t227_the_command_saves_each_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    table = price_table(date(2024, 12, 1), date(2025, 11, 30), wobbly)  # validation
    actual = baselines.actual_prices(table, date(2025, 10, 1), date(2025, 10, 3))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("RESULTS_COPY", raising=False)
    monkeypatch.setattr(
        cli, "read_clean", lambda store: type("C", (), {"table": table, "version": "v"})()
    )
    (tmp_path / "spec.json").write_text(json.dumps({"params": {"source": "x"}}))
    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", lambda *args: tmp_path)
    monkeypatch.setattr(
        "electricity_battery.cli.euros.forecast_prices", lambda folder: point_of(actual)
    )
    monkeypatch.setattr(
        "electricity_battery.cli.uncertainty.scenario_tables",
        lambda folder: scenarios_around(actual, 5),
    )
    assert cli.main(["uncertainty", "--plan", "fallback"]) == 0
    out = capsys.readouterr().out
    assert "window 56: 3 days" in out
    assert "window 182: 3 days" in out
    for window in (56, 182):
        summary = tmp_path / "decision" / "uncertainty" / f"validation_fallback_w{window}"
        assert json.loads((summary / "summary.json").read_text())["window"] == window


# T-228
def test_t228_a_day_of_100_scenarios_is_solved_in_under_half_a_second() -> None:
    pick = random.Random(228)  # noqa: S311 (a fixed sample of days, not a secret)
    times = []
    for _ in range(5):
        prices = np.array([pick.gauss(60, 40) for _ in range(96)])
        sample = spread(pick, prices)
        start = time.perf_counter()
        optimise_scenarios(sample, 0.25, REFERENCE, 0.5)
        times.append(time.perf_counter() - start)
    assert statistics.median(times) < 0.5  # about 32 ms measured on the cloud machine
