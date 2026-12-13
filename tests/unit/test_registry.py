"""Tests of the model registry of step 3.7 (D-060, D-061): T-171 to T-177, T-179 to T-181,
T-183. Made-up forecasters (`registry_samples`), a registry in a temporary folder.
"""

import dataclasses
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest
from mlflow.models import Model

from electricity_battery import cli
from electricity_battery.backtest import engine, probabilistic
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.registry import forecaster as fc
from electricity_battery.registry import rules, store
from electricity_battery.registry.store import CHALLENGER, CHAMPION, Registry
from tests.unit import registry_samples as rs

ROOT = Path(__file__).resolve().parents[2]
DAY = date(2025, 3, 1)


@pytest.fixture(scope="module")
def data() -> engine.BacktestData:
    return rs.data()


@pytest.fixture(autouse=True)
def _own_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)


@pytest.fixture
def reg(tmp_path: Path) -> Registry:
    return Registry(tmp_path, actor="tester")


def made(data: engine.BacktestData, day: date = DAY, **changes: dict[str, float]) -> fc.Forecaster:
    return fc.fit(data, rs.RECIPE, day, rs.recipes(**changes))


def rows_of(data: engine.BacktestData, day: date = DAY) -> pl.DataFrame:
    return engine.prediction_rows(data, day, rs.PLAN)


def register(reg: Registry, forecaster: fc.Forecaster) -> int:
    return reg.register(forecaster, data_version="data-test-00000000", commit="abc")


# ---------------------------------------------------------------- T-171


LOADER = """
import sys
from pathlib import Path
from electricity_battery.registry.store import Registry
from electricity_battery.backtest import engine, probabilistic
from tests.unit import registry_samples as rs
from datetime import date
reg = Registry(Path(sys.argv[1]))
rows = engine.prediction_rows(rs.data(), date.fromisoformat(sys.argv[2]), rs.PLAN)
reg.load(rs.PLAN, alias="champion").predict(rows).write_parquet(sys.argv[3])
reg.load(rs.PLAN, version=int(sys.argv[4])).predict(rows).write_parquet(sys.argv[5])
"""


# T-171
def test_t171_a_version_loaded_in_another_process_forecasts_the_same(
    data: engine.BacktestData, reg: Registry, tmp_path: Path
) -> None:
    forecaster = made(data)
    version = register(reg, forecaster)
    reg.promote(rs.PLAN, version, "first")
    expected = forecaster.predict(rows_of(data))
    by_alias, by_number = tmp_path / "alias.parquet", tmp_path / "number.parquet"
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    env.pop("MLFLOW_TRACKING_URI", None)
    done = subprocess.run(
        [sys.executable, "-c", LOADER, str(tmp_path), DAY.isoformat(), str(by_alias),
         str(version), str(by_number)],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )  # fmt: skip

    assert done.returncode == 0, done.stderr[-2000:]
    for path in (by_alias, by_number):
        loaded = pl.read_parquet(path)
        assert loaded.columns == expected.columns
        for column in ("prediction", *probabilistic.COLUMNS):
            gap = (loaded[column] - expected[column]).abs().max()
            assert isinstance(gap, float)
            assert gap < 1e-9
    assert (tmp_path / "mlflow" / "mlflow.db").exists()


