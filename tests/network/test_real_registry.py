"""T-182: the registry with the real candidate. Three consecutive days of the validation
period of the official plan are registered as the daily job would (the first from the
members of the backtest run, the next two fitted by `registry.forecaster.fit` on its own
calendar, refitting LEAR every day and LightGBM and the network on their weekly day), plus
one day of the fallback plan. Each version, loaded back from the store, forecasts what the
backtest's combination forecast; each weighs under 50 MB; and the gates promote every one
of them with no false alarm. T-185: the table of refit policies in docs/backtest.md says
what the runs say.

Needs the real data and the validation runs in DATA_DIR, so it runs with the network tests,
outside the CI (about 6 minutes: each network fit takes about 2). The test period is never
touched.
"""

import json
import time
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import engine
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.ingest.tables import RawStore
from electricity_battery.registry import forecaster as fc
from electricity_battery.registry import rules
from electricity_battery.registry.store import CHAMPION, Registry, auto_promote
from tests.network.test_real_models import DATA, _fmt, _run_folder, _table

pytestmark = pytest.mark.network
# Delivery days 22 to 24 November 2025: LightGBM and the network are refitted on the 23rd
# (day 357 of the period, a multiple of 7) with the tuning of day 273 (no re-tuning).
DELIVERY = [date(2025, 11, 22), date(2025, 11, 23), date(2025, 11, 24)]
FALLBACK_DAY = date(2025, 11, 20)
LEVELS = ["prediction", "q05", "q10", "q25", "q50", "q75", "q90", "q95"]
SIZE_LIMIT = 50e6
TOLERANCE = 1e-6
POLICIES = [
    "lear_ensemble",
    "lear_ensemble_refit7",
    "lear_ensemble_refit91",
    "lear_ensemble_refit365",
    "lightgbm_from_2023",
    "lightgbm_from_2023_refit91",
    "lightgbm_from_2023_refit365",
]


def _largest_gap(forecast: pl.DataFrame, stored: pl.DataFrame) -> float:
    assert forecast.height == stored.height
    joined = forecast.join(stored, on="delivery_start", suffix="_run")
    assert joined.height == stored.height
    gaps = [(joined[c] - joined[f"{c}_run"]).abs().max() for c in LEVELS]
    return max(float(g) for g in gaps)  # type: ignore[arg-type]


def _stored_day(combination: Path, delivery: date) -> pl.DataFrame:
    return pl.read_parquet(combination / "days" / f"{delivery.isoformat()}.parquet")


# T-182
@pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data here: make features")
def test_t182_registered_versions_forecast_as_the_backtest_and_pass_the_gates(
    tmp_path: Path,
) -> None:
    assert all(d in VALIDATION.days() for d in [*DELIVERY, FALLBACK_DAY])
    data = engine.load_data(RawStore(DATA))
    reg = Registry(tmp_path, actor="test")
    report = []
    for plan, days in (("official", DELIVERY), ("fallback", [FALLBACK_DAY])):
        recipe = fc.FORECASTERS[plan]
        combination = _run_folder(recipe.name, plan)
        spec = json.loads((combination / "spec.json").read_text())
        assert tuple(spec["params"]["recipes"]) == recipe.members
        previous = None
        for delivery in days:
            decision = delivery - timedelta(days=1)
            rows = engine.prediction_rows(data, decision, plan)
            started = time.monotonic()
            if previous is None:
                members = engine.fitted_members(data, combination, delivery, RECIPES)
                made = fc.from_members(recipe, decision, members, rows)
            else:
                made = fc.fit(data, recipe, decision, RECIPES, previous)
            seconds = time.monotonic() - started
            version = reg.register(made, data_version=data.version, commit="test")
            result = auto_promote(reg, plan, version, rows)
            loaded = reg.load(plan, version=version)
            gap = _largest_gap(loaded.predict(rows), _stored_day(combination, delivery))
            size = int(reg.tags(plan, version)["size_bytes"])
            distance = next((g.detail for g in result.gates if g.name == "distance"), "first")
            report.append(f"{plan} {delivery}: {seconds:.0f} s, {size / 1e6:.1f} MB, gap "
                          f"{gap:.1e}, {result.action}, distance {distance}")  # fmt: skip
            print(report[-1])
            assert gap <= TOLERANCE, report[-1]
            assert size < SIZE_LIMIT, report[-1]
            assert result.action == rules.PROMOTE, (report[-1], result.reasons)
            assert all(g.passed for g in result.gates), result.gates
            assert reg.alias(plan, CHAMPION) == version
            previous = loaded
    # LEAR was fitted again on each day; LightGBM and the network only on the 23rd.
    official = reg.load("official", alias=CHAMPION)
    fitted = {p.name: p.fitted_on for p in official.parts}
    assert fitted["lear_ensemble"] == DELIVERY[-1] - timedelta(days=1)
    assert fitted["lightgbm_from_2023"] == DELIVERY[1] - timedelta(days=1)
    assert fitted["mlp_lear_inputs_from_2019"] == DELIVERY[1] - timedelta(days=1)


# T-185
@pytest.mark.skipif(not (DATA / "backtests").exists(), reason="no backtest runs here")
def test_t185_the_refit_policy_table_says_what_the_runs_say() -> None:
    table = _table("### Refit policies")
    assert sorted(name for name, _plan in table) == sorted(POLICIES)
    for name in POLICIES:
        summary = json.loads((_run_folder(name, "official") / "summary.json").read_text())
        overall = summary["overall"]
        recipe = RECIPES[name]
        assert overall["days"] == len(VALIDATION.days()), name
        assert summary["leak_audit"]["result"] == "passed", name
        assert table[name, "official"] == [
            str(recipe.refit_every),
            str(recipe.retune_every),
            _fmt(overall["mae"]),
            _fmt(overall["rmse"]),
            _fmt(overall.get("pinball")),
            _fmt(overall.get("interval_80"), percent=True),
        ], name
