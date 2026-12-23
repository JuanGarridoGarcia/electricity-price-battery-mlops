"""France as a group of features (D-097): only what is known at each plan's hour (D-076),
off in the base model so the champion does not change, and the ablation that compares the
champion with the same combination whose LightGBM has the group (T-328 to T-334).

The French rows are made up and say where they come from (never real data, T-14): the
French price is Spain's coded price (`feature_samples`) plus `FR_APART`, except in the
hours listed as coupled, where it is Spain's; the border capacities are a base per series
plus the Madrid hour; the nuclear generation of day n is `NUCLEAR + 100 * n + hour`."""

import dataclasses
import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from electricity_battery.backtest import gbm, model_tests
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.engine import BacktestData, run
from electricity_battery.backtest.probabilistic import COLUMNS
from electricity_battery.backtest.recipes import Expanding
from electricity_battery.battery import france
from electricity_battery.clean.table import build_table
from electricity_battery.features.build import features
from electricity_battery.features.catalogue import BASE_GROUPS, FEATURES, GROUPS, columns
from electricity_battery.ingest.timeutil import days
from electricity_battery.registry.forecaster import FORECASTERS
from tests.unit.feature_samples import code, coded_data
from tests.unit.model_samples import model_data
from tests.unit.quality_samples import entsoe_rows

MADRID = ZoneInfo("Europe/Madrid")
FR_APART = 5.0
NUCLEAR = 40000.0
CAPACITY = {
    "capacity_offered_fr_es": 2000.0,
    "capacity_forecast_fr_es": 1000.0,
    "capacity_offered_es_fr": 3000.0,
    "capacity_forecast_es_fr": 1500.0,
}
FRANCE = [
    "fr_price_lag1",
    "fr_price_lag1_mean",
    "spread_es_fr_lag1_mean",
    "coupled_es_fr_lag1",
    "capacity_fr_es",
    "capacity_es_fr",
    "fr_nuclear_lag2_mean",
]
PRICES_OF_D = FRANCE[:4]
# The columns of the base model before France (T-328): the champion's inputs.
BASE_OFFICIAL = [
    "hour", "quarter", "weekday", "month", "weekend", "holiday_national", "holiday_share",
    "price_lag1", "price_lag2", "price_lag3", "price_lag7", "price_lag1_mean",
    "price_lag1_min", "price_lag1_max", "price_lag1_std", "price_week_mean", "demand_fc",
    "wind_fc", "solar_fc", "wind_solar_fc", "residual_fc", "residual_fc_mean",
    "residual_fc_max", "demand_fc_lag1", "wind_fc_lag1", "solar_fc_lag1", "demand_fc_lag7",
    "wind_solar_fc_lag7", "gas_price", "gas_age_days", "gas_change_7d",
    "quarter_hour_market", "iberian_exception",
]  # fmt: skip
OFFICIAL_ONLY = {
    "demand_fc", "wind_fc", "solar_fc", "wind_solar_fc", "residual_fc", "residual_fc_mean",
    "residual_fc_max",
}  # fmt: skip
BASE_FALLBACK = [c for c in BASE_OFFICIAL if c not in OFFICIAL_ONLY]
# Every recipe that existed before France, as the run ids read them (T-333).
OLD_RECIPES = 19
OLD_FINGERPRINT = "a0fc0501da7084f59bf6697ee21d7edef85c38358557993ab4a9ad116752a8bf"

QUARTERS = (date(2026, 3, 2), date(2026, 3, 12))  # quarter-hour days; decision on the 10th
DECISION = date(2026, 3, 10)
COUPLED_HOURS = tuple(range(6))  # 00:00 to 06:00 of every day: 24 of 96 quarters


