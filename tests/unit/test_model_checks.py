"""Tests of step 3.6: model tests by segment (T-156, T-157, D-056), behaviour tests (T-159,
T-160, D-057) and explanations (T-162 to T-166, D-058). Made-up data only (T-14)."""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
import torch

from electricity_battery.backtest import behaviour, engine, explain, gbm, lear, mlp, model_tests
from electricity_battery.backtest.engine import (
    FittedMember,
    poison_future,
    prediction_rows,
    training_rows,
)
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES
from electricity_battery.backtest.quarters import QuarterProfile
from electricity_battery.backtest.recipes import Expanding, Recipe
from electricity_battery.features.catalogue import columns as feature_columns
from electricity_battery.ingest.timeutil import MADRID, days
from tests.unit.backtest_samples import periods
from tests.unit.model_samples import model_data

Z = {0.05: -1.645, 0.10: -1.2816, 0.25: -0.6745, 0.50: 0.0, 0.75: 0.6745, 0.90: 1.2816,
     0.95: 1.645}  # fmt: skip


def run_frame(
    day_list: list[date],
    *,
    price: Callable[[date, datetime], float] | None = None,
    noise: float = 1.0,
    spread: float = 1.0,
    seed: int = 0,
    quantiles: bool = True,
) -> pl.DataFrame:
    """Scored predictions of a made-up run: the actual price, a forecast off by normal noise
    of `noise` and quantiles of a normal of `spread` around it."""
    rng = np.random.default_rng(seed)
    out = []
    for day in day_list:
        starts = periods(day)
        minutes = 60 if len(starts) <= 25 else 15
        for start in starts:
            local = start.astimezone(MADRID)
            actual = price(day, start) if price else 50.0 + 10 * math.sin(local.hour / 4)
            forecast = actual + noise * float(rng.normal())
            row: dict[str, Any] = {
                "delivery_day": day,
                "delivery_start": start,
                "resolution_min": minutes,
                "quarter_hour_market": minutes == 15,
                "iberian_exception": False,
                "prediction": forecast,
                "target_price": actual,
                "error": forecast - actual,
            }
            if quantiles:
                row |= {
                    c: forecast + spread * Z[q] for c, q in zip(COLUMNS, QUANTILES, strict=True)
                }
            out.append(row)
    return pl.DataFrame(out).with_columns(
        pl.col("delivery_start").cast(pl.Datetime("us", "UTC")),
        pl.col("resolution_min").cast(pl.Int16),
    )


def calendar_of(frame: pl.DataFrame, holidays: tuple[date, ...] = ()) -> pl.DataFrame:
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.date()
    return frame.select("delivery_start").with_columns(
        weekend=local.dt.weekday() >= 6, holiday_national=local.is_in(list(holidays))
    )


# ---------------------------------------------------------------- T-156 segments


SEASON_DAYS = {
    date(2024, 2, 28): "winter 2023-24",
    date(2024, 12, 31): "winter 2024-25",
    date(2025, 1, 1): "winter 2024-25",
    date(2025, 3, 1): "spring 2025",
    date(2025, 6, 21): "summer 2025",
    date(2025, 10, 1): "autumn 2025",
}


# T-156
def test_t156_seasons_count_december_in_the_winter_that_follows() -> None:
    frame = pl.DataFrame({"delivery_day": list(SEASON_DAYS)})
    labels = frame.select(model_tests.season()).to_series().to_list()
    assert labels == list(SEASON_DAYS.values())


# T-156
def test_t156_day_types_hours_and_resolution_by_hand() -> None:
    picked = [date(2025, 1, 1), date(2025, 1, 2), date(2025, 3, 1), date(2025, 10, 1)]
    frame = run_frame(picked)
    tagged = model_tests.tag(frame, calendar_of(frame, holidays=(date(2025, 1, 1),)))
    by_day = tagged.group_by("delivery_day").agg(pl.col("working").first()).sort("delivery_day")
    # 1 Jan is a Wednesday holiday, 2 Jan a Thursday, 1 Mar a Saturday, 1 Oct a Wednesday.
    assert by_day.get_column("working").to_list() == [False, True, False, True]
    masks = model_tests.segments(tagged)

    def local_times(name: str, day: date) -> set[str]:
        part = tagged.filter(masks[name] & (pl.col("delivery_day") == day))
        local = part.get_column("delivery_start").dt.convert_time_zone("Europe/Madrid")
        return set(local.dt.strftime("%H:%M").to_list())

    quarter_day = date(2025, 10, 1)
    night, solar, evening = "night (00-06 h)", "solar hours (10-17 h)", "evening (18-22 h)"
    assert {"00:00", "06:45"} <= local_times(night, quarter_day)
    assert "07:00" not in local_times(night, quarter_day)
    assert {"10:00", "17:45"} <= local_times(solar, quarter_day)
    assert not {"09:45", "18:00"} & local_times(solar, quarter_day)
    assert {"18:00", "22:45"} <= local_times(evening, quarter_day)
    assert "23:00" not in local_times(evening, quarter_day)
    assert len(local_times(solar, date(2025, 1, 2))) == 8  # eight hours on an hourly day
    hourly = tagged.filter(masks["hourly days"]).get_column("delivery_day").unique().to_list()
    quarter = tagged.filter(masks["quarter-hour days"]).get_column("delivery_day").unique()
    assert sorted(hourly) == picked[:3]
    assert quarter.to_list() == [quarter_day]


