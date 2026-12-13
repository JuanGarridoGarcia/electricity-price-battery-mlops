"""Step 4.5: the promotion rules (D-068), the first champion (D-069) and the one run on the
test period. T-232 evidence from saved data, never typed in; T-233 the first champion;
T-235 (synthetic part) a challenger that wins euros but breaks the calibration; T-236 the
test period is used once; T-238 one rule. T-231 and the registry's part of T-238 are in
tests/unit/test_registry.py; the real-data parts (T-234, T-235, T-237) in
tests/network/test_real_promotion.py."""

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.battery import baselines, euros, promotion
from electricity_battery.battery.model import REFERENCE
from electricity_battery.registry import rules
from tests.unit.test_euros import forecast
from tests.unit.test_strategies import price_table, wobbly

SRC = Path(__file__).resolve().parents[2] / "src" / "electricity_battery"
FIRST = date(2024, 12, 1)


def euro_days(series: dict[str, np.ndarray], first: date = FIRST) -> pl.DataFrame:
    """A euro run's day table (reference battery) from daily euros by strategy."""
    frames = []
    for name, values in series.items():
        frames.append(
            pl.DataFrame(
                {
                    "battery": "reference",
                    "strategy": name,
                    "delivery_day": [first + timedelta(days=i) for i in range(len(values))],
                    "euros": values.astype(float),
                    "max_euros": np.full(len(values), 200.0),
                }
            )
        )
    return pl.concat(frames)


def noisy(seed: int, level: float, days: int = 365) -> np.ndarray:
    return level + np.random.default_rng(seed).normal(0, 25, days)


BASE = noisy(0, 130.0)
SERIES = {
    "perfect_foresight": np.full(365, 200.0),
    "naive": BASE,
    "fixed_rule": BASE + 1.0,
    "mean7": BASE + 6.0,
    "champion": BASE + 16.0 + np.random.default_rng(1).normal(0, 5, 365),
    "close": BASE + 16.3 + np.random.default_rng(2).normal(0, 5, 365),
    "weak": BASE + 6.5 + np.random.default_rng(3).normal(0, 10, 365),
}
NAMES = ("champion", "close", "weak")
MAE = {"champion": 11.5, "close": 11.6, "weak": 13.0}
COVERAGE = dict.fromkeys(NAMES, 0.80)
TESTS = dict.fromkeys(NAMES, True)


# T-232
def test_t232_evidence_comes_from_the_saved_days() -> None:
    days = euro_days(SERIES | {"twin": SERIES["champion"].copy()})
    found = {c.name: c for c in promotion.candidates(
        days, MAE | {"twin": 11.5}, COVERAGE | {"twin": 0.8}, TESTS | {"twin": True})}  # fmt: skip
    assert found["champion"].best_baseline == "mean7"  # the ceiling is not a baseline
    twin = promotion.challenger_evidence(days, found["twin"], found["champion"])
    assert (twin.euros_gain, twin.euros_low, twin.euros_high) == (0.0, 0.0, 0.0)
    assert rules.challenger_verdict(twin)[0] == "keep"
    plus = euro_days({**SERIES, "plus": SERIES["champion"] + 5.0})
    better = promotion.candidates(plus, MAE | {"plus": 11.4}, COVERAGE | {"plus": 0.8},
                                  TESTS | {"plus": True})  # fmt: skip
    by_name = {c.name: c for c in better}
    evidence = promotion.challenger_evidence(plus, by_name["plus"], by_name["champion"])
    assert evidence.euros_gain == pytest.approx(5.0)
    assert evidence.euros_low == pytest.approx(5.0)
    assert evidence.days == 365
    assert rules.challenger_verdict(evidence)[0] == "wait"  # no shadow yet
    # the interval is step 4.3's bootstrap, with its seed
    pair = euros.paired(days, "close", "champion")
    close = promotion.challenger_evidence(days, found["close"], found["champion"])
    assert (close.euros_low, close.euros_high) == (pair.low, pair.high)
    # only the days both have
    short = euro_days(SERIES).filter(
        (pl.col("strategy") != "close") | (pl.col("delivery_day") < date(2025, 6, 1))
    )
    partial = {c.name: c for c in promotion.candidates(short, MAE, COVERAGE, TESTS)}
    assert promotion.challenger_evidence(short, partial["close"], partial["champion"]).days == 182


# T-232
def test_t232_missing_evidence_is_an_error_not_a_guess() -> None:
    days = euro_days(SERIES)
    with pytest.raises(promotion.PromotionError, match="close: no coverage"):
        promotion.candidates(days, MAE, {"champion": 0.8, "weak": 0.8}, TESTS)
    with pytest.raises(promotion.PromotionError, match="no baseline"):
        promotion.candidates(days.filter(pl.col("strategy").is_in(NAMES)), MAE, COVERAGE, TESTS)
    with pytest.raises(promotion.PromotionError, match="no forecast"):
        promotion.candidates(days.filter(~pl.col("strategy").is_in(NAMES)), MAE, COVERAGE, TESTS)


