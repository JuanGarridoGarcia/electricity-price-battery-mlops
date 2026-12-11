"""Step 4.5 on the real runs (D-068, D-069): T-234 the rules pick the first champion on
the validation year and the registry's recipe is that champion; T-235 every other
candidate, put up as a challenger, stays out; T-237 the one run on the test period says
what its saved plans and backtests say. Needs the saved decisions in DATA_DIR
(`make data-pull results-pull`), so it runs with the network tests, outside the CI."""

import json
import os
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import compare
from electricity_battery.backtest.periods import PERIODS, VALIDATION
from electricity_battery.battery import euros, promotion
from electricity_battery.registry import forecaster as fc
from tests.network.test_real_euros import _numbers, _table_after

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOC = Path(__file__).resolve().parents[2] / "docs" / "promotion.md"
PLANS = ["official", "fallback"]
TEST = PERIODS["test"]


def _summary(kind: str, plan: str) -> dict:  # type: ignore[type-arg]
    path = DATA / "decision" / kind / f"{'validation' if kind == 'promotion' else 'test'}_{plan}"
    if not (path / "summary.json").exists():
        pytest.skip(f"no saved {kind} decision for {plan}: make results-pull")
    return json.loads((path / "summary.json").read_text())  # type: ignore[no-any-return]


def _candidate(row: dict) -> promotion.Candidate:  # type: ignore[type-arg]
    fields = promotion.Candidate.__dataclass_fields__
    return promotion.Candidate(**{k: v for k, v in row.items() if k in fields})


# T-234
@pytest.mark.parametrize("plan", PLANS)
def test_t234_the_rules_pick_the_combination_with_the_network(plan: str) -> None:
    saved = _summary("promotion", plan)
    assert saved["champion"] == "combination_with_mlp"
    rows = saved["candidates"]
    assert all(r["days"] == 365 for r in rows)
    assert all(r["eligible"] == (r["reasons"] == []) for r in rows)  # every reason kept
    # the rule run again on the saved evidence gives the same champion and reasons
    name, again = promotion.first_champion([_candidate(r) for r in rows])
    assert name == saved["champion"]
    assert [(r["name"], r["eligible"], r["reasons"]) for r in again] == [
        (r["name"], r["eligible"], r["reasons"]) for r in rows
    ]
    # the registry's recipe is the champion: same members, window of 182 days
    recipe = fc.FORECASTERS[plan]
    assert recipe.name == saved["champion"]
    assert recipe.calibration_window == promotion.WINDOW == 182
    folder = compare.latest_run(DATA / "backtests", recipe.name, plan, VALIDATION.name)
    spec = json.loads((folder / "summary.json").read_text())["spec"]
    assert tuple(spec["params"]["recipes"]) == recipe.members


# T-234
@pytest.mark.parametrize("plan", PLANS)
def test_t234_the_docs_tables_say_what_the_rules_said(plan: str) -> None:
    saved = _summary("promotion", plan)
    text = DOC.read_text()
    rows = _table_after(text, f"<!-- candidates {plan} -->")
    by_name = {r["name"]: r for r in saved["candidates"]}
    assert [r[0].strip("`") for r in rows] == list(by_name)
    for row in rows:
        found = by_name[row[0].strip("`")]
        assert _numbers(row[1]) == pytest.approx(found["euros_per_day"], abs=0.01)
        assert _numbers(row[2]) == pytest.approx(found["baseline_gain"], abs=0.01)
        assert _numbers(row[4]) == pytest.approx(found["mae"], abs=0.01)
        assert _numbers(row[5]) == pytest.approx(100 * found["coverage_80"], abs=0.1)
        assert row[7] == ("yes" if found["eligible"] else "no")
    rows = _table_after(text, f"<!-- challengers {plan} -->")
    verdicts = {r["challenger"]: r for r in saved["challengers"]}
    assert [r[0].strip("`") for r in rows] == list(verdicts)
    for row in rows:
        found = verdicts[row[0].strip("`")]
        assert _numbers(row[1]) == pytest.approx(found["euros_gain"], abs=0.01)
        assert row[4] == found["verdict"]