# T-156
def test_t156_prices_at_or_below_zero_and_spikes_relative_to_the_period() -> None:
    picked = list(days(date(2025, 4, 1), date(2025, 4, 20)))
    lowest = {picked[0]: -1.0, picked[1]: 0.0, picked[2]: 0.01}
    peak = {d: 100.0 + i for i, d in enumerate(picked)}  # the last two days peak highest

    def price(day: date, start: datetime) -> float:
        hour = start.astimezone(MADRID).hour
        return lowest.get(day, 5.0) if hour == 3 else (peak[day] if hour == 20 else 40.0)

    frame = run_frame(picked, price=price)
    tagged = model_tests.tag(frame, calendar_of(frame))
    flags = tagged.group_by("delivery_day").agg(
        pl.col("price_at_or_below_0").first(), pl.col("spike").first()
    )
    at_or_below = flags.filter("price_at_or_below_0").get_column("delivery_day").to_list()
    assert sorted(at_or_below) == picked[:2]
    # 10 % of 20 days: the two highest daily maxima.
    assert sorted(flags.filter("spike").get_column("delivery_day").to_list()) == picked[-2:]
    shifted = frame.with_columns(pl.col("target_price") + 1000)
    again = model_tests.tag(shifted, calendar_of(frame)).filter("spike")
    assert sorted(again.get_column("delivery_day").unique().to_list()) == picked[-2:]


# T-156
def test_t156_a_year_gives_the_fourteen_segments() -> None:
    year = list(days(date(2024, 12, 1), date(2025, 11, 30)))[::5]
    frame = run_frame(year)
    names = list(model_tests.segments(model_tests.tag(frame, calendar_of(frame))))
    assert len(names) == 14
    assert names[:5] == ["all days", "winter 2024-25", "spring 2025", "summer 2025", "autumn 2025"]
    with pytest.raises(model_tests.ModelTestError, match="calendar misses"):
        model_tests.tag(frame, calendar_of(frame).head(10))


# ---------------------------------------------------------------- T-157 the rule


GOOD = {"mae": 10.0, "pinball": 3.0, "interval_80": 0.8}
REFS = {"lear": {"mae": 12.0, "pinball": 3.5}, "lightgbm": {"mae": 10.0, "pinball": 3.0}}


# T-157
@pytest.mark.parametrize(
    ("change", "p_mae", "p_pinball", "verdict"),
    [
        ({}, 0.01, 0.01, "pass"),
        ({}, 0.06, 0.01, "fail"),  # does not beat the naive on the MAE
        ({}, 0.01, None, "fail"),  # no quantiles to beat the naive quantiles with
        ({"mae": 10.4}, 0.01, 0.01, "pass"),  # 4 % worse than the best single model
        ({"mae": 10.7}, 0.01, 0.01, "warn"),  # 7 %
        ({"mae": 11.05}, 0.01, 0.01, "fail"),  # 10.5 %
        ({"pinball": 3.31}, 0.01, 0.01, "fail"),  # 10.3 % on the pinball loss
        ({"interval_80": 0.70}, 0.01, 0.01, "pass"),
        ({"interval_80": 0.90}, 0.01, 0.01, "pass"),
        ({"interval_80": 0.69}, 0.01, 0.01, "fail"),
        ({"interval_80": 0.91}, 0.01, 0.01, "fail"),
        ({"interval_80": None}, 0.01, 0.01, "fail"),
        ({"mae": None}, 0.01, 0.01, "fail"),
    ],
)
def test_t157_the_rule_by_hand(
    change: dict[str, float | None], p_mae: float, p_pinball: float | None, verdict: str
) -> None:
    got, reasons = model_tests.judge({**GOOD, **change}, REFS, p_mae, p_pinball)
    assert got == verdict
    assert bool(reasons) == (verdict != "pass")
    if verdict == "warn":
        assert "against lightgbm" in reasons[0]  # the best single model, not LEAR


# T-157
def test_t157_the_reference_is_the_best_fixed_single_model_of_each_segment() -> None:
    # LEAR is the best in this segment: the margin is counted against it.
    refs = {"lear": {"mae": 9.0, "pinball": 3.0}, "lightgbm": {"mae": 10.0, "pinball": 3.0}}
    assert model_tests.judge(GOOD, refs, 0.01, 0.01)[0] == "fail"  # 11 % worse than LEAR
    assert model_tests.judge(GOOD, {}, 0.01, 0.01)[0] == "pass"  # no reference, no margin


def _three_runs() -> tuple[list[date], dict[str, pl.DataFrame]]:
    """40 days (11 at weekends): a good candidate, a single model as good, two naive runs."""
    span = list(days(date(2025, 4, 1), date(2025, 5, 10)))
    runs = {
        "candidate": run_frame(span, noise=1.0, spread=1.0, seed=1),
        "single": run_frame(span, noise=1.0, spread=1.0, seed=2),
        "naive": run_frame(span, noise=8.0, quantiles=False, seed=3),
        "naive_quantiles": run_frame(span, noise=8.0, spread=8.0, seed=4),
    }
    return span, runs


