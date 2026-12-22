"""Tests of the backtest engine (step 3.1, D-039 to D-041): T-90 to T-99, T-102."""

import dataclasses
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest import engine
from electricity_battery.backtest.engine import (
    BacktestData,
    BacktestError,
    LeakError,
    NotReproducibleError,
    RunResult,
    RunSpec,
    period_of,
    run,
    training_rows,
)
from electricity_battery.backtest.metrics import daily, summary
from electricity_battery.backtest.periods import (
    DIAGNOSTIC,
    LIVE_FROM,
    PERIODS,
    TEST,
    VALIDATION,
    LockedPeriodError,
    check_lock,
)
from electricity_battery.backtest.recipes import Expanding, NaiveDaily, Recipe, Rolling
from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.clean.query import decision_time
from electricity_battery.features.labels import TARGET
from tests.unit.backtest_samples import Constant, FromFunction, Spy, synthetic

HEADER = "| When | Recipe | Plan | Commit | Data version | Run id |\n|---|---|---|---|---|---|\n"


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


# ---------------------------------------------------------------- T-90 periods


# T-90
def test_t90_periods_by_delivery_day_contiguous_and_without_overlap() -> None:
    assert (DIAGNOSTIC.first, DIAGNOSTIC.last) == (date(2020, 1, 1), date(2024, 11, 30))
    assert (VALIDATION.first, VALIDATION.last) == (date(2024, 12, 1), date(2025, 11, 30))
    assert (TEST.first, TEST.last) == (date(2025, 12, 1), date(2026, 11, 30))
    assert [len(p.days()) for p in (DIAGNOSTIC, VALIDATION, TEST)] == [1796, 365, 365]
    assert DIAGNOSTIC.last + timedelta(days=1) == VALIDATION.first
    assert VALIDATION.last + timedelta(days=1) == TEST.first
    assert TEST.last + timedelta(days=1) == LIVE_FROM
    assert list(PERIODS) == ["diagnostic", "validation", "test"]
    assert "never to choose" in DIAGNOSTIC.use
    # Validation mixes 304 hourly days and 61 quarter-hour days (D-038).
    assert sum(d >= date(2025, 10, 1) for d in VALIDATION.days()) == 61
    # Delivery day X is decided on X - 1: the first validation day is decided on 30 Nov 2024.
    data = synthetic(date(2024, 11, 28), date(2024, 12, 1))
    rows = data.features.filter(pl.col("delivery_day") == VALIDATION.first)
    assert set(rows.get_column("decision_day")) == {date(2024, 11, 30)}


# ---------------------------------------------------------------- T-91 the lock


# T-91
@pytest.mark.parametrize(
    ("first", "last"),
    [
        (TEST.first, TEST.last),
        (date(2025, 11, 30), date(2025, 12, 1)),  # one test day at the end of a range
        (date(2026, 11, 30), date(2026, 12, 3)),  # one test day at the start
    ],
)
def test_t91_any_range_touching_the_test_is_refused_before_fitting_or_writing(
    tmp_path: Path, first: date, last: date
) -> None:
    spy = Spy()
    data = synthetic(first - timedelta(days=3), last)
    with pytest.raises(LockedPeriodError, match="D-039"):
        run(spy, data, "official", first, last, tmp_path / "runs", commit="abc")
    assert spy.trains == []
    assert not (tmp_path / "runs").exists()


# T-91
def test_t91_validation_and_live_days_are_not_locked() -> None:
    check_lock(VALIDATION.first, VALIDATION.last, final=False)
    check_lock(DIAGNOSTIC.first, DIAGNOSTIC.last, final=False)
    check_lock(LIVE_FROM, LIVE_FROM + timedelta(days=30), final=False)