def coded_france(
    first: date, last: date, coupled_hours: tuple[int, ...] = COUPLED_HOURS
) -> pl.DataFrame:
    """Every French series of `first` to `last`, coded as the module's docstring says."""
    rows = pl.concat([entsoe_rows(d) for d in days(first, last)])
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid")
    n = (pl.col("delivery_day") - pl.lit(first)).dt.total_days()
    second = (
        (local.dt.hour() == 2)
        & (local.dt.dst_offset() == pl.duration(hours=0))
        & (local.dt.month() == 10)
    )
    es = 1000.0 * n + 10.0 * local.dt.hour() + local.dt.minute() // 15 + 0.5 * second
    fr = pl.when(local.dt.hour().is_in(list(coupled_hours))).then(es).otherwise(es + FR_APART)
    value = (
        pl.when(pl.col("query") == "price")
        .then(fr)
        .when((pl.col("query") == "generation_actual") & (pl.col("psr_type") == "B14"))
        .then(NUCLEAR + 100.0 * n + local.dt.hour())
        .otherwise(pl.col("value"))
    )
    for name, base in CAPACITY.items():
        query, direction = name.rsplit("_", 2)[0], name.split("_")[-2:]
        flow = f"{direction[0].upper()}>{direction[1].upper()}"
        value = (
            pl.when((pl.col("query") == query) & (pl.col("direction") == flow))
            .then(base + local.dt.hour())
            .otherwise(value)
        )
    return rows.with_columns(value.cast(pl.Float64).alias("value"))


def table(first: date, last: date, french: pl.DataFrame | None) -> pl.DataFrame:
    data = coded_data(first, last)
    return build_table(data.omie_raw, data.esios_raw, data.gas_raw, french)


def at(
    frame: pl.DataFrame, plan: str, delivery_day: date, hour: int, minute: int = 0
) -> dict[str, object]:
    start = datetime(*delivery_day.timetuple()[:3], hour, minute, tzinfo=MADRID)
    found = frame.filter(
        (pl.col("plan") == plan)
        & (pl.col("delivery_day") == delivery_day)
        & (pl.col("delivery_start") == pl.lit(start).dt.convert_time_zone("UTC"))
    )
    assert found.height == 1
    return found.row(0, named=True)


@pytest.fixture(scope="module")
def quarters() -> pl.DataFrame:
    return features(table(*QUARTERS, coded_france(*QUARTERS)), DECISION, DECISION)


# T-328
def test_t328_france_is_a_group_of_seven_features_off_in_the_base_model() -> None:
    assert [f.name for f in FEATURES if f.group == "france"] == FRANCE
    assert "france" in GROUPS
    assert "france" not in BASE_GROUPS
    assert columns("official") == BASE_OFFICIAL
    assert columns("fallback") == BASE_FALLBACK
    for plan in ("official", "fallback"):
        assert columns(plan, (*BASE_GROUPS, "france")) == [*columns(plan), *FRANCE]


# T-329
def test_t329_both_plans_see_the_french_price_of_d_and_never_tomorrow_s(
    quarters: pl.DataFrame,
) -> None:
    tomorrow = DECISION + timedelta(days=1)
    for plan in ("official", "fallback"):
        got = at(quarters, plan, tomorrow, 12, 30)
        # Day D's French price (published 18:00 on D - 1); tomorrow's (18:00 on D) is later.
        assert got["fr_price_lag1"] == pytest.approx(code(QUARTERS[0], DECISION, 12, 2) + FR_APART)


# T-329
def test_t329_offered_capacity_only_in_the_official_plan_the_forecast_otherwise(
    quarters: pl.DataFrame,
) -> None:
    tomorrow = DECISION + timedelta(days=1)
    official = at(quarters, "official", tomorrow, 9, 45)
    fallback = at(quarters, "fallback", tomorrow, 9, 45)
    # 11:00 on D for the offered capacity, 08:00 for the forecast one (D-076).
    assert official["capacity_fr_es"] == CAPACITY["capacity_offered_fr_es"] + 9
    assert official["capacity_es_fr"] == CAPACITY["capacity_offered_es_fr"] + 9
    assert fallback["capacity_fr_es"] == CAPACITY["capacity_forecast_fr_es"] + 9
    assert fallback["capacity_es_fr"] == CAPACITY["capacity_forecast_es_fr"] + 9


# T-329
def test_t329_without_the_offered_capacity_the_official_plan_takes_the_forecast() -> None:
    tomorrow = DECISION + timedelta(days=1)
    french = coded_france(*QUARTERS).filter(
        ~((pl.col("query") == "capacity_offered") & (pl.col("delivery_day") == tomorrow))
    )
    got = features(table(*QUARTERS, french), DECISION, DECISION)
    official = at(got, "official", tomorrow, 20)
    assert official["capacity_fr_es"] == CAPACITY["capacity_forecast_fr_es"] + 20
    assert official["capacity_es_fr"] == CAPACITY["capacity_forecast_es_fr"] + 20