# T-157
def test_t157_a_good_candidate_passes_and_a_short_bad_segment_does_not_decide() -> None:
    _span, runs = _three_runs()
    calendar = calendar_of(runs["candidate"])

    def check(candidate: pl.DataFrame) -> list[model_tests.SegmentResult]:
        return model_tests.check_segments(
            candidate, {"single": runs["single"]}, runs["naive"], runs["naive_quantiles"], calendar
        )

    results = check(runs["candidate"])
    assert model_tests.passed(results)
    assert all(r.verdict in ("pass", "warn") for r in results if r.decides)
    weekends = next(r for r in results if r.segment == "weekends and holidays")
    assert weekends.days == 11
    assert not weekends.decides
    # Broken only at weekends (11 days): reported as a failure, but it does not decide.
    weekend = pl.col("delivery_day").dt.weekday() >= 6
    broken = (
        runs["candidate"]
        .with_columns(
            pl.when(weekend).then(pl.col(c) + 30).otherwise(pl.col(c)).alias(c)
            for c in ["prediction", *COLUMNS]
        )
        .with_columns(error=pl.col("prediction") - pl.col("target_price"))
    )
    results = check(broken)
    weekends = next(r for r in results if r.segment == "weekends and holidays")
    assert weekends.verdict == "fail"
    assert not weekends.decides
    # It still fails the whole period, which decides.
    assert next(r for r in results if r.segment == "all days").verdict == "fail"
    assert not model_tests.passed(results)
    # Broken in the solar hours of every day (40 days): fails there.
    solar = (
        pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour().is_between(10, 17)
    )
    noon = (
        runs["candidate"]
        .with_columns(
            pl.when(solar).then(runs["naive_quantiles"].get_column(c)).otherwise(pl.col(c)).alias(c)
            for c in ["prediction", *COLUMNS]
        )
        .with_columns(error=pl.col("prediction") - pl.col("target_price"))
    )
    results = check(noon)
    assert next(r for r in results if r.segment.startswith("solar")).verdict == "fail"
    assert next(r for r in results if r.segment.startswith("night")).verdict != "fail"
    assert not model_tests.passed(results)
    # A naive candidate fails: it does not beat the naive, and has no quantiles.
    assert not model_tests.passed(check(runs["naive"]))
    text = model_tests.describe(weekends)
    assert "does not decide" in text
    assert "fail" in text


def _folder(root: Path, recipe: str, frame: pl.DataFrame, plan: str = "official",
            calibrated_from: date | None = None, mae: float | None = None) -> Path:  # fmt: skip
    folder = root / f"{recipe}-{plan}-validation-{abs(hash(recipe)) % 10**12:012d}"
    folder.mkdir(parents=True)
    first, last = frame.get_column("delivery_day").min(), frame.get_column("delivery_day").max()
    spec = {"recipe": recipe, "plan": plan, "first": str(first), "last": str(last)}
    (folder / "spec.json").write_text(json.dumps(spec))
    frame.write_parquet(folder / "predictions.parquet")
    (folder / "summary.json").write_text(json.dumps({"overall": {"mae": mae or 0.0}}))
    if calibrated_from is not None:
        adjustments = frame.select("delivery_day").unique().sort("delivery_day")
        adjustments = adjustments.with_columns(calibrated=pl.col("delivery_day") >= calibrated_from)
        adjustments.write_parquet(folder / "adjustments.parquet")
    return folder


# T-157
def test_t157_run_folders_are_cut_to_the_calibrated_days_and_named_by_their_recipe(
    tmp_path: Path,
) -> None:
    span, runs = _three_runs()
    calibrated_from = span[10]
    candidate = _folder(tmp_path, "combination_with_mlp_calibrated_w56", runs["candidate"],
                        calibrated_from=calibrated_from)  # fmt: skip
    single = _folder(tmp_path, "lightgbm_from_2023_calibrated_w56", runs["single"],
                     calibrated_from=calibrated_from)  # fmt: skip
    naive = _folder(tmp_path, "naive_daily", runs["naive"])
    naive_q = _folder(tmp_path, "naive_quantiles", runs["naive_quantiles"])
    calendar = calendar_of(runs["candidate"])
    results = model_tests.check_runs(candidate, [single], naive, naive_q, calendar)
    every_day = results[0]
    assert every_day.days == len(span) - 10
    assert every_day.reference_mae_name == "lightgbm_from_2023_calibrated_w56"
    other = _folder(tmp_path, "lear_x", runs["single"], plan="fallback")
    with pytest.raises(model_tests.ModelTestError, match="differ in plan"):
        model_tests.check_runs(candidate, [other], naive, naive_q, calendar)


# T-157
def test_t157_the_reference_of_a_family_is_its_best_recipe_without_the_ablation(
    tmp_path: Path,
) -> None:
    _, runs = _three_runs()
    frame = runs["single"]
    names = ["lightgbm_a", "lightgbm_b", "lightgbm_from_2023_lear_information",
             "lightgbm_b_calibrated_w56", "lear_a"]  # fmt: skip
    maes = {"lightgbm_a": 12.0, "lightgbm_b": 11.0, "lightgbm_from_2023_lear_information": 9.0,
            "lightgbm_b_calibrated_w56": 8.0, "lear_a": 1.0}  # fmt: skip
    for name in names:
        _folder(tmp_path, name, frame, mae=maes[name])
    best = model_tests.best_recipe(tmp_path, [*names, "lightgbm_never_run"], "lightgbm",
                                   "official", "validation")  # fmt: skip
    assert best == "lightgbm_b"
    with pytest.raises(model_tests.ModelTestError, match="no finished run"):
        model_tests.best_recipe(tmp_path, names, "mlp", "official", "validation")


# ---------------------------------------------------------------- T-159 perturbations


def _rows(n_days: int = 2) -> pl.DataFrame:
    """Rows to forecast of `n_days` days with every input of the changes."""
    data = model_data(date(2024, 5, 6), date(2024, 5, 6) + timedelta(days=n_days - 1), seed=159)
    rows = data.features.filter(pl.col("plan") == "official")
    positive = ["demand_fc", "wind_fc", "solar_fc", "gas_price"]
    rows = rows.with_columns([(pl.col(c).abs() * 1000 + 100).alias(c) for c in positive])
    rows = rows.with_columns(wind_solar_fc=pl.col("wind_fc") + pl.col("solar_fc") + 7.0)
    return behaviour._residual(rows)


