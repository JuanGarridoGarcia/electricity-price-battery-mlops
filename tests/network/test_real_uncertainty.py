"""Step 4.4 on the real validation year (D-067): T-220 and T-221 on 20 real days; T-229
the saved run reproduces the point plan of step 4.3 and the measured cost of the mean plan,
and its euros come back from its stored plans; T-230 docs/uncertainty.md says what the runs
say. Needs the real data, the calibrated runs and the saved runs in DATA_DIR
(`make data-pull results-pull`), so it runs with the network tests, outside the CI."""

import json
import os
import statistics
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery.backtest import calibration_run, compare
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.battery import baselines, euros, uncertainty
from electricity_battery.battery.optimiser import optimise, optimise_scenarios, settle
from electricity_battery.clean.table import read_clean
from electricity_battery.ingest.tables import RawStore
from tests.network.test_real_euros import _numbers, _table_after

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOC = Path(__file__).resolve().parents[2] / "docs" / "uncertainty.md"
SAVED = DATA / "decision" / "uncertainty"
CENT = 0.005


def _calibrated(plan: str = "official", window: int = 182) -> Path | None:
    name = calibration_run.name_of(uncertainty.SOURCE, window)
    try:
        return compare.latest_run(DATA / "backtests", name, plan, VALIDATION.name)
    except compare.CompareError:
        return None


needs_runs = pytest.mark.skipif(
    not (DATA / "clean").exists() or _calibrated() is None,
    reason="no real data or calibrated runs here: make data-pull results-pull",
)


def _saved(plan: str, window: int) -> dict:  # type: ignore[type-arg]
    path = SAVED / f"validation_{plan}_w{window}" / "summary.json"
    if not path.exists():
        pytest.skip(f"no saved run for {plan} w{window}: make uncertainty PLAN={plan}")
    return json.loads(path.read_text())  # type: ignore[no-any-return]