# T-235
@pytest.mark.parametrize("plan", PLANS)
def test_t235_no_other_candidate_replaces_the_champion(plan: str) -> None:
    saved = _summary("promotion", plan)
    others = {r["name"] for r in saved["candidates"]} - {saved["champion"]}
    verdicts = {r["challenger"]: r for r in saved["challengers"]}
    assert set(verdicts) == others
    for name, found in verdicts.items():
        assert found["verdict"] == "keep", name
        assert found["reasons"], name


# T-237
@pytest.mark.parametrize("plan", PLANS)
def test_t237_the_test_run_gives_back_its_euros(plan: str) -> None:
    saved = _summary("final", plan)
    folder = DATA / "decision" / "final" / f"test_{plan}"
    days = pl.read_parquet(folder / "days.parquet")
    again = euros.resettle(pl.read_parquet(folder / "plans.parquet"))
    keys = ["battery", "strategy", "delivery_day"]
    joined = days.join(again, on=keys, suffix="_again")
    assert joined.height == days.height
    assert (joined["euros"] - joined["euros_again"]).abs().to_numpy().max() < 0.005
    # every day of the test year is either scored or listed as left out
    assert str(TEST.first) <= saved["first"] <= saved["last"] <= str(TEST.last)
    left_out = {d for listed in saved["excluded_days"].values() for d in listed}
    assert saved["days"] + len(left_out) == (TEST.last - TEST.first).days + 1
    # only the champion, its members, the baselines and the ceiling
    recipe = fc.FORECASTERS[plan]
    assert saved["champion"] == recipe.name
    assert set(days["strategy"]) <= {
        recipe.name,
        *recipe.members,
        *promotion.BASELINES,
        "perfect_foresight",
    }


# T-237
@pytest.mark.parametrize("plan", PLANS)
def test_t237_the_test_mae_is_the_backtests(plan: str) -> None:
    saved = _summary("final", plan)
    recipe = fc.FORECASTERS[plan]
    forecasts = {recipe.name, *recipe.members}
    mae = {r["strategy"]: r["mae"] for r in saved["mae_and_euros"] if r["strategy"] in forecasts}
    assert set(mae) == forecasts
    if any(saved["excluded_days"].values()):
        pytest.skip("days were left out: the MAE is over fewer days than the backtest")
    for name, value in mae.items():
        folder = compare.latest_run(DATA / "backtests", name, plan, TEST.name)
        backtest = json.loads((folder / "summary.json").read_text())
        assert value == pytest.approx(backtest["overall"]["mae"], abs=0.01), name
        assert folder.name in saved["sources"].values()


# T-237
@pytest.mark.parametrize("plan", PLANS)
def test_t237_the_docs_tables_say_what_the_test_said(plan: str) -> None:
    saved = _summary("final", plan)
    text = DOC.read_text()
    rows = _table_after(text, f"<!-- final {plan} -->")
    reference = {s["strategy"]: s for s in saved["strategies"] if s["battery"] == "reference"}
    assert {r[0].strip("`") for r in rows} == set(reference)
    for row in rows:
        found = reference[row[0].strip("`")]
        assert _numbers(row[1]) == pytest.approx(found["euros_per_day"], abs=0.01)
        assert _numbers(row[2]) == pytest.approx(100 * found["capture_rate"], abs=0.1)
    pairs = _table_after(text, f"<!-- final paired {plan} -->")
    stored = {p["second"]: p for p in saved["paired"]}
    assert {r[0].strip("`") for r in pairs} == set(stored) == set(promotion.BASELINES)
    for row in pairs:
        pair = stored[row[0].strip("`")]
        low, high = (_numbers(x) for x in row[2].strip("[]").split(";"))
        assert _numbers(row[1]) == pytest.approx(pair["mean"], abs=0.01)
        assert (low, high) == pytest.approx((pair["low"], pair["high"]), abs=0.01)