# T-159
@pytest.mark.parametrize(
    ("change", "moved"),
    [
        ("solar", {"solar_fc", "wind_solar_fc", "residual_fc", "residual_fc_mean",
                   "residual_fc_max"}),
        ("wind", {"wind_fc", "wind_solar_fc", "residual_fc", "residual_fc_mean",
                  "residual_fc_max"}),
        ("demand", {"demand_fc", "residual_fc", "residual_fc_mean", "residual_fc_max"}),
        ("gas", {"gas_price"}),
    ],
)  # fmt: skip
def test_t159_each_change_moves_its_input_and_what_depends_on_it_only(
    change: str, moved: set[str]
) -> None:
    rows = _rows()
    after = behaviour.perturb(rows, change)
    assert after.columns == rows.columns
    assert after.height == rows.height
    changed = {c for c in rows.columns if not rows.get_column(c).equals(after.get_column(c))}
    assert changed == moved
    a, b = rows.to_dict(as_series=True), after.to_dict(as_series=True)
    if change == "solar":
        assert np.allclose(b["solar_fc"], 1.2 * a["solar_fc"])
        assert np.allclose(b["wind_solar_fc"] - a["wind_solar_fc"], 0.2 * a["solar_fc"])
    if change == "wind":
        assert np.allclose(b["wind_fc"], 1.2 * a["wind_fc"])
        assert np.allclose(b["wind_solar_fc"] - a["wind_solar_fc"], 0.2 * a["wind_fc"])
    if change == "demand":
        assert np.allclose(b["demand_fc"], 1.05 * a["demand_fc"])
    if change == "gas":
        assert np.allclose(b["gas_price"], 1.2 * a["gas_price"])
    residual = b["demand_fc"] - b["wind_fc"] - b["solar_fc"]
    assert np.allclose(b["residual_fc"], residual)
    for day in rows.get_column("delivery_day").unique():
        part = after.filter(pl.col("delivery_day") == day)
        assert np.allclose(part["residual_fc_mean"], float(part["residual_fc"].mean()))  # type: ignore[arg-type]
        assert np.allclose(part["residual_fc_max"], float(part["residual_fc"].max()))  # type: ignore[arg-type]
    with pytest.raises(behaviour.BehaviourError, match="unknown change"):
        behaviour.perturb(rows, "rain")


# ---------------------------------------------------------------- T-160 the logic


def _toy(solar: float) -> Callable[[pl.DataFrame], pl.Series]:
    """A model `price = 200 + solar * solar_fc - wind_fc / 10 + demand_fc / 10 + gas / 100`."""

    def predict(rows: pl.DataFrame) -> pl.Series:
        gas_term = pl.col("gas_price") / 100
        value = 200 + solar * pl.col("solar_fc") - pl.col("wind_fc") / 10
        return rows.select(value + pl.col("demand_fc") / 10 + gas_term).to_series()

    return predict


def _verdicts(models: dict[str, Callable[[pl.DataFrame], pl.Series]], n_days: int = 8
              ) -> dict[tuple[str, str], behaviour.BehaviourResult]:  # fmt: skip
    rows = _rows(n_days)
    tables = []
    for day in rows.get_column("delivery_day").unique().sort():
        part = rows.filter(pl.col("delivery_day") == day)
        tables += [behaviour.changes_of(part, f, name) for name, f in models.items()]
    table = behaviour.with_combination(pl.concat(tables))
    return {(r.model, r.change): r for r in behaviour.judge(behaviour.daily_changes(table))}


# T-160
def test_t160_a_sensible_toy_model_passes_and_a_wrong_one_fails() -> None:
    found = _verdicts({"good": _toy(solar=-0.1), "other": _toy(solar=-0.2)})
    assert all(r.passed for r in found.values())
    assert ("good", "gas") not in found  # the gas is judged only on the mean
    assert found["combination", "solar"].mean < 0
    found = _verdicts({"wrong": _toy(solar=+0.1)})
    assert not found["wrong", "solar"].passed
    assert found["wrong", "solar"].wrong_days == 8
    assert found["wrong", "wind"].passed
    assert found["wrong", "demand"].passed


# T-160
def test_t160_the_mean_is_the_mean_of_the_members() -> None:
    rows = _rows(1)
    table = behaviour.with_combination(
        pl.concat(
            [
                behaviour.changes_of(rows, _toy(-0.1), "a"),
                behaviour.changes_of(rows, _toy(-0.3), "b"),
            ]
        )
    )
    by = {m: table.filter(pl.col("model") == m).sort("change", "delivery_start")
          for m in ("a", "b", behaviour.COMBINATION)}  # fmt: skip
    assert np.allclose(by["combination"]["after"], (by["a"]["after"] + by["b"]["after"]) / 2)


# T-160
@pytest.mark.parametrize(
    ("deltas", "passed"),
    [
        ([1.0] * 5 + [-1.0] * 3, True),  # up on average and on 5 of 8 days
        ([1.0] * 4 + [-0.1] * 4, False),  # up on average, but only on 4 days
        ([0.1] * 6 + [-5.0] * 2, False),  # up on 6 days, down on average
    ],
)
def test_t160_the_gas_rule_by_hand(deltas: list[float], passed: bool) -> None:
    daily = pl.DataFrame(
        {
            "model": [behaviour.COMBINATION] * 8 + ["lightgbm"] * 8,
            "change": ["gas"] * 16,
            "delivery_day": list(days(date(2025, 1, 6), date(2025, 1, 13))) * 2,
            "delta": deltas + [-1.0] * 8,
        }
    )
    results = behaviour.judge(daily)
    assert [r.model for r in results] == [behaviour.COMBINATION]
    assert results[0].passed is passed