# T-233
def test_t233_the_first_champion_is_the_eligible_forecast_with_most_euros() -> None:
    days = euro_days(SERIES)
    found = promotion.candidates(days, MAE, COVERAGE, TESTS)
    champion, rows = promotion.first_champion(found)
    by_name = {r["name"]: r for r in rows}
    assert champion == "close"  # eligible, and a few cents more than "champion"
    assert by_name["champion"]["eligible"]
    assert not by_name["weak"]["eligible"]  # +0.5 against mean7: noise
    assert "not above 0" in by_name["weak"]["reasons"][0]  # type: ignore[index]
    broken = promotion.candidates(days, MAE, COVERAGE | {"close": 0.70}, TESTS)
    assert promotion.first_champion(broken)[0] == "champion"
    failing = promotion.candidates(days, MAE, COVERAGE, TESTS | {"close": False})
    assert promotion.first_champion(failing)[0] == "champion"


# T-233
def test_t233_no_eligible_forecast_means_no_champion_with_the_reasons() -> None:
    days = euro_days(SERIES)
    found = promotion.candidates(days, MAE, dict.fromkeys(NAMES, 0.70), TESTS)
    champion, rows = promotion.first_champion(found)
    assert champion is None
    assert all(not r["eligible"] and r["reasons"] for r in rows)
    summary = promotion.judge(days, MAE, dict.fromkeys(NAMES, 0.70), TESTS)
    assert summary["champion"] is None
    assert summary["challengers"] == []
    short = euro_days({k: v[:300] for k, v in SERIES.items()})
    assert promotion.first_champion(promotion.candidates(short, MAE, COVERAGE, TESTS))[0] is None


def test_t233_the_command_chooses_saves_and_judges_from_saved_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("RESULTS_COPY", raising=False)
    assert cli.main(["promotion", "--plan", "official"]) == 1
    assert "no euro run" in capsys.readouterr().err
    saved = tmp_path / "decision" / "euros" / "validation_official"
    saved.mkdir(parents=True)
    euro_days(SERIES).write_parquet(saved / "days.parquet")
    rows = [{"strategy": n, "mae": m} for n, m in (MAE | {"naive": 20.3, "mean7": 24.3}).items()]
    (saved / "summary.json").write_text(json.dumps({"mae_and_euros": rows}))

    def run(root: Path, recipe: str, plan: str, period: str) -> Path:
        folder = tmp_path / "runs" / recipe
        folder.mkdir(parents=True, exist_ok=True)
        held = {"calibrated_days": {"overall": {"interval_80": 0.80}}}
        (folder / "summary.json").write_text(json.dumps(held))
        return folder

    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", run)
    monkeypatch.setattr("electricity_battery.cli.backtest.load_data", lambda store: None)
    monkeypatch.setattr("electricity_battery.cli.backtest.calendar", lambda data, plan: None)
    monkeypatch.setattr("electricity_battery.cli.model_tests.best_recipe", lambda *a: "best")
    monkeypatch.setattr("electricity_battery.cli.model_tests.check_runs", lambda f, *a: f)
    monkeypatch.setattr(
        "electricity_battery.cli.model_tests.passed", lambda f: "close" not in f.name
    )
    assert cli.main(["promotion", "--plan", "official"]) == 0
    out = capsys.readouterr().out
    assert "official: champion champion (best baseline mean7)" in out
    summary = json.loads(
        (tmp_path / "decision" / "promotion" / "validation_official" / "summary.json").read_text()
    )
    by_name = {r["name"]: r for r in summary["candidates"]}
    assert set(by_name) == set(NAMES)
    assert by_name["close"]["reasons"] == ["the model tests of D-056 failed"]
    assert by_name["champion"]["coverage_80"] == 0.80
    assert {v["challenger"] for v in summary["challengers"]} == {"close", "weak"}
    assert summary["sources"]["close"] == "close_calibrated_w182"