# T-91
def test_t91_a_final_run_logs_exactly_one_line_and_needs_committed_code(tmp_path: Path) -> None:
    log = tmp_path / "test_runs.md"
    log.write_text("# Test-period runs\n\n" + HEADER)
    first, last = date(2025, 11, 30), date(2025, 12, 2)
    data = synthetic(first - timedelta(days=3), last)
    for commit in ("unknown", "abc123-dirty"):
        with pytest.raises(BacktestError, match="committed code"):
            run(Constant(), data, "official", first, last, tmp_path / "r", final=True,
                commit=commit, test_log=log)  # fmt: skip
    assert log.read_text().count("\n| ") == 1  # only the header's separator line
    result = run(Constant(), data, "official", first, last, tmp_path / "r", final=True,
                 commit="abc123", test_log=log)  # fmt: skip
    lines = [x for x in log.read_text().splitlines() if x.startswith("| 20")]
    assert len(lines) == 1
    for field in ("constant", "official", "abc123", data.version, result.run_id):
        assert f"| {field} |" in lines[0]


# ---------------------------------------------------------------- T-92 leak audit

FIRST, LAST = date(2024, 12, 1), date(2024, 12, 20)


def _honest_lag(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
    return rows.get_column("price_lag1")


def _peek(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
    """Reads the actual price if the rows carry it: the cheat of the playbook."""
    if TARGET in rows.columns:
        return rows.get_column(TARGET)
    return rows.get_column("price_lag1")


def _copy_latest_day(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
    """Forecasts the prices of the latest delivery day it trained with."""
    latest = train.filter(pl.col("delivery_day") == pl.col("delivery_day").max())
    by_hour = dict(zip(latest.get_column("hour"), latest.get_column(TARGET), strict=True))
    return pl.Series([by_hour.get(h) for h in rows.get_column("hour")], dtype=pl.Float64)


def _seeded_linear(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
    import numpy as np

    rng = np.random.default_rng(7)
    x = train.select("price_lag1", "x").to_numpy()
    y = train.get_column(TARGET).to_numpy()
    jitter = rng.normal(0, 1e-9, size=x.shape)
    coef, *_ = np.linalg.lstsq(np.c_[x + jitter, np.ones(len(x))], y, rcond=None)
    new = rows.select("price_lag1", "x").to_numpy()
    return pl.Series(np.c_[new, np.ones(len(new))] @ coef)


def _unseeded(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
    import random

    return rows.get_column("price_lag1") + random.random()  # noqa: S311 (the point of the test)


# T-92
@pytest.mark.parametrize(
    "recipe",
    [
        NaiveDaily(),
        Constant(),
        FromFunction(_honest_lag),
        FromFunction(_seeded_linear),
        FromFunction(_peek),
        FromFunction(_copy_latest_day),
    ],
)
def test_t92_honest_recipes_pass_the_audit_and_cheats_find_nothing_to_read(
    recipe: object, tmp_path: Path
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    result = run(recipe, data, "official", FIRST, LAST, tmp_path, commit="abc")  # type: ignore[arg-type]
    assert result.summary["leak_audit"]["result"] == "passed"
    assert len(result.summary["leak_audit"]["days"]) == 5
    assert json.loads((result.folder / "audit.json").read_text())["result"] == "passed"


# T-92
def test_t92_a_cheat_that_reads_the_actual_price_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    honest_rows = engine.prediction_rows

    def leaky_rows(data: BacktestData, decision_day: date, plan: str) -> pl.DataFrame:
        rows = honest_rows(data, decision_day, plan)
        return rows.join(data.final_labels(), on="delivery_start", how="left")

    monkeypatch.setattr(engine, "prediction_rows", leaky_rows)
    with pytest.raises(LeakError, match="uses the future"):
        run(FromFunction(_peek), data, "official", FIRST, LAST, tmp_path / "r", commit="abc")
    assert not (tmp_path / "r").exists()  # nothing stored as a result


# T-92
def test_t92_an_engine_that_trains_with_one_day_too_many_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    honest_training = engine.training_rows

    def one_day_more(
        data: BacktestData, recipe: Recipe, decision_day: date, plan: str
    ) -> pl.DataFrame:
        tomorrow = decision_day + timedelta(days=1)
        rows = honest_training(data, recipe, decision_day, plan)
        extra = data.features.filter(
            (pl.col("plan") == plan) & (pl.col("delivery_day") == tomorrow)
        ).join(data.final_labels(), on="delivery_start")
        return pl.concat([rows, extra.select(rows.columns)])

    monkeypatch.setattr(engine, "training_rows", one_day_more)
    with pytest.raises(LeakError):
        run(FromFunction(_copy_latest_day), data, "official", FIRST, LAST, tmp_path, commit="a")


# T-92
def test_t92_a_recipe_with_unseeded_randomness_is_not_reproducible_not_a_leak(
    tmp_path: Path,
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    with pytest.raises(NotReproducibleError, match="random seeds"):
        run(FromFunction(_unseeded), data, "official", FIRST, LAST, tmp_path, commit="abc")


# T-92
def test_t92_the_audit_poisons_only_the_future() -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    decision_day = date(2024, 12, 10)
    poisoned = engine.poison_future(data, decision_day, seed=1)
    # The past and the rows being forecast are untouched...
    keep = pl.col("decision_day") <= decision_day
    assert poisoned.features.filter(keep).equals(data.features.filter(keep))
    past = pl.col("delivery_day") <= decision_day
    assert poisoned.history.filter(past).equals(data.history.filter(past))
    # ...and every later target and feature row is changed.
    later = data.history.filter(~past).get_column("value")
    assert (poisoned.history.filter(~past).get_column("value") != later).all()
    rows = poisoned.features.filter(~keep).get_column("price_lag1")
    assert (rows != data.features.filter(~keep).get_column("price_lag1")).all()


# ---------------------------------------------------------------- T-93 what a recipe sees


# T-93
@pytest.mark.parametrize("plan", ["fallback", "official"])
@pytest.mark.parametrize(
    "window", [Expanding(date(2024, 11, 10)), Rolling(7)], ids=["expanding", "rolling"]
)
def test_t93_training_is_the_plan_the_window_and_only_prices_known_at_the_plan_hour(
    tmp_path: Path, plan: str, window: Expanding | Rolling
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    spy = Spy(window=window)
    run(spy, data, plan, FIRST, LAST, tmp_path, commit="abc", audit_days=0)
    assert len(spy.trains) == len(days_between(FIRST, LAST))
    for train, day in zip(spy.trains, days_between(FIRST, LAST), strict=True):
        decision_day = day - timedelta(days=1)
        assert set(train.get_column("plan")) == {plan}
        assert train.get_column("delivery_day").max() == decision_day
        expected_first = (
            window.start if isinstance(window, Expanding) else decision_day - timedelta(days=6)
        )
        assert train.get_column("delivery_day").min() == expected_first
        # Independent check with the publication calendar of D-032.
        at = decision_time(decision_day, plan)
        assert all(OMIE_ES.known_at(d) <= at for d in train.get_column("delivery_day"))
    for rows, day in zip(spy.predicted, days_between(FIRST, LAST), strict=True):
        expected = data.features.filter(
            (pl.col("decision_day") == day - timedelta(days=1)) & (pl.col("plan") == plan)
        ).sort("delivery_start")
        assert TARGET not in rows.columns
        assert rows.equals(expected)


# T-93
def test_t93_a_revised_price_is_trained_in_its_old_version_and_scored_in_its_final_one(
    tmp_path: Path,
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    revised_day = date(2024, 12, 5)
    old = data.history.filter(pl.col("delivery_day") == revised_day)
    new = old.with_columns(
        pl.col("value") + 7.0,
        pl.col("revision") + 1,
        known_at=pl.lit(decision_time(date(2024, 12, 8), "official")) + pl.duration(minutes=30),
    )
    revised = dataclasses.replace(data, history=pl.concat([data.history, new]))
    before = training_rows(revised, Spy(), date(2024, 12, 8), "official")
    after = training_rows(revised, Spy(), date(2024, 12, 9), "official")
    pick = pl.col("delivery_day") == revised_day
    assert before.filter(pick).get_column(TARGET).equals(old.get_column("value"))
    assert after.filter(pick).get_column(TARGET).equals(new.get_column("value"))
    result = run(Constant(), revised, "official", revised_day, revised_day, tmp_path,
                 commit="abc", audit_days=0)  # fmt: skip
    assert result.predictions.get_column(TARGET).equals(new.get_column("value"))


# T-93
def test_t93_a_day_without_training_data_is_not_scored_and_is_reported(tmp_path: Path) -> None:
    data = synthetic(date(2024, 12, 1), date(2024, 12, 5))
    spy = Spy(window=Expanding(date(2024, 12, 3)))  # nothing to train with before 3 Dec
    result = run(spy, data, "official", date(2024, 12, 2), date(2024, 12, 5), tmp_path,
                 commit="abc", audit_days=0)  # fmt: skip
    assert result.summary["days_without_training"] == 2  # delivery days 2 and 3 Dec
    unscored = result.predictions.filter(pl.col("note") == "no training data")
    assert unscored.get_column("prediction").null_count() == unscored.height == 48
    assert result.summary["overall"]["coverage"] == pytest.approx(0.5)


# ---------------------------------------------------------------- T-94 the hand-made MAE


def _hand_target(day: date, start: object) -> float:
    """2025-09-30 (hourly): 60 everywhere. 2025-10-01 (quarters): 40 and 70 alternating.
    2025-10-26 (100 quarters, autumn clock change): 46. Other days: 50."""
    from electricity_battery.ingest.timeutil import MADRID

    local = start.astimezone(MADRID)  # type: ignore[attr-defined]
    if day == date(2025, 9, 30):
        return 60.0
    if day == date(2025, 10, 1):
        return 40.0 if (local.minute // 15) % 2 == 0 else 70.0
    if day == date(2025, 10, 26):
        return 46.0
    return 50.0


# T-94
def test_t94_a_constant_model_gives_the_mae_computed_by_hand(tmp_path: Path) -> None:
    data = synthetic(date(2025, 9, 25), date(2025, 10, 26), target=_hand_target)
    two = run(Constant(50.0), data, "official", date(2025, 9, 30), date(2025, 10, 1),
              tmp_path, commit="abc", audit_days=0)  # fmt: skip
    # Hourly day: 24 hours of error 10. Quarter-hour day: 48 quarters of 10, 48 of 20.
    # Weighted by minutes: (1440 * 10 + 720 * 10 + 720 * 20) / 2880 = 12.5. Counting rows
    # would give (24 * 10 + 48 * 10 + 48 * 20) / 120 = 14.0: an hour must weigh the same.
    overall = two.summary["overall"]
    assert overall["mae"] == pytest.approx(12.5, abs=1e-9)
    assert overall["rmse"] == pytest.approx(math.sqrt(175.0), abs=1e-9)
    # Bias (forecast minus actual): (1440 * -10 + 720 * 10 + 720 * -20) / 2880 = -7.5.
    assert overall["bias"] == pytest.approx(-7.5, abs=1e-9)
    assert overall["minutes"] == 2880
    per_day = daily(two.predictions)
    assert per_day.get_column("mae").to_list() == pytest.approx([10.0, 15.0], abs=1e-9)
    clock = run(Constant(50.0), data, "official", date(2025, 10, 26), date(2025, 10, 26),
                tmp_path, commit="abc", audit_days=0)  # fmt: skip
    assert clock.predictions.height == 100
    assert clock.summary["overall"]["mae"] == pytest.approx(4.0, abs=1e-9)
    assert clock.summary["overall"]["minutes"] == 1500


# T-94
def test_t94_the_bias_is_forecast_minus_actual() -> None:
    frame = pl.DataFrame(
        {
            "delivery_day": [date(2025, 1, 1)] * 2,
            "resolution_min": [60, 60],
            "prediction": [10.0, 20.0],
            TARGET: [12.0, 14.0],
            "quarter_hour_market": [False, False],
            "iberian_exception": [False, False],
        }
    ).with_columns(error=pl.col("prediction") - pl.col(TARGET))
    assert summary(frame)["overall"]["bias"] == pytest.approx(2.0)  # type: ignore[index]


# ---------------------------------------------------------------- T-95 retraining calendar


# T-95
def test_t95_fits_follow_the_calendar_and_reuse_the_last_tuning(tmp_path: Path) -> None:
    data = synthetic(date(2024, 11, 1), date(2024, 12, 10))
    spy = Spy(refit_every=3, retune_every=6)
    days = days_between(FIRST, date(2024, 12, 10))
    result = run(spy, data, "official", FIRST, days[-1], tmp_path, commit="abc", audit_days=0)
    fitted = [i for i in range(len(days)) if i % 3 == 0]  # 0, 3, 6, 9
    assert result.fits == len(spy.trains) == len(fitted)
    for train, i in zip(spy.trains, fitted, strict=True):
        assert train.get_column("delivery_day").max() == days[i] - timedelta(days=1)
    # Re-tuning on days 0 and 6; days 3 and 9 reuse the tuning of 0 and 6.
    assert spy.tunings == [None, {"tuned_by_fit": 0}, None, {"tuned_by_fit": 2}]
    # Between fits, the same model forecasts with each day's fresh features.
    predictions = result.predictions.sort("delivery_start")
    for i, day in enumerate(days):
        rows = predictions.filter(pl.col("delivery_day") == day)
        trained_to = days[i - i % 3] - timedelta(days=1)
        offset = 1000.0 * (trained_to - date(2000, 1, 1)).days
        expected = rows.get_column("prediction") - offset
        assert expected.to_list() == pytest.approx(
            data.features.filter((pl.col("plan") == "official") & (pl.col("delivery_day") == day))
            .sort("delivery_start")
            .get_column("price_lag1")
            .to_list()
        )


# T-95
def test_t95_a_recipe_must_retune_on_a_multiple_of_its_refit(tmp_path: Path) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    with pytest.raises(BacktestError, match="multiple"):
        run(Spy(refit_every=3, retune_every=4), data, "official", FIRST, LAST, tmp_path,
            commit="abc")  # fmt: skip
    with pytest.raises(BacktestError, match="at least 1"):
        run(Spy(refit_every=0), data, "official", FIRST, LAST, tmp_path, commit="abc")


# T-95
def test_t95_a_validation_run_over_the_budget_warns_without_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = synthetic(date(2024, 11, 25), VALIDATION.last, plans=("official",))
    ticks = iter([0.0, 3 * 3600.0])
    monkeypatch.setattr(
        "electricity_battery.backtest.engine.time.perf_counter", lambda: next(ticks)
    )
    result = run(Constant(), data, "official", VALIDATION.first, VALIDATION.last, tmp_path,
                 commit="abc", audit_days=0)  # fmt: skip
    assert result.summary["seconds"] == 3 * 3600.0
    assert "over the 2 h budget of D-041" in result.summary["warning"]


# ---------------------------------------------------------------- T-96 resume and repeat


def _spy_run(
    root: Path, data: BacktestData, spy: Spy, last: date = date(2024, 12, 10)
) -> RunResult:
    return run(spy, data, "official", FIRST, last, root, commit="abc", audit_days=0)


# T-96
def test_t96_two_new_runs_give_identical_forecasts(tmp_path: Path) -> None:
    data = synthetic(date(2024, 11, 1), date(2024, 12, 10))
    a = _spy_run(tmp_path / "a", data, Spy(refit_every=3, retune_every=6))
    b = _spy_run(tmp_path / "b", data, Spy(refit_every=3, retune_every=6))
    assert a.run_id == b.run_id
    assert a.predictions.equals(b.predictions)


# T-96
@pytest.mark.parametrize(("stop", "fits"), [(7, 2), (4, 3)])
def test_t96_a_stopped_run_goes_on_and_gives_the_same_result(
    tmp_path: Path, stop: int, fits: int
) -> None:
    data = synthetic(date(2024, 11, 1), date(2024, 12, 10))
    whole = _spy_run(tmp_path / "whole", data, Spy(refit_every=3, retune_every=6))
    days = days_between(FIRST, date(2024, 12, 10))
    with pytest.raises(RuntimeError, match="stopped"):
        _spy_run(tmp_path / "cut", data, Spy(refit_every=3, retune_every=6, fail_on=days[stop]))
    again = Spy(refit_every=3, retune_every=6)
    resumed = _spy_run(tmp_path / "cut", data, again)
    assert resumed.predictions.equals(whole.predictions)
    # Stopped on day 7: one fit rebuilds the model of day 6 (its tuning was stored), one
    # fits day 9. Stopped on day 4: days 3, 6 and 9, with the stored tuning of day 0.
    assert resumed.fits == fits
    expected = {
        7: [{"tuned_by_fit": 2}, {"tuned_by_fit": 2}],
        4: [{"tuned_by_fit": 0}, None, {"tuned_by_fit": 1}],
    }
    assert again.tunings == expected[stop]
    # A finished run, launched again, fits nothing.
    assert _spy_run(tmp_path / "cut", data, Spy(refit_every=3, retune_every=6)).fits == 0


# T-96
def test_t96_a_resumed_run_reports_the_time_and_fits_of_every_part(tmp_path: Path) -> None:
    """E-033: the summary of a run stopped and resumed counts both parts."""
    data = synthetic(date(2024, 11, 1), date(2024, 12, 10))
    days = days_between(FIRST, date(2024, 12, 10))
    with pytest.raises(RuntimeError, match="stopped"):
        _spy_run(tmp_path, data, Spy(refit_every=3, retune_every=6, fail_on=days[7]))
    (folder,) = tmp_path.iterdir()
    first_part = json.loads((folder / "progress.json").read_text())
    assert first_part["fits"] == 3  # days 0, 3 and 6
    assert first_part["seconds"] > 0
    resumed = _spy_run(tmp_path, data, Spy(refit_every=3, retune_every=6))
    assert resumed.fits == 2  # day 6 again, and day 9
    assert resumed.summary["fits"] == 3 + 2
    assert resumed.summary["seconds"] >= round(first_part["seconds"], 1)
    # A finished run launched again keeps the totals.
    again = _spy_run(tmp_path, data, Spy(refit_every=3, retune_every=6))
    assert again.fits == 0
    assert again.summary["fits"] == 5


# ---------------------------------------------------------------- T-97 the run record


# T-97
def test_t97_a_run_stores_its_forecasts_and_a_record_of_what_made_them(tmp_path: Path) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    result = run(NaiveDaily(), data, "official", FIRST, LAST, tmp_path, commit="abc")
    names = {p.name for p in result.folder.iterdir()}
    assert {"spec.json", "audit.json", "days", "predictions.parquet", "summary.json"} <= names
    assert len(list((result.folder / "days").glob("*.parquet"))) == 20
    stored = pl.read_parquet(result.folder / "predictions.parquet")
    assert {"delivery_day", "delivery_start", "plan", "prediction", TARGET, "error"} <= set(
        stored.columns
    )
    record = json.loads((result.folder / "summary.json").read_text())
    spec = record["spec"]
    assert spec == {
        "recipe": "naive_daily",
        "params": {"column": "price_lag1"},
        "window": "expanding from 2019-01-02",
        "refit_every": 1,
        "retune_every": 1,
        "plan": "official",
        "period": "custom",
        "first": "2024-12-01",
        "last": "2024-12-20",
        "data_version": data.version,
        "commit": "abc",
    }
    for key in ("run_id", "fits", "seconds", "leak_audit", "overall", "use"):
        assert key in record


# T-97
def test_t97_the_run_id_changes_with_everything_that_defines_the_run() -> None:
    base = RunSpec("r", {"a": 1}, "expanding from 2019-01-02", 1, 1, "official", "validation",
                   VALIDATION.first, VALIDATION.last, "data-x", "abc")  # fmt: skip
    changes: dict[str, Any] = {
        "params": {"a": 2},
        "window": "rolling, last 730 days",
        "refit_every": 7,
        "retune_every": 7,
        "plan": "fallback",
        "period": "diagnostic",
        "first": DIAGNOSTIC.first,
        "data_version": "data-y",
        "commit": "def",
    }
    from dataclasses import replace

    ids = {base.run_id()} | {replace(base, **{k: v}).run_id() for k, v in changes.items()}
    assert len(ids) == len(changes) + 1
    assert replace(base).run_id() == base.run_id()


# T-97
def test_t97_new_data_never_mixes_with_old_results_and_periods_are_named(tmp_path: Path) -> None:
    old = synthetic(date(2024, 11, 1), LAST, version="data-2024-12-20-aaaaaaaa")
    new = synthetic(date(2024, 11, 1), LAST, version="data-2024-12-20-bbbbbbbb")
    a = run(Constant(), old, "official", FIRST, LAST, tmp_path, commit="abc", audit_days=0)
    b = run(Constant(), new, "official", FIRST, LAST, tmp_path, commit="abc", audit_days=0)
    assert a.folder != b.folder
    assert b.fits == 20
    assert period_of(DIAGNOSTIC.first, DIAGNOSTIC.last) == "diagnostic"
    assert period_of(VALIDATION.first, VALIDATION.last) == "validation"
    assert period_of(FIRST, LAST) == "custom"


# ---------------------------------------------------------------- T-98 missing values


def _some_nulls(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Expr:
    return pl.when(pl.col("hour") == 3).then(None).otherwise(pl.col("price_lag1"))


# T-98
def test_t98_missing_forecasts_and_prices_are_counted_not_scored(tmp_path: Path) -> None:
    from electricity_battery.ingest.timeutil import day_start_utc

    gone = (day_start_utc(date(2024, 12, 2)) + timedelta(hours=5),)
    data = synthetic(date(2024, 11, 1), LAST, missing_target=gone)

    def nulls_at_three(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
        return rows.select(_some_nulls(train, rows)).to_series()

    result = run(FromFunction(nulls_at_three), data, "official", FIRST, LAST, tmp_path,
                 commit="abc", audit_days=0)  # fmt: skip
    overall = result.summary["overall"]
    assert overall["missing_prediction"] == 20  # one hour a day
    assert overall["missing_target"] == 1
    assert overall["coverage"] == pytest.approx(1 - 21 / 480)
    assert "coverage_warning" in result.summary  # below 99 %
    scored = result.predictions.filter(pl.col("error").is_not_null())
    expected = (scored.get_column("error").abs()).mean()
    assert overall["mae"] == pytest.approx(expected)


# T-98
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_t98_a_nan_or_infinite_forecast_stops_the_run(tmp_path: Path, bad: float) -> None:
    data = synthetic(date(2024, 11, 1), LAST)

    def broken(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
        return rows.get_column("price_lag1").set(
            pl.Series([True] + [False] * (rows.height - 1)), bad
        )

    with pytest.raises(BacktestError, match="NaN or infinite"):
        run(FromFunction(broken), data, "official", FIRST, LAST, tmp_path, commit="a",
            audit_days=0)  # fmt: skip


# T-98
def test_t98_a_forecast_of_the_wrong_length_stops_the_run(tmp_path: Path) -> None:
    data = synthetic(date(2024, 11, 1), LAST)

    def short(train: pl.DataFrame, rows: pl.DataFrame) -> pl.Series:
        return rows.get_column("price_lag1").head(3)

    with pytest.raises(BacktestError, match="3 forecasts for 24 rows"):
        run(FromFunction(short), data, "official", FIRST, LAST, tmp_path, commit="a",
            audit_days=0)  # fmt: skip


# ---------------------------------------------------------------- T-99 segments


# T-99
def test_t99_the_segments_of_d038_add_up_to_the_whole(tmp_path: Path) -> None:
    data = synthetic(date(2023, 12, 20), date(2024, 1, 10))
    hourly = run(NaiveDaily(), data, "official", date(2023, 12, 25), date(2024, 1, 10),
                 tmp_path, commit="abc", audit_days=0)  # fmt: skip
    data = synthetic(date(2025, 9, 20), date(2025, 10, 10))
    mixed = run(NaiveDaily(), data, "official", date(2025, 9, 25), date(2025, 10, 10),
                tmp_path, commit="abc", audit_days=0)  # fmt: skip
    assert set(hourly.summary["by_half"]) == {"2023-H2", "2024-H1"}
    assert set(hourly.summary["by_regime"]) == {"iberian exception", "other"}
    assert set(mixed.summary["by_resolution"]) == {"hourly", "quarter-hour"}
    assert mixed.summary["by_resolution"]["quarter-hour"]["days"] == 10
    for result in (hourly, mixed):
        overall = result.summary["overall"]
        for key in ("by_half", "by_resolution", "by_regime"):
            parts = result.summary[key].values()
            minutes = sum(p["minutes"] for p in parts)
            assert minutes == overall["minutes"]
            weighted = sum(p["mae"] * p["minutes"] for p in parts) / minutes
            assert weighted == pytest.approx(overall["mae"], abs=1e-9)


# ---------------------------------------------------------------- T-100 naive (synthetic)


# T-100
def test_t100_the_naive_forecast_is_todays_price_of_the_same_period(tmp_path: Path) -> None:
    data = synthetic(date(2025, 9, 20), date(2025, 10, 10))
    result = run(NaiveDaily(), data, "fallback", date(2025, 9, 25), date(2025, 10, 10),
                 tmp_path, commit="abc")  # fmt: skip
    joined = result.predictions.join(
        data.features.filter(pl.col("plan") == "fallback").select("delivery_start", "price_lag1"),
        on="delivery_start",
    )
    assert joined.get_column("prediction").equals(
        joined.get_column("price_lag1"), check_names=False
    )
    # The coded prices make the error exactly one day of 100 (same hour, one day earlier),
    # except on 1 October, when the hourly price stands for its four quarters.
    errors = result.predictions.filter(pl.col("delivery_day") != date(2025, 10, 1))
    assert (errors.get_column("error") == -100.0).all()


# ---------------------------------------------------------------- T-102 command line


# T-102
def test_t102_the_command_runs_a_period_and_refuses_the_test_without_final(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = synthetic(date(2024, 11, 25), VALIDATION.last, plans=("official",))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("electricity_battery.backtest.engine.load_data", lambda store: data)
    code = cli.main(["backtest", "--recipe", "naive_daily", "--period", "validation",
                     "--plan", "official"])  # fmt: skip
    out = capsys.readouterr().out
    assert code == 0
    for text in ("naive_daily-official-validation-", "MAE", "coverage"):
        assert text in out
    assert len(list((tmp_path / "backtests").iterdir())) == 1
    code = cli.main(["backtest", "--recipe", "naive_daily", "--period", "test"])
    assert code == 1
    assert "--final" in capsys.readouterr().err
    assert len(list((tmp_path / "backtests").iterdir())) == 1


# ---------------------------------------------------------------- T-322 years missing


# T-322
def test_t322_a_table_that_starts_too_late_is_refused_and_a_whole_one_is_not(
    tmp_path: Path,
) -> None:
    first, day = date(2024, 1, 1), date(2024, 12, 9)
    whole = synthetic(first, date(2024, 12, 12), plans=("official",))
    asks: dict[str, Expanding | Rolling] = {
        "expanding": Expanding(date(2024, 3, 1)),
        "rolling": Rolling(200),
    }
    for name, window in asks.items():
        spy = Spy(window=window)
        wanted = window.first_day(day)
        rows = training_rows(whole, spy, day, "official")
        assert rows["delivery_day"].min() == wanted, name
        late = wanted + timedelta(days=1)
        short = dataclasses.replace(
            whole, features=whole.features.filter(pl.col("delivery_day") >= late)
        )
        with pytest.raises(BacktestError) as refused:
            training_rows(short, spy, day, "official")
        for text in (spy.name, "official", str(wanted), str(late), "features --from"):
            assert text in str(refused.value), name
        with pytest.raises(BacktestError, match="feature table starts"):
            run(spy, short, "official", day, day, tmp_path / name, commit="abc", audit_days=0)
        # Starting exactly on the day asked is enough, and gives the same rows.
        just = dataclasses.replace(
            whole, features=whole.features.filter(pl.col("delivery_day") >= wanted)
        )
        assert training_rows(just, spy, day, "official").equals(rows)


# T-322
def test_t322_a_window_longer_than_the_history_asks_for_all_of_it() -> None:
    """A recipe may ask for years before the first day a table can hold: that is not a
    missing year. Real tables hold from 2 January 2019 (the default)."""
    data = synthetic(date(2024, 11, 1), date(2024, 12, 12), plans=("official",))
    spy = Spy(window=Rolling(5000))
    rows = training_rows(data, spy, date(2024, 12, 9), "official")
    assert rows["delivery_day"].min() == date(2024, 11, 1)
    real = BacktestData(data.features, data.history, data.version)
    with pytest.raises(BacktestError, match="from 2019-01-02"):
        training_rows(real, spy, date(2024, 12, 9), "official")
    nothing = dataclasses.replace(data, features=data.features.clear())
    with pytest.raises(BacktestError, match="starts on None"):
        training_rows(nothing, spy, date(2024, 12, 9), "official")