# T-160
def test_t160_the_sample_days_are_two_working_days_a_season_always_the_same() -> None:
    year = list(days(date(2024, 12, 1), date(2025, 11, 30)))
    picked = behaviour.sample_days(year)
    assert picked == behaviour.sample_days(year)
    assert len(picked) == 8
    assert picked == sorted(picked)
    assert all(d.weekday() < 5 for d in picked)
    seasons = [behaviour.SEASON_OF[d.month] for d in picked]
    assert sorted(seasons) == [0, 0, 1, 1, 2, 2, 3, 3]


# T-160
def test_t160_holidays_on_real_days_against_the_naive_runs() -> None:
    span = list(days(date(2025, 4, 28), date(2025, 5, 4)))  # 1 May (Thu), 3-4 May weekend
    good = run_frame(span, noise=1.0, seed=1)
    naive = run_frame(span, noise=9.0, seed=2)
    calendar = calendar_of(good, holidays=(date(2025, 5, 1), date(2025, 5, 3)))
    assert behaviour.weekday_holidays(calendar) == [date(2025, 5, 1)]
    result = behaviour.holiday_check(good, {"naive_daily": naive}, calendar)
    assert result.days == [date(2025, 5, 1)]
    assert result.passed
    assert not behaviour.holiday_check(naive, {"good": good}, calendar).passed
    with pytest.raises(behaviour.BehaviourError, match="no weekday national holiday"):
        behaviour.holiday_check(good, {"n": naive}, calendar_of(good))


# ---------------------------------------------------------------- T-162 TreeSHAP


FIRST = date(2024, 1, 1)


@pytest.fixture(scope="module")
def data() -> engine.BacktestData:
    """110 days of made-up data with every base feature; the gas age is constant."""
    made = model_data(FIRST, FIRST + timedelta(days=109), seed=162)
    return replace(made, features=made.features.with_columns(gas_age_days=pl.lit(1.0)))


GBM = gbm.Gbm("lightgbm_t", Expanding(FIRST))
GBM_TUNING = {"settings": gbm.AUDIT_SETTINGS, "trees": dict.fromkeys(COLUMNS, 40)}


def _decision(day: date) -> date:
    return day - timedelta(days=1)


# T-162
def test_t162_treeshap_adds_up_to_the_median_and_a_constant_input_gets_nothing(
    data: engine.BacktestData,
) -> None:
    day = FIRST + timedelta(days=100)
    train = training_rows(data, GBM, _decision(day), "official")
    fitted = GBM.fit(train, GBM_TUNING)
    rows = prediction_rows(data, _decision(day), "official")
    hourly = gbm.hourly_rows(rows, fitted.inputs)
    medians = fitted.boosters[QUANTILES.index(0.5)].predict(gbm.matrix(hourly, fitted.inputs))
    for hour in (0, 12, 21):
        e = explain.explain_gbm(fitted, rows, hour)
        assert e.prediction == pytest.approx(medians[hour], abs=1e-9)
        assert abs(e.gap) < 1e-6
        assert e.inputs["gas_age_days"] == 0.0
        assert set(e.inputs) == set(fitted.inputs)
    with pytest.raises(explain.ExplainError, match="rows for hour 24"):
        explain.explain_gbm(fitted, rows, 24)


# ---------------------------------------------------------------- T-163 integrated gradients


def _numpy_function(f: Callable[[torch.Tensor], torch.Tensor]) -> Callable[[np.ndarray], float]:
    def value(x: np.ndarray) -> float:
        with torch.no_grad():
            return float(f(torch.tensor(x[None, :], dtype=torch.float64))[0])

    return value


# T-163
def test_t163_on_a_linear_model_the_shares_are_coefficient_times_distance() -> None:
    rng = np.random.default_rng(163)
    w, x, b = rng.normal(size=6), rng.normal(size=6), rng.normal(size=6)
    shares, base, prediction = explain.integrated_gradients(
        lambda t: t @ torch.tensor(w) + 3.0, x, b, steps=4
    )
    assert np.allclose(shares, w * (x - b), atol=1e-12)
    assert prediction - base == pytest.approx(float(w @ (x - b)), abs=1e-12)


# T-163
def test_t163_on_a_curved_model_the_shares_add_up_within_one_percent() -> None:
    rng = np.random.default_rng(1631)
    w = torch.tensor(rng.normal(size=5) * 3)

    def curved(t: torch.Tensor) -> torch.Tensor:
        return (torch.tanh(t) * w).sum(dim=1) + torch.asinh(t[:, 0] * t[:, 1]) * 5

    x, b = rng.normal(size=5) * 2, np.zeros(5)
    shares, base, prediction = explain.integrated_gradients(curved, x, b)
    assert abs(shares.sum() - (prediction - base)) < 0.01 * abs(prediction - base)
    with pytest.raises(explain.ExplainError, match="same inputs"):
        explain.integrated_gradients(curved, x, np.zeros(4))