# T-235
def test_t235_a_challenger_that_wins_euros_but_breaks_the_calibration_stays_out() -> None:
    days = euro_days({**SERIES, "rich": SERIES["champion"] + 8.0})
    found = {c.name: c for c in promotion.candidates(
        days, MAE | {"rich": 11.0}, COVERAGE | {"rich": 0.70}, TESTS | {"rich": True})}  # fmt: skip
    evidence = promotion.challenger_evidence(
        days, found["rich"], found["champion"], shadow_days=60, shadow_euros_high=9.0
    )
    assert evidence.euros_low > 0
    verdict, reasons = rules.challenger_verdict(evidence)
    assert verdict == "keep"
    assert reasons == ["80 % interval held 70.0%, outside 77% to 83%"]
    summary = promotion.judge(days, MAE | {"rich": 11.0}, COVERAGE | {"rich": 0.70},
                              TESTS | {"rich": True})  # fmt: skip
    verdicts = {v["challenger"]: v["verdict"] for v in summary["challengers"]}  # type: ignore[attr-defined]
    assert summary["champion"] == "close"
    assert verdicts["rich"] == "keep"
    assert verdicts["weak"] == "keep"


# T-236
@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return price_table(date(2024, 12, 1), date(2026, 1, 12), wobbly)


def test_t236_the_test_period_is_used_once(table: pl.DataFrame, tmp_path: Path) -> None:
    first, last = date(2026, 1, 10), date(2026, 1, 11)
    actual = baselines.actual_prices(table, first, last)
    run_args = (table, first, last, {"combination_with_mlp": forecast(first, last, wobbly)})
    with pytest.raises(LockedPeriodError, match="D-039"):
        euros.run_euros(*run_args, batteries={"reference": REFERENCE})
    run = euros.run_euros(*run_args, batteries={"reference": REFERENCE}, final=True)
    assert run.days["delivery_day"].n_unique() == actual["delivery_day"].n_unique()
    summary = promotion.final_report(run, "combination_with_mlp", 0.79, ("a", "b", "c"))
    assert summary["champion"] == "combination_with_mlp"
    assert [p["second"] for p in summary["paired"]] == list(promotion.BASELINES)  # type: ignore[attr-defined]
    target = promotion.final_target(tmp_path, "official")
    promotion.save_final(run, summary, target)
    assert (target / "days.parquet").exists()
    with pytest.raises(promotion.PromotionError, match="already used"):
        promotion.final_target(tmp_path, "official")
    assert promotion.final_target(tmp_path, "fallback").name == "test_fallback"


# T-236
def test_t236_the_command_needs_final_a_champion_and_the_registrys_recipe(
    table: pl.DataFrame,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("RESULTS_COPY", raising=False)
    assert cli.main(["final", "--plan", "official", "--final"]) == 1
    assert "no champion chosen yet" in capsys.readouterr().err
    decided = tmp_path / "decision" / "promotion" / "validation_official"
    decided.mkdir(parents=True)
    (decided / "summary.json").write_text(json.dumps({"champion": "combination_classics"}))
    assert cli.main(["final", "--plan", "official", "--final"]) == 1
    assert "not the registry's recipe" in capsys.readouterr().err
    (decided / "summary.json").write_text(json.dumps({"champion": "combination_with_mlp"}))
    run_folder = tmp_path / "run"
    run_folder.mkdir()
    (run_folder / "summary.json").write_text(
        json.dumps({"calibrated_days": {"overall": {"interval_80": 0.79}}})
    )
    first, last = date(2025, 12, 1), date(2026, 1, 12)
    monkeypatch.setattr(
        cli, "read_clean", lambda store: type("C", (), {"table": table, "version": "v"})()
    )
    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", lambda *args: run_folder)
    monkeypatch.setattr(
        "electricity_battery.cli.euros.forecast_prices",
        lambda folder: forecast(first, last, wobbly),
    )
    monkeypatch.setattr("electricity_battery.cli.PERIODS", {"test": type("P", (), {
        "name": "test", "use": "once", "first": first, "last": last})()})  # fmt: skip
    assert cli.main(["final", "--plan", "official"]) == 1  # without --final
    assert "D-039" in capsys.readouterr().err
    assert cli.main(["final", "--plan", "official", "--final"]) == 0
    assert "80 % interval of the calibrated champion held 79.0%" in capsys.readouterr().out
    saved = json.loads(
        (tmp_path / "decision" / "final" / "test_official" / "summary.json").read_text()
    )
    assert saved["members"] == [
        "lear_ensemble", "lightgbm_from_2023", "mlp_lear_inputs_from_2019"
    ]  # fmt: skip
    assert cli.main(["final", "--plan", "official", "--final"]) == 1
    assert "already used" in capsys.readouterr().err


# T-238
def test_t238_one_rule_no_trace_of_the_mae_rule() -> None:
    old = ("backtest_gain", "backtest_p", "shadow_mae", "SHADOW_MARGIN", "P_VALUE")
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for name in old:
            assert name not in text, f"{path.name}: {name}"
    assert "D-068" in (SRC / "registry" / "store.py").read_text(encoding="utf-8")