@pytest.fixture(scope="module")
def days() -> list[tuple[np.ndarray, np.ndarray, np.ndarray, float]]:
    """20 real days spread over validation (hourly and quarter-hour): actual prices, point
    forecast, scenarios, period length."""
    folder = _calibrated()
    assert folder is not None
    spec = json.loads((folder / "spec.json").read_text())
    point = euros.forecast_prices(DATA / "backtests" / spec["params"]["source"])
    scenarios = uncertainty.scenario_tables(folder)
    table = read_clean(RawStore(DATA)).table
    actual = baselines.actual_prices(table, VALIDATION.first, VALIDATION.last)
    chosen = sorted(scenarios)[:: len(scenarios) // 20][:20]
    out = []
    for day in chosen:
        part = actual.filter(pl.col("delivery_day") == day).sort("delivery_start")
        forecast = part.select("delivery_start").join(point, on="delivery_start", how="left")
        matrix = uncertainty.scenario_matrix(scenarios[day], part["delivery_start"], day)
        dt = part["resolution_min"][0] / 60
        out.append((part["price"].to_numpy(), forecast["price"].to_numpy(), matrix, dt))
    assert any(dt == 0.25 for *_, dt in out)
    return out


# T-220
@needs_runs
def test_t220_one_true_scenario_gives_the_ceiling_on_real_days(days: list) -> None:  # type: ignore[type-arg]
    for real, _, _, dt in days:
        best = optimise(real, dt).euros
        for risk in uncertainty.RISKS:
            found = optimise_scenarios(real[None, :], dt, risk=risk)
            assert found.plan.euros == pytest.approx(best, abs=CENT)


# T-221
@needs_runs
def test_t221_identical_scenarios_give_the_point_plan_on_real_days(days: list) -> None:  # type: ignore[type-arg]
    gaps = []
    for real, forecast, _, dt in days:
        deterministic = optimise(forecast, dt)
        earned = settle(real, deterministic.charge, deterministic.discharge, dt)
        for risk in uncertainty.RISKS:
            found = optimise_scenarios(np.tile(forecast, (100, 1)), dt, risk=risk)
            assert found.plan.euros == pytest.approx(deterministic.euros, abs=CENT)
            gaps.append(settle(real, found.plan.charge, found.plan.discharge, dt) - earned)
    assert abs(statistics.mean(gaps)) < 0.05


# T-229
@needs_runs
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t229_the_point_plan_is_step_4_3s_and_euros_come_back_from_the_plans(plan: str) -> None:
    for window in (56, 182):
        _saved(plan, window)
        folder = SAVED / f"validation_{plan}_w{window}"
        mine = pl.read_parquet(folder / "days.parquet")
        point = mine.filter(pl.col("strategy") == uncertainty.POINT).select(
            "battery", "delivery_day", "euros"
        )
        step_4_3 = pl.read_parquet(
            DATA / "decision" / "euros" / f"validation_{plan}" / "days.parquet"
        )
        before = step_4_3.filter(pl.col("strategy") == uncertainty.SOURCE).select(
            "battery", "delivery_day", before="euros"
        )
        joined = point.join(before, on=["battery", "delivery_day"])
        assert joined.height == point.height == 337 * 3
        assert (joined["euros"] - joined["before"]).abs().to_numpy().max() < CENT
        again = euros.resettle(pl.read_parquet(folder / "plans.parquet"))
        both = mine.join(again, on=["battery", "strategy", "delivery_day"], suffix="_again")
        assert both.height == mine.height
        assert (both["euros"] - both["euros_again"]).abs().to_numpy().max() < CENT


# T-229
@needs_runs
def test_t229_the_mean_plan_costs_what_was_measured() -> None:
    summary = _saved("official", 182)
    pair = next(
        p for p in summary["paired"] if p["battery"] == "reference" and p["first"] == "risk_0.0"
    )
    assert pair["mean"] == pytest.approx(-1.27, abs=0.05)
    assert summary["days"] == 337
    assert summary["excluded_days"] == {"no scenarios": 28, "point forecast incomplete": 0}


# T-230
@pytest.mark.parametrize("plan", ["official", "fallback"])
@pytest.mark.parametrize("window", [56, 182])
def test_t230_the_docs_tables_say_what_the_runs_say(plan: str, window: int) -> None:
    summary = _saved(plan, window)
    text = DOC.read_text()
    stored = {(s["battery"], s["strategy"]): s for s in summary["strategies"]}
    pairs = {(p["battery"], p["first"]): p for p in summary["paired"]}
    rows = _table_after(text, f"<!-- uncertainty {plan} w{window} -->")
    reference = {k[1] for k in stored if k[0] == "reference"}
    assert {r[0].strip("`") for r in rows} == reference
    for row in rows:
        name = row[0].strip("`")
        line = stored[("reference", name)]
        assert _numbers(row[2]) == pytest.approx(line["euros_per_day"], abs=0.01)
        assert _numbers(row[3]) == pytest.approx(100 * line["capture_rate"], abs=0.1)
        assert _numbers(row[4]) == pytest.approx(line["worst_tenth_days"], abs=0.01)
        assert _numbers(row[7]) == pytest.approx(line["planned_mean"], abs=0.01)
        assert _numbers(row[8]) == pytest.approx(line["planned_cvar"], abs=0.01)
        if name != uncertainty.POINT:
            pair = pairs[("reference", name)]
            low, high = (_numbers(x) for x in row[6].strip("[]").split(";"))
            assert _numbers(row[5]) == pytest.approx(pair["mean"], abs=0.01)
            assert (low, high) == pytest.approx((pair["low"], pair["high"]), abs=0.01)
    if window == 182:
        for row in _table_after(text, f"<!-- batteries {plan} w{window} -->"):
            line = stored[(row[0], row[1].strip("`"))]
            assert _numbers(row[2]) == pytest.approx(line["euros_per_day"], abs=0.01)
            if row[1].strip("`") != uncertainty.POINT:
                pair = pairs[(row[0], row[1].strip("`"))]
                assert _numbers(row[5]) == pytest.approx(pair["mean"], abs=0.01)