def _network(train: pl.DataFrame, extended: bool, seed: int, epochs: int = 0) -> mlp.MlpModel:
    """A network on the made-up rows: random weights, or trained for a few `epochs`. A
    random network is far rougher than a trained one (integrated gradients then miss by up
    to 40 % on some hours, against 0.3 % once trained): the 1 % of T-163 is checked on a
    trained one, like the real network."""
    inputs = mlp.input_names(True, extended)
    frame = mlp.input_frame(train, True, extended).drop_nulls([*inputs, *mlp.TARGETS])
    x = frame.select(inputs).to_numpy().astype(float)
    y = frame.select(mlp.TARGETS).to_numpy().astype(float)
    scaling = mlp.Scaling.fit(inputs, x, y)
    if epochs:
        settings = {"layers": 2, "width": 32, "dropout": 0.1, "learning_rate": 3e-3,
                    "weight_decay": 0.0}  # fmt: skip
        sx, sy = scaling.inputs(x), scaling.prices(y)
        nets = tuple(mlp.train(sx, sy, settings, s, epochs=epochs).net for s in mlp.SEEDS)
    else:
        torch.manual_seed(seed)
        nets = tuple(mlp.QuantileMLP(len(inputs), 2, 16, 0.0) for _ in mlp.SEEDS)
    return mlp.MlpModel({}, nets, scaling, inputs, QuarterProfile.fit(train), True, extended)


# T-163
@pytest.mark.parametrize("extended", [False, True])
def test_t163_the_network_is_explained_in_euros_and_adds_up(
    data: engine.BacktestData, extended: bool
) -> None:
    day = FIRST + timedelta(days=100)
    train = training_rows(data, GBM, _decision(day), "official")
    network = _network(train, extended, seed=163, epochs=30)
    rows = prediction_rows(data, _decision(day), "official")
    mean, _ = network.levels(mlp.input_frame(rows, True, extended))
    for hour in range(24):
        e = explain.explain_mlp(network, train, rows, hour)
        assert e.prediction == pytest.approx(mean[0, hour, mlp.MEDIAN], abs=1e-3)  # 32 bits
        assert abs(e.gap) < 0.01 * abs(e.prediction - e.base)
        again = explain.explain_mlp(network, train, rows, hour)  # the same, up to rounding
        assert again.prediction == e.prediction
        assert np.allclose(list(again.inputs.values()), list(e.inputs.values()), atol=1e-9)
    reference = explain.reference_input(mlp.input_frame(train, True, extended), network.inputs)
    function = _numpy_function(explain.mlp_function(network, 3))
    assert explain.explain_mlp(network, train, rows, 3).base == pytest.approx(function(reference))
    empty = replace(network, nets=(), scaling=None)
    with pytest.raises(explain.ExplainError, match="too few days"):
        explain.explain_mlp(empty, train, rows, 3)


# T-163
def test_t163_the_reference_comes_from_complete_training_days_only() -> None:
    matrix = pl.DataFrame({"a": [1.0, 3.0, None, 100.0], "b": [2.0, 4.0, 5.0, None]})
    assert explain.reference_input(matrix.head(2), ["a", "b"]).tolist() == [2.0, 3.0]
    assert explain.reference_input(matrix, ["a", "b"]).tolist() == [2.0, 3.0]
    with pytest.raises(explain.ExplainError, match="no complete training day"):
        explain.reference_input(matrix.tail(2), ["a", "b"])


# ---------------------------------------------------------------- T-164 LEAR


def _lear(train: pl.DataFrame, seed: int, off: str) -> lear.LearModel:
    """Two LEAR fits with random coefficients; the input `off` has coefficient 0 in both
    (LASSO switched it off)."""
    inputs = lear.input_names(True)
    matrix = lear.daily_matrix(train, True).drop_nulls(inputs)
    x = matrix.select(inputs).to_numpy().astype(float)
    rng = np.random.default_rng(seed)
    fits = []
    for _ in range(2):
        coefficients = rng.normal(scale=0.05, size=(24, len(inputs)))
        coefficients[:, inputs.index(off)] = 0.0
        y_scalers = [lear.InvariantScaler.fit(rng.normal(50, 10, size=(30, 1))) for _ in range(24)]
        fits.append(lear.LearFit(inputs, lear.InvariantScaler.fit(x[:, :-7]), y_scalers,
                                 coefficients, rng.normal(size=24), np.ones(24)))  # fmt: skip
    return lear.LearModel({}, tuple(fits), None, QuarterProfile.fit(train), True)


# T-164
def test_t164_lear_adds_up_and_an_input_switched_off_gets_zero(data: engine.BacktestData) -> None:
    day = FIRST + timedelta(days=100)
    train = training_rows(data, GBM, _decision(day), "official")
    off = "demand_T-7_h05"
    model = _lear(train, 164, off)
    rows = prediction_rows(data, _decision(day), "official")
    matrix = lear.daily_matrix(rows, True)
    expected = np.mean([fit.predict(matrix) for fit in model.fits], axis=0)[0]
    for hour in (5, 19):
        e = explain.explain_lear(model, train, rows, hour)
        assert e.prediction == pytest.approx(expected[hour], abs=1e-8)
        assert abs(e.gap) < 0.01 * abs(e.prediction - e.base)
        assert e.inputs[off] == 0.0
    with pytest.raises(explain.ExplainError, match="too few days"):
        explain.explain_lear(replace(model, fits=()), train, rows, 5)
    missing = rows.with_columns(price_lag2=pl.lit(None, pl.Float64))
    with pytest.raises(explain.ExplainError, match="missing"):
        explain.explain_lear(model, train, missing, 5)


# ---------------------------------------------------------------- T-165 families, the mean


def _every_input() -> set[str]:
    names: set[str] = set()
    for official in (True, False):
        names |= set(lear.input_names(official))
        for extended in (True, False):
            names |= set(mlp.input_names(official, extended))
    for plan in ("official", "fallback"):
        names |= set(feature_columns(plan)) - {"quarter"}
    return names | set(gbm.LEAR_INFORMATION)