# T-171
def test_t171_the_store_is_where_mlflow_tracking_uri_says(
    data: engine.BacktestData, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{elsewhere / 'registry.db'}")
    reg = Registry(tmp_path / "data")
    version = register(reg, made(data))

    assert (elsewhere / "registry.db").exists()
    assert any((elsewhere / "artifacts").rglob("forecaster.pkl"))
    assert not (tmp_path / "data" / "mlflow").exists()
    assert reg.load(rs.PLAN, version=version).decision_day == DAY


# T-171
def test_t171_a_version_is_named_by_alias_or_number_only(
    data: engine.BacktestData, reg: Registry
) -> None:
    version = register(reg, made(data))

    with pytest.raises(fc.RegistryError, match="alias or by number"):
        reg.load(rs.PLAN)
    with pytest.raises(fc.RegistryError, match="alias or by number"):
        reg.load(rs.PLAN, alias=CHAMPION, version=version)
    with pytest.raises(fc.RegistryError, match="unknown alias"):
        reg.load(rs.PLAN, alias="latest")
    with pytest.raises(fc.RegistryError, match="no version"):
        reg.load(rs.PLAN, alias=CHAMPION)  # registered, never promoted
    with pytest.raises(fc.RegistryError, match="no version"):
        reg.load(rs.PLAN, version=version + 1)


# ---------------------------------------------------------------- T-172


# T-172
def test_t172_rows_off_the_signature_are_refused_naming_the_columns(
    data: engine.BacktestData, reg: Registry
) -> None:
    rows = rows_of(data)
    loaded = reg.load(rs.PLAN, version=register(reg, made(data)))
    missing = rows.drop("price_lag1", "hour")
    wrong = rows.with_columns(pl.col("price_lag7").cast(pl.Float32))
    both = missing.with_columns(pl.col("price_lag7").cast(pl.Float32))

    for forecaster in (made(data), loaded):
        with pytest.raises(fc.SignatureError, match="missing hour, price_lag1"):
            forecaster.predict(missing)
        with pytest.raises(fc.SignatureError, match=r"price_lag7 \(Float32 instead of Float64\)"):
            forecaster.predict(wrong)
        with pytest.raises(fc.SignatureError, match="missing hour, price_lag1; wrong type"):
            forecaster.predict(both)
    extra = rows.with_columns(pl.lit(1.0).alias("not_in_the_signature"))
    assert loaded.predict(extra).equals(loaded.predict(rows))
    assert "price_lag1" in loaded.schema
    assert "not_in_the_signature" not in loaded.schema


# T-172
def test_t172_the_signature_is_saved_with_the_version(
    data: engine.BacktestData, reg: Registry, tmp_path: Path
) -> None:
    forecaster = made(data)
    register(reg, forecaster)
    saved = next((tmp_path / "mlflow" / "artifacts").rglob(store.SIGNATURE))

    assert json.loads(saved.read_text()) == dict(forecaster.schema)
    assert list(forecaster.schema) == fc.signature_columns(rs.PLAN)
    mlflow_form = Model.load(str(saved.parent)).signature
    assert mlflow_form is not None
    assert mlflow_form.inputs.input_names() == list(forecaster.schema)
    with pytest.raises(fc.RegistryError, match="lack the official plan's columns"):
        fc.schema_of(rows_of(data).drop("wind_fc"), rs.PLAN)


# ---------------------------------------------------------------- T-173


def _gate(results: list[rules.Gate], name: str) -> rules.Gate:
    return next(g for g in results if g.name == name)


# T-173
def test_t173_a_sound_refit_passes_every_gate(data: engine.BacktestData) -> None:
    champion = made(data)
    candidate = fc.fit(data, rs.RECIPE, DAY + timedelta(days=1), rs.recipes(), champion)
    results = rules.gates(lambda: candidate, champion, rows_of(data, DAY + timedelta(days=1)))

    assert [g.name for g in results] == ["loads", "signature", "forecast", "distance"]
    assert rules.passed(results), results


# T-173
def test_t173_each_gate_fails_on_its_own_case(data: engine.BacktestData) -> None:
    rows = rows_of(data)
    champion = made(data)

    def broken() -> fc.Forecaster:
        raise OSError("the file is cut")

    failed = rules.gates(broken, champion, rows)
    assert [(g.name, g.passed) for g in failed] == [("loads", False)]
    assert "the file is cut" in failed[0].detail

    other = dataclasses.replace(champion, schema={**champion.schema, "extra": "Float64"})
    assert not _gate(rules.gates(lambda: other, champion, rows), "signature").passed

    empty = dataclasses.replace(champion, parts=(fc.FittedPart("a", rs.NullModel(), DAY, DAY),))
    gap = _gate(rules.gates(lambda: empty, champion, rows), "forecast")
    assert not gap.passed
    assert "missing values" in gap.detail

    crossed = dataclasses.replace(
        champion, parts=(fc.FittedPart("a", rs.CrossedModel(), DAY, DAY),)
    )
    order = _gate(rules.gates(lambda: crossed, champion, rows), "forecast")
    assert not order.passed
    assert "cross" in order.detail

    far = made(data, a={"shift": 30.0}, b={"shift": 30.0})
    distance = _gate(rules.gates(lambda: far, champion, rows), "distance")
    assert not distance.passed
    assert "30.00 EUR/MWh" in distance.detail
    near = made(data, a={"shift": 20.0}, b={"shift": 20.0})
    assert rules.passed(rules.gates(lambda: near, champion, rows))


# T-173
def test_t173_with_no_champion_only_load_and_forecast_apply(data: engine.BacktestData) -> None:
    results = rules.gates(lambda: made(data), None, rows_of(data))

    assert [g.name for g in results] == ["loads", "forecast"]
    assert rules.passed(results)


# ---------------------------------------------------------------- T-174


# T-174
def test_t174_the_automatic_promotion_follows_d061(
    data: engine.BacktestData, reg: Registry
) -> None:
    first = register(reg, made(data))
    result = store.auto_promote(reg, rs.PLAN, first, rows_of(data))
    assert (result.action, reg.alias(rs.PLAN, CHAMPION)) == ("promote", first)

    sound = register(reg, made(data, DAY + timedelta(days=1)))
    result = store.auto_promote(reg, rs.PLAN, sound, rows_of(data, DAY + timedelta(days=1)))
    assert (result.action, reg.alias(rs.PLAN, CHAMPION)) == ("promote", sound)

    far = register(reg, made(data, DAY + timedelta(days=1), a={"shift": 60.0}))
    result = store.auto_promote(reg, rs.PLAN, far, rows_of(data, DAY + timedelta(days=1)))
    assert (result.action, reg.alias(rs.PLAN, CHAMPION)) == ("kept", sound)
    assert any(r.startswith("distance") for r in result.reasons)

    other = dataclasses.replace(rs.RECIPE, calibration_window=182)
    new_recipe = register(reg, fc.fit(data, other, DAY, rs.recipes()))
    result = store.auto_promote(reg, rs.PLAN, new_recipe, rows_of(data))
    assert result.action == "challenger"
    assert (reg.alias(rs.PLAN, CHAMPION), reg.alias(rs.PLAN, CHALLENGER)) == (sound, new_recipe)

    reg.rollback(rs.PLAN, "a test")  # freezes the plan
    frozen = register(reg, made(data, DAY + timedelta(days=2)))
    result = store.auto_promote(reg, rs.PLAN, frozen, rows_of(data, DAY + timedelta(days=2)))
    assert (result.action, reg.alias(rs.PLAN, CHAMPION)) == ("kept", first)
    assert "frozen" in result.reasons[0]
    assert [m["action"] for m in reg.moves(rs.PLAN)] == [
        "promote", "promote", "kept", "challenger", "rollback", "freeze", "kept",
    ]  # fmt: skip


# T-174
def test_t174_new_versions_follow_each_members_calendar(data: engine.BacktestData) -> None:
    recipes = rs.recipes()
    versions = [fc.fit(data, rs.RECIPE, DAY, recipes)]
    for k in range(1, 30):
        versions.append(fc.fit(data, rs.RECIPE, DAY + timedelta(days=k), recipes, versions[-1]))
    a = [v.part("a") for v in versions]
    b = [v.part("b") for v in versions]

    assert recipes["a"].fits == 30  # daily
    assert recipes["b"].fits == 5  # days 0, 7, 14, 21, 28
    assert [p.fitted_on for p in b if p is not None][6:8] == [DAY, DAY + timedelta(days=7)]
    assert b[13] is b[8]  # the same fit, kept as it was
    tuned = {p.tuned_on for p in b if p is not None}
    assert tuned == {DAY, DAY + timedelta(days=28)}  # re-tuned after 28 days only
    assert all(p is not None and p.tuned_on == DAY + timedelta(days=k) for k, p in enumerate(a))


# T-174
def test_t174_a_day_of_the_test_period_is_refused_without_final(
    data: engine.BacktestData,
) -> None:
    with pytest.raises(LockedPeriodError):
        fc.fit(data, rs.RECIPE, date(2025, 12, 5), rs.recipes())
    with pytest.raises(LockedPeriodError):
        fc.fit(data, rs.RECIPE, date(2025, 11, 30), rs.recipes())  # delivers 1 December


# ---------------------------------------------------------------- T-175


def _three_champions(data: engine.BacktestData, reg: Registry) -> list[int]:
    out = []
    for k in range(3):
        version = register(reg, made(data, DAY + timedelta(days=k)))
        reg.promote(rs.PLAN, version, f"champion {k}")
        out.append(version)
    return out


# T-175
def test_t175_rollback_goes_back_champion_by_champion_and_freezes(
    data: engine.BacktestData, reg: Registry, tmp_path: Path
) -> None:
    v1, v2, v3 = _three_champions(data, reg)

    assert reg.rollback(rs.PLAN, "worse in the evening") == v2
    assert reg.frozen(rs.PLAN)
    assert reg.rollback(rs.PLAN, "still worse") == v1
    with pytest.raises(fc.RegistryError, match="no earlier champion"):
        reg.rollback(rs.PLAN, "nothing left")
    back = [m for m in reg.moves(rs.PLAN) if m["action"] == "rollback"]
    assert [(m["from"], m["to"], m["why"], m["by"]) for m in back] == [
        (v3, v2, "worse in the evening", "tester"), (v2, v1, "still worse", "tester"),
    ]  # fmt: skip
    assert all(m["at"].endswith("+00:00") for m in back)
    assert Registry(tmp_path).moves(rs.PLAN) == reg.moves(rs.PLAN)  # survives a restart

    reg.unfreeze(rs.PLAN, "fixed")
    assert not reg.frozen(rs.PLAN)
    again = register(reg, made(data, DAY + timedelta(days=3)))
    result = store.auto_promote(reg, rs.PLAN, again, rows_of(data, DAY + timedelta(days=3)))
    assert result.action == "promote"


# T-175
def test_t175_rollback_skips_versions_that_were_never_champion(
    data: engine.BacktestData, reg: Registry
) -> None:
    v1 = register(reg, made(data))
    reg.promote(rs.PLAN, v1, "first")
    register(reg, made(data, a={"shift": 60.0}))  # v2: never champion
    v3 = register(reg, made(data, DAY + timedelta(days=1)))
    reg.promote(rs.PLAN, v3, "second")

    assert reg.rollback(rs.PLAN, "back") == v1


# T-175
def test_t175_rollback_without_an_earlier_champion_is_a_clear_error(
    data: engine.BacktestData, reg: Registry
) -> None:
    with pytest.raises(fc.RegistryError, match="no earlier champion"):
        reg.rollback(rs.PLAN, "empty registry")
    reg.promote(rs.PLAN, register(reg, made(data)), "only one")
    with pytest.raises(fc.RegistryError, match="no earlier champion"):
        reg.rollback(rs.PLAN, "only one champion")
    with pytest.raises(fc.RegistryError, match="no version 9"):
        reg.promote(rs.PLAN, 9, "a version that does not exist")


# ---------------------------------------------------------------- T-231, T-238 (D-068)

GOOD = rules.ChallengerEvidence(
    days=365, euros_gain=2.48, euros_low=1.38, euros_high=3.45, challenger_mae=11.0,
    champion_mae=11.5, coverage_80=0.80, model_tests_passed=True, shadow_days=56,
    shadow_euros_high=1.0,
)  # fmt: skip


# T-231
def test_t231_the_challenger_is_promoted_only_when_every_rule_holds() -> None:
    assert rules.challenger_verdict(GOOD) == ("promote", [])
    edges = {
        "MAE 5.0 % worse": dataclasses.replace(GOOD, challenger_mae=10.5, champion_mae=10.0),
        "coverage 77.0 %": dataclasses.replace(GOOD, coverage_80=0.770),
        "coverage 83.0 %": dataclasses.replace(GOOD, coverage_80=0.830),
        "a year to the day": dataclasses.replace(GOOD, days=365),
        "shadow interval reaching 0": dataclasses.replace(GOOD, shadow_euros_high=0.0),
    }
    for name, evidence in edges.items():
        assert rules.challenger_verdict(evidence) == ("promote", []), name
    cases = {
        "noise": (dataclasses.replace(GOOD, euros_gain=0.34, euros_low=-0.20, euros_high=0.78),
                  "not above 0"),
        "MAE 5.1 % worse": (dataclasses.replace(GOOD, challenger_mae=10.51, champion_mae=10.0),
                            "MAE 10.51"),
        "coverage 76.9 %": (dataclasses.replace(GOOD, coverage_80=0.769), "76.9%"),
        "coverage 83.1 %": (dataclasses.replace(GOOD, coverage_80=0.831), "83.1%"),
        "model tests": (dataclasses.replace(GOOD, model_tests_passed=False), "D-056"),
        "too few days": (dataclasses.replace(GOOD, days=364), "364 of 365"),
        "shadow loss": (dataclasses.replace(GOOD, shadow_euros_high=-0.1), "in shadow"),
    }  # fmt: skip
    for name, (evidence, text) in cases.items():
        verdict, reasons = rules.challenger_verdict(evidence)
        assert verdict == "keep", name
        assert len(reasons) == 1, name
        assert text in reasons[0], name
    assert rules.challenger_verdict(dataclasses.replace(GOOD, shadow_days=55)) == (
        "wait", ["55 of 56 days in shadow"],
    )  # fmt: skip
    every = dataclasses.replace(
        GOOD, days=300, euros_low=-1.0, challenger_mae=20.0, coverage_80=0.5,
        model_tests_passed=False, shadow_days=10,
    )  # fmt: skip
    verdict, reasons = rules.challenger_verdict(every)
    assert verdict == "keep"
    assert len(reasons) == 5  # every reason at once, even before the shadow


# T-238
def test_t238_a_challenger_that_meets_the_euro_rule_becomes_champion(
    data: engine.BacktestData, reg: Registry
) -> None:
    assert store.promote_challenger(reg, rs.PLAN, GOOD)[0] == "keep"  # none yet
    champion = register(reg, made(data))
    reg.promote(rs.PLAN, champion, "first")
    challenger = register(reg, fc.fit(data, dataclasses.replace(rs.RECIPE, scenarios=50), DAY,
                                      rs.recipes()))  # fmt: skip
    reg.set_challenger(rs.PLAN, challenger, "a new recipe")

    noise = dataclasses.replace(GOOD, euros_gain=0.34, euros_low=-0.20, euros_high=0.78)
    assert store.promote_challenger(reg, rs.PLAN, noise)[0] == "keep"
    waiting = dataclasses.replace(GOOD, shadow_days=20)
    assert store.promote_challenger(reg, rs.PLAN, waiting)[0] == "wait"
    assert reg.alias(rs.PLAN, CHAMPION) == champion
    assert store.promote_challenger(reg, rs.PLAN, GOOD) == ("promote", [])
    assert (reg.alias(rs.PLAN, CHAMPION), reg.alias(rs.PLAN, CHALLENGER)) == (challenger, None)
    assert "D-068" in reg.moves(rs.PLAN)[-1]["why"]


# ---------------------------------------------------------------- T-177


# T-177
def test_t177_cleanup_keeps_aliases_and_rollback_targets(
    data: engine.BacktestData, reg: Registry, tmp_path: Path
) -> None:
    today = date(2025, 4, 20)
    base = made(data)
    numbers = {}
    for back in (40, 38, 36, 34, 5):
        old = dataclasses.replace(base, decision_day=today - timedelta(days=back))
        numbers[back] = register(reg, old)
    reg.promote(rs.PLAN, numbers[38], "one")
    reg.promote(rs.PLAN, numbers[36], "two")
    reg.rollback(rs.PLAN, "back to one")  # pins 38
    reg.promote(rs.PLAN, numbers[34], "by hand")
    reg.set_challenger(rs.PLAN, numbers[40], "a new recipe")
    gone = reg.versions(rs.PLAN)[numbers[36]]
    folder = Path(reg.client.get_run(gone.run_id).info.artifact_uri.removeprefix("file://"))
    assert (folder / store.ARTIFACT).exists()

    assert reg.cleanup(rs.PLAN, today) == [numbers[36]]
    assert sorted(reg.versions(rs.PLAN)) == sorted(numbers[b] for b in (40, 38, 34, 5))
    assert not (folder / store.ARTIFACT).exists()
    assert reg.cleanup(rs.PLAN, today) == []
    assert reg.moves(rs.PLAN)[-1]["action"] == "removed"
    with pytest.raises(fc.RegistryError, match="holds an alias"):
        reg.remove(rs.PLAN, numbers[34], "the champion")


# T-177
def test_t177_the_rule_of_the_cleanup() -> None:
    today = date(2025, 4, 30)
    versions = {
        1: date(2025, 3, 30),
        2: date(2025, 3, 31),
        3: date(2025, 4, 1),
        4: date(2025, 3, 1),
    }

    assert rules.to_remove(versions, today, protected=set()) == [1, 4]
    assert rules.to_remove(versions, today, protected={4}) == [1]
    assert rules.to_remove(versions, today, protected=set(), keep_days=60) == []


# ---------------------------------------------------------------- T-179


# T-179
def test_t179_a_version_of_another_model_format_is_refused(
    data: engine.BacktestData, reg: Registry
) -> None:
    first = register(reg, made(data))
    reg.promote(rs.PLAN, first, "first")
    old = register(reg, made(data, DAY + timedelta(days=1)))
    reg.client.set_model_version_tag(store.model_name(rs.PLAN), str(old), "model_format", "0")

    with pytest.raises(fc.RegistryError, match="model format 0; this code reads format 1"):
        reg.load(rs.PLAN, version=old)
    result = store.auto_promote(reg, rs.PLAN, old, rows_of(data, DAY + timedelta(days=1)))
    assert result.action == "challenger"
    assert reg.alias(rs.PLAN, CHAMPION) == first


# ---------------------------------------------------------------- T-180


# T-180
def test_t180_the_two_plans_are_separate_models(data: engine.BacktestData, reg: Registry) -> None:
    fallback = dataclasses.replace(rs.RECIPE, plan="fallback")
    official_versions = _three_champions(data, reg)
    other = register(reg, fc.fit(data, fallback, DAY, rs.recipes()))
    reg.promote("fallback", other, "first")
    reg.rollback(rs.PLAN, "only the official plan")

    assert reg.alias("fallback", CHAMPION) == other == 1
    assert not reg.frozen("fallback")
    assert reg.alias(rs.PLAN, CHAMPION) == official_versions[1]
    loaded = reg.load("fallback", alias=CHAMPION)
    assert "wind_fc" in reg.load(rs.PLAN, alias=CHAMPION).schema
    assert "wind_fc" not in loaded.schema  # no forecasts for the delivery day (D-031)
    assert len(loaded.schema) < len(reg.load(rs.PLAN, alias=CHAMPION).schema)


# ---------------------------------------------------------------- T-181


# T-181
def test_t181_mlflow_telemetry_is_off_once_the_registry_is_imported() -> None:
    from mlflow.telemetry.utils import is_telemetry_disabled

    assert os.environ["MLFLOW_DISABLE_TELEMETRY"] == "true"
    assert is_telemetry_disabled()


# ---------------------------------------------------------------- T-183


@pytest.fixture
def cli_store(
    data: engine.BacktestData, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Registry:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(engine, "load_data", lambda store: data)  # the CLI calls it
    reg = Registry(tmp_path)
    _three_champions(data, reg)
    return reg


# T-183
def test_t183_status_rollback_and_unfreeze_from_the_command_line(
    cli_store: Registry, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["registry", "status", "--plan", rs.PLAN]) == 0
    out = capsys.readouterr().out
    assert "price-forecast-official: champion 3, challenger None, frozen False" in out

    assert cli.main(["registry", "rollback", "--plan", rs.PLAN, "--reason", "bad week"]) == 0
    assert "champion back to version 2" in capsys.readouterr().out
    assert cli_store.frozen(rs.PLAN)
    assert cli.main(["registry", "unfreeze", "--plan", rs.PLAN, "--reason", "fixed"]) == 0
    assert not cli_store.frozen(rs.PLAN)
    assert cli.main(["registry", "rollback", "--plan", "fallback", "--reason", "none"]) == 1
    assert "registry rollback failed: price-forecast-fallback has no earlier champion" in (
        capsys.readouterr().err
    )


# T-183
def test_t183_promote_auto_predict_and_cleanup_from_the_command_line(
    cli_store: Registry, data: engine.BacktestData, capsys: pytest.CaptureFixture[str]
) -> None:
    far = register(cli_store, made(data, DAY + timedelta(days=2), a={"shift": 80.0}))

    assert cli.main(["registry", "auto", "--plan", rs.PLAN, "--version", str(far)]) == 1
    assert "FAIL distance" in capsys.readouterr().out
    assert cli.main(["registry", "promote", "--plan", rs.PLAN, "--version", str(far),
                     "--reason", "by hand"]) == 0  # fmt: skip
    assert cli.main(["registry", "predict", "--plan", rs.PLAN, "--day", DAY.isoformat()]) == 0
    assert "prediction" in capsys.readouterr().out
    assert cli.main(["registry", "cleanup", "--plan", rs.PLAN, "--today", "2025-06-01"]) == 0
    assert "removed versions [1, 2, 3]" in capsys.readouterr().out