# T-330
def test_t330_daily_french_prices_by_hand(quarters: pl.DataFrame) -> None:
    got = at(quarters, "official", DECISION + timedelta(days=1), 3)
    n = (DECISION - QUARTERS[0]).days
    spain_mean = 1000.0 * n + 10.0 * 11.5 + 1.5  # hours 0 to 23, quarters 0 to 3
    apart = 72 / 96  # 18 of 24 hours apart
    assert got["fr_price_lag1"] == pytest.approx(code(QUARTERS[0], DECISION, 3))  # coupled
    assert got["coupled_es_fr_lag1"] == pytest.approx(0.25)
    assert got["spread_es_fr_lag1_mean"] == pytest.approx(-FR_APART * apart)
    assert got["fr_price_lag1_mean"] == pytest.approx(spain_mean + FR_APART * apart)


# T-330
@pytest.mark.parametrize(
    ("first", "last", "decision", "hour", "minute", "source_hour", "source_minute"),
    [
        # An hourly D (30 Sep 2025) gives its hour to the four quarters of 1 Oct.
        (date(2025, 9, 25), date(2025, 10, 2), date(2025, 9, 30), 10, 45, 10, 0),
        # Spring change: D (29 Mar 2026) has no 02:00; the 02:00 of the 30th takes 01:00.
        (date(2026, 3, 24), date(2026, 3, 31), date(2026, 3, 29), 2, 15, 1, 15),
    ],
)
def test_t330_the_same_period_of_d_on_hourly_days_and_the_clock_change(
    first: date,
    last: date,
    decision: date,
    hour: int,
    minute: int,
    source_hour: int,
    source_minute: int,
) -> None:
    got = features(table(first, last, coded_france(first, last, ())), decision, decision)
    row = at(got, "official", decision + timedelta(days=1), hour, minute)
    expected = code(first, decision, source_hour, source_minute // 15) + FR_APART
    assert row["fr_price_lag1"] == pytest.approx(expected, abs=0.005)


# T-331
def test_t331_nuclear_is_the_mean_of_d_minus_1_never_d_and_null_without_it() -> None:
    french = coded_france(*QUARTERS)
    got = at(features(table(*QUARTERS, french), DECISION, DECISION), "official",
             DECISION + timedelta(days=1), 15)  # fmt: skip
    n = (DECISION - timedelta(days=1) - QUARTERS[0]).days
    assert got["fr_nuclear_lag2_mean"] == pytest.approx(NUCLEAR + 100.0 * n + 11.5)
    # Day D's values change nothing, even those already known at the plan's hour.
    nuclear = (pl.col("query") == "generation_actual") & (pl.col("psr_type") == "B14")
    today = nuclear & (pl.col("delivery_day") == DECISION)
    moved = french.with_columns(
        pl.when(today).then(pl.col("value") + 9999.0).otherwise(pl.col("value")).alias("value")
    )
    again = at(features(table(*QUARTERS, moved), DECISION, DECISION), "official",
               DECISION + timedelta(days=1), 15)  # fmt: skip
    assert again["fr_nuclear_lag2_mean"] == got["fr_nuclear_lag2_mean"]
    gone = french.filter(~(nuclear & (pl.col("delivery_day") == DECISION - timedelta(days=1))))
    none = at(features(table(*QUARTERS, gone), DECISION, DECISION), "official",
              DECISION + timedelta(days=1), 15)  # fmt: skip
    assert none["fr_nuclear_lag2_mean"] is None


# T-332
def test_t332_with_or_without_france_every_other_column_is_the_same() -> None:
    first, last = QUARTERS[0], QUARTERS[1] - timedelta(days=1)
    with_france = features(table(*QUARTERS, coded_france(*QUARTERS)), first, last)
    without = features(table(*QUARTERS, None), first, last)
    others = [c for c in with_france.columns if c not in FRANCE]
    assert_frame_equal(with_france.select(others), without.select(others))
    assert without.select(FRANCE).null_count().row(0) == (without.height,) * len(FRANCE)


# T-332
def test_t332_a_day_without_french_price_leaves_only_its_features_empty() -> None:
    french = coded_france(*QUARTERS)
    gap = french.filter(~((pl.col("query") == "price") & (pl.col("delivery_day") == DECISION)))
    full = features(table(*QUARTERS, french), DECISION, DECISION)
    holed = features(table(*QUARTERS, gap), DECISION, DECISION)
    kept = [c for c in full.columns if c not in PRICES_OF_D]
    assert_frame_equal(full.select(kept), holed.select(kept))
    assert holed.select(PRICES_OF_D).null_count().row(0) == (holed.height,) * len(PRICES_OF_D)


def _with_france(data: BacktestData, seed: int) -> BacktestData:
    """Made-up French columns (noise) on the model test data."""
    rng = np.random.default_rng(seed)
    rows = data.features
    extra = [pl.Series(c, rng.normal(0.0, 1.0, rows.height)) for c in FRANCE]
    return dataclasses.replace(data, features=rows.with_columns(extra))


# T-333
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t333_the_french_lightgbm_has_its_inputs_plus_france(plan: str) -> None:
    data = _with_france(model_data(date(2024, 1, 1), date(2024, 2, 29), seed=347), 347)
    train = data.features.filter(pl.col("plan") == plan).join(
        data.final_labels(), on="delivery_start", how="left"
    )
    base = gbm.inputs_of(train)
    assert gbm.inputs_of(train, extra_groups=("france",)) == [*base, *FRANCE]
    for name in ("lightgbm_from_2023_france", "lightgbm_from_2019_weighted_france"):
        recipe = RECIPES[name]
        original = RECIPES[name.removesuffix(france.SUFFIX)]
        assert dataclasses.replace(recipe, name=original.name, extra_groups=()) == original  # type: ignore[type-var]
        assert recipe.params()["features"].endswith(" and france")


# T-333
def test_t333_the_recipes_that_existed_keep_their_parameters_and_run_ids() -> None:
    old = {
        n: {
            "params": r.params(),
            "window": r.window.describe(),
            "refit": r.refit_every,
            "retune": r.retune_every,
        }
        for n, r in sorted(RECIPES.items())
        if not n.endswith(france.SUFFIX)
    }
    text = json.dumps(old, sort_keys=True, default=str).encode()
    assert len(old) == OLD_RECIPES
    assert hashlib.sha256(text).hexdigest() == OLD_FINGERPRINT
    # An ablation is never a model-test reference (D-056), as the one of step 3.4.
    assert "_france" in model_tests.NOT_A_CANDIDATE


# T-333
def test_t333_the_french_lightgbm_passes_the_leak_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The audit is what is checked, not the tuning: fixed settings instead of the grid.
    fixed = {"settings": gbm.AUDIT_SETTINGS, "trees": dict.fromkeys(COLUMNS, 50)}
    monkeypatch.setattr(gbm, "tune", lambda *args: fixed)
    data = _with_france(model_data(date(2023, 12, 1), date(2024, 1, 20), seed=92), 92)
    recipe = gbm.Gbm("lightgbm_t347_france", Expanding(date(2023, 12, 1)), extra_groups=("france",))
    result = run(
        recipe, data, "official", date(2024, 1, 18), date(2024, 1, 20), tmp_path, commit="t347",
        audit_days=2,
    )  # fmt: skip
    assert result.summary["leak_audit"]["result"] == "passed"
    assert len(result.summary["leak_audit"]["days"]) == 2


# T-334
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t334_the_french_combination_is_the_champion_with_its_lightgbm_swapped(
    plan: str,
) -> None:
    champion = FORECASTERS[plan].members
    swapped = france.members(plan)
    assert len(swapped) == len(champion)
    for old, new in zip(champion, swapped, strict=True):
        assert new == (old + "_france" if old.startswith("lightgbm_") else old)
        assert new in RECIPES
    assert france.champion(plan) == "combination_with_mlp"


# T-334
def test_t334_the_ablation_is_judged_as_a_challenger_by_d068() -> None:
    from tests.unit.test_promotion import COVERAGE, MAE, SERIES, TESTS, euro_days

    names = {"champion": "combination_with_mlp", "weak": france.COMBINATION}
    kept = ("perfect_foresight", "naive", "fixed_rule", "mean7", *names)
    days = euro_days({names.get(k, k): SERIES[k] for k in kept})
    summary = france.judge(
        days,
        {v: MAE[k] for k, v in names.items()},
        {v: COVERAGE[k] for k, v in names.items()},
        {v: TESTS[k] for k, v in names.items()},
        "official",
    )
    # The made-up challenger earns about 9.5 EUR/day less: the champion stays (D-068).
    assert summary["verdict"] == "keep"
    assert summary["evidence"]["euros_high"] < 0
    assert summary["members"]["challenger"] == list(france.members("official"))
    with pytest.raises(france.FranceError, match="lacks"):
        france.judge(days.filter(pl.col("strategy") != france.COMBINATION), MAE, COVERAGE,
                     TESTS, "official")  # fmt: skip


# T-334
def test_t334_a_champion_without_lightgbm_has_nothing_to_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    only_lear = dataclasses.replace(FORECASTERS["official"], members=("lear_ensemble",))
    monkeypatch.setitem(FORECASTERS, "official", only_lear)  # the same dict france reads
    with pytest.raises(france.FranceError, match="no LightGBM"):
        france.members("official")


# T-334, and the tables of T-336
def test_t334_make_france_judges_saves_and_fills_the_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from types import SimpleNamespace

    from electricity_battery import cli
    from tests.unit.test_promotion import COVERAGE, MAE, SERIES, euro_days

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("RESULTS_COPY", raising=False)
    names = {"champion": "combination_with_mlp", "weak": france.COMBINATION}
    kept = ("perfect_foresight", "naive", "fixed_rule", "mean7", *names)
    days_ = euro_days({names.get(k, k): SERIES[k] for k in kept})
    lightgbm_mae = {"lightgbm_from_2023": 11.69, "lightgbm_from_2023_france": 12.10}

    def latest(root: Path, recipe: str, plan: str, period: str) -> Path:
        folder = tmp_path / "runs" / recipe
        folder.mkdir(parents=True, exist_ok=True)
        held = {
            "calibrated_days": {"overall": {"interval_80": COVERAGE[_back(recipe)]}},
            "overall": {"mae": lightgbm_mae.get(recipe, 0.0)},
        }
        (folder / "summary.json").write_text(json.dumps(held))
        return folder

    def _back(recipe: str) -> str:
        return "weak" if france.COMBINATION in recipe else "champion"

    mae = pl.DataFrame({"strategy": list(names.values()), "mae": [MAE[k] for k in names]})
    monkeypatch.setattr(
        "electricity_battery.cli.read_clean",
        lambda store: SimpleNamespace(table=None, version="data-test"),
    )
    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", latest)
    monkeypatch.setattr("electricity_battery.cli.backtest.load_data", lambda store: None)
    monkeypatch.setattr("electricity_battery.cli.backtest.calendar", lambda data, plan: None)
    monkeypatch.setattr("electricity_battery.cli.euros.forecast_prices", lambda folder: None)
    monkeypatch.setattr(
        "electricity_battery.cli.euros.run_euros",
        lambda *a, **k: SimpleNamespace(plans=None, days=days_),
    )
    monkeypatch.setattr("electricity_battery.cli.euros.mae_and_euros", lambda p, d: mae)
    monkeypatch.setattr("electricity_battery.cli.model_tests.best_recipe", lambda *a: "best")
    monkeypatch.setattr("electricity_battery.cli.model_tests.check_runs", lambda f, *a: f)
    monkeypatch.setattr("electricity_battery.cli.model_tests.passed", lambda f: True)
    assert cli.main(["france", "--plan", "official"]) == 0
    assert "official: combination_with_mlp_france against combination_with_mlp" in (
        capsys.readouterr().out
    )
    saved = tmp_path / "decision" / "france" / "validation_official" / "summary.json"
    summary = json.loads(saved.read_text())
    assert summary["verdict"] == "keep"
    assert summary["data_version"] == "data-test"
    assert summary["lightgbm_mae"] == lightgbm_mae
    assert summary["days"] == days_["delivery_day"].n_unique()
    rows = france.cells(summary)
    assert [r[0] for r in rows] == ["without France (champion)", "with France", "difference"]
    assert rows[0][3] == f"{100 * COVERAGE['champion']:.1f} %"
    assert rows[2][4] == "keep"
    assert rows[2][1].startswith("-")
    assert france.lightgbm_cells(summary) == [
        "`lightgbm_from_2023`", "11.69", "`lightgbm_from_2023_france`", "12.10", "+0.41"
    ]  # fmt: skip