# T-165
def test_t165_every_input_is_in_exactly_one_family() -> None:
    names = _every_input()
    assert len(names) > 300
    for name in names:
        assert len(explain.groups_matching(name)) == 1, name
    families = {explain.group_of(n) for n in names}
    assert families == set(explain.GROUPS)
    with pytest.raises(explain.ExplainError, match="in 0 families"):
        explain.group_of("rain_fc")


# T-165
def test_t165_an_input_in_two_families_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(explain.GROUPS, "wind and solar", (r"^wind_", r"^solar_", r"^gas_"))
    with pytest.raises(explain.ExplainError, match="in 2 families"):
        explain.group_of("gas_price")


# T-165
def test_t165_the_mean_of_explanations_explains_the_mean() -> None:
    a = explain.explanation("a", 110.0, 70.0, {"price_lag1": 30.0, "gas_price": 9.0})
    b = explain.explanation("b", 130.0, 90.0, {"price_lag1_h21": 10.0, "solar_fc_h12": 29.5})
    mean = explain.combine([a, b])
    assert mean.prediction == 120.0
    assert mean.base == 80.0
    assert mean.groups["past prices"] == 20.0
    assert mean.groups["gas"] == 4.5
    assert mean.groups["wind and solar"] == 14.75
    assert mean.gap == pytest.approx((a.gap + b.gap) / 2)
    assert mean.base + sum(mean.groups.values()) + mean.gap == pytest.approx(mean.prediction)
    assert a.top_inputs(1) == [("price_lag1", 30.0)]
    with pytest.raises(explain.ExplainError, match="nothing to combine"):
        explain.combine([])
    with pytest.raises(explain.ExplainError, match="no explanation method"):
        explain.explain_model(object(), pl.DataFrame(), pl.DataFrame(), 0, "x")


# ---------------------------------------------------------------- T-166 permutation


def _perm_rows() -> pl.DataFrame:
    """Three hourly days, two quarter-hour days and the autumn clock change of 2024 (25
    periods): value = 1000 * day + 10 * hour + quarter."""
    picked = [date(2024, 10, 25), date(2024, 10, 26), date(2024, 10, 27), date(2024, 10, 28),
              date(2025, 10, 6), date(2025, 10, 7)]  # fmt: skip
    out = []
    for i, day in enumerate(picked):
        starts = periods(day)
        for start in starts:
            local = start.astimezone(MADRID)
            value = 1000 * i + 10 * local.hour + local.minute // 15
            out.append({"delivery_day": day, "delivery_start": start,
                        "resolution_min": 60 if len(starts) <= 25 else 15,
                        "residual_fc": float(value), "gas_price": float(-value)})  # fmt: skip
    return pl.DataFrame(out).with_columns(
        pl.col("delivery_start").cast(pl.Datetime("us", "UTC")),
        pl.col("resolution_min").cast(pl.Int16),
    )


# T-166
def test_t166_a_shuffle_keeps_the_hour_and_the_resolution_and_repeats_with_its_seed() -> None:
    rows = _perm_rows()
    moved = explain.permute(rows, ["residual_fc"], seed=7)
    assert moved.height == rows.height
    assert moved.select("delivery_start", "gas_price").equals(
        rows.select("delivery_start", "gas_price")
    )
    assert moved.equals(explain.permute(rows, ["residual_fc"], seed=7))
    assert not moved.equals(rows)
    own = rows.get_column("residual_fc") % 1000
    assert (moved.get_column("residual_fc") % 1000).equals(own)  # same hour and quarter
    source_day = (moved.get_column("residual_fc") // 1000).cast(pl.Int64)
    quarter = rows.get_column("resolution_min") == 15
    assert set(source_day.filter(quarter).to_list()) == {4, 5}
    assert set(source_day.filter(~quarter).to_list()) <= {0, 1, 2, 3}


# T-166
def test_t166_only_the_family_the_model_uses_raises_the_mae() -> None:
    rows = _perm_rows()
    actual = 2 * rows.get_column("residual_fc")

    def predict(frame: pl.DataFrame) -> dict[str, pl.Series]:
        return {"toy": 2 * frame.get_column("residual_fc")}

    families = ["residual demand", "gas", "regime"]
    table = explain.permutation_importance(rows, actual, predict, families, repeats=3)
    increase = dict(zip(table["family"], table["increase"], strict=True))
    assert increase["residual demand"] > 100
    assert increase["gas"] == 0.0
    assert increase["regime"] == 0.0
    assert table.equals(explain.permutation_importance(rows, actual, predict, families, repeats=3))


# ---------------------------------------------------------------- the engine's part


WINDOW = Expanding(FIRST)


@dataclass(frozen=True)
class _Network:
    """A recipe whose fit gives a network with random weights (fast)."""

    name: str = "mlp_t"
    window: Expanding = WINDOW
    refit_every: int = 7
    retune_every: int = 7

    def params(self) -> dict[str, Any]:
        return {}

    def fit(self, train: pl.DataFrame, tuning: Any) -> mlp.MlpModel:
        return _network(train, extended=False, seed=1)


LEAR = lear.Lear("lear_t", (None,), Expanding(FIRST))
RECIPES: dict[str, Recipe] = {"lear_t": LEAR, "lightgbm_t": GBM, "mlp_t": _Network()}


def _combination(root: Path, first: date, last: date) -> Path:
    """A combination run folder of three members (only what `fitted_members` reads), with
    LightGBM's stored tuning."""
    members = []
    for name in RECIPES:
        folder = root / f"{name}-official-custom-000000000000"
        (folder / "tuning").mkdir(parents=True)
        (folder / "tuning" / f"{first.isoformat()}.json").write_text(json.dumps(GBM_TUNING))
        members.append(folder.name)
    folder = root / "combination_t-official-custom-000000000000"
    folder.mkdir()
    spec = {"plan": "official", "first": str(first), "last": str(last),
            "params": {"recipes": list(RECIPES), "members": members}}  # fmt: skip
    (folder / "spec.json").write_text(json.dumps(spec))
    return folder


# T-163, T-165
def test_t163_t165_the_engine_explains_the_combination_without_looking_ahead(
    data: engine.BacktestData, tmp_path: Path
) -> None:
    first, day = FIRST + timedelta(days=95), FIRST + timedelta(days=100)
    combination = _combination(tmp_path, first, first + timedelta(days=10))
    members = engine.fitted_members(data, combination, day, RECIPES)
    assert [m.name for m in members] == list(RECIPES)
    mean, parts = engine.explain_forecast(data, "official", day, 21, members)
    rows = prediction_rows(data, _decision(day), "official")
    hour = rows.with_row_index().filter(
        pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour() == 21
    )["index"][0]
    forecasts = [engine.forecast_day(m.model, rows)[hour] for m in members]
    assert mean.prediction == pytest.approx(float(np.mean(forecasts)), abs=1e-3)
    assert mean == explain.combine(parts)
    poisoned = poison_future(data, _decision(day), seed=163)
    again = engine.fitted_members(poisoned, combination, day, RECIPES)
    mean_again, _ = engine.explain_forecast(poisoned, "official", day, 21, again)
    assert mean_again.prediction == pytest.approx(mean.prediction, abs=1e-9)
    for family, value in mean.groups.items():
        assert mean_again.groups[family] == pytest.approx(value, abs=1e-9)
    with pytest.raises(engine.BacktestError, match="is not a day of"):
        engine.fitted_members(data, combination, FIRST, RECIPES)


@dataclass(frozen=True)
class _Lag:
    """A model that forecasts yesterday's price plus a share of the solar."""

    tuning: dict[str, Any]
    solar: float

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return rows.select(pl.col("price_lag1") + self.solar * pl.col("solar_fc")).to_series()


# T-160, T-166
def test_t160_t166_the_engine_runs_the_changes_and_the_importance(
    data: engine.BacktestData,
) -> None:
    starts = [FIRST + timedelta(days=60), FIRST + timedelta(days=90)]
    fitted = {
        d: [
            FittedMember("a", _Lag({}, -1.0), pl.DataFrame()),
            FittedMember("b", _Lag({}, -2.0), pl.DataFrame()),
        ]
        for d in starts
    }
    table = engine.behaviour_changes(data, "official", fitted)
    assert set(table.get_column("model")) == {"a", "b", behaviour.COMBINATION}
    found = {(r.model, r.change): r for r in behaviour.judge(behaviour.daily_changes(table))}
    assert found["a", "solar"].mean < 0
    assert found["a", "solar"].days == 2
    last = FIRST + timedelta(days=93)
    importance = engine.importance(data, "official", fitted, last, repeats=1)
    assert set(importance.get_column("model")) == {"a", "b", behaviour.COMBINATION}
    by = {(m, f): v for m, f, v in importance.select("model", "family", "increase").iter_rows()}
    assert by["a", "past prices"] > 0
    assert by["a", "gas"] == 0.0
    late = {date(2025, 11, 28): fitted[starts[0]]}
    with pytest.raises(LockedPeriodError):
        engine.importance(data, "official", late, date(2025, 12, 4), repeats=1)


def test_the_engine_calendar_has_one_row_per_period_of_the_plan(
    data: engine.BacktestData,
) -> None:
    found = engine.calendar(data, "official")
    assert found.columns == ["delivery_start", "weekend", "holiday_national"]
    assert found.height == data.features.filter(pl.col("plan") == "official").height


# T-157
def test_t157_the_command_checks_the_calibrated_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from electricity_battery import cli

    _, runs = _three_runs()
    root = tmp_path / "backtests"
    calibrated = date(2025, 4, 1)
    for name in ("lear_ensemble", "lightgbm_from_2023", "mlp_lear_inputs_from_2019"):
        _folder(root, name, runs["single"], mae=10.0)
        _folder(root, f"{name}_calibrated_w56", runs["single"], calibrated_from=calibrated)
    _folder(root, "combination_with_mlp_calibrated_w56", runs["candidate"],
            calibrated_from=calibrated)  # fmt: skip
    _folder(root, "naive_daily", runs["naive"])
    _folder(root, "naive_quantiles", runs["naive_quantiles"])
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(engine, "load_data", lambda store: None)
    monkeypatch.setattr(engine, "calendar", lambda data, plan: calendar_of(runs["candidate"]))
    assert cli.main(["model-check", "--plan", "official"]) == 0
    out = capsys.readouterr().out
    assert "combination_with_mlp_calibrated_w56 (official): passed" in out
    assert "solar hours (10-17 h):" in out
    broken = runs["candidate"].with_columns(pl.col("prediction") + 40, pl.col("error") + 40)
    for folder in root.glob("combination_with_mlp_calibrated_w56-*"):
        broken.write_parquet(folder / "predictions.parquet")
    assert cli.main(["model-check", "--plan", "official"]) == 1
    assert "FAILED" in capsys.readouterr().out
    assert cli.main(["model-check", "--plan", "fallback"]) == 1
    assert "model-check failed" in capsys.readouterr().err
