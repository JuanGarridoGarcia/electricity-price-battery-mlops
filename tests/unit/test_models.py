"""Tests of the classical models of step 3.3 (D-044 to D-048): T-112 to T-116 and T-118 to
T-122 (T-117 is in test_features.py). Made-up data only (T-14)."""

import json
import math
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import polars as pl
import pytest
from scipy import stats  # type: ignore[import-untyped]

from electricity_battery import cli
from electricity_battery.backtest import compare, gbm, lear, quarters
from electricity_battery.backtest.engine import (
    forecast_quantiles,
    prediction_rows,
    run,
    training_rows,
)
from electricity_battery.backtest.metrics import summary
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, REORDERED, column
from electricity_battery.backtest.quarters import TARGET, QuarterProfile
from electricity_battery.backtest.recipes import Expanding, Rolling
from electricity_battery.features.catalogue import columns as feature_columns
from electricity_battery.ingest.timeutil import MADRID
from tests.unit.backtest_samples import Constant
from tests.unit.model_samples import OFFICIAL_ONLY, model_data, period_rows

# ---------------------------------------------------------------- T-112 quarter profile


def _shape(hour: int, quarter: int) -> float:
    """A ramp inside each hour that grows in the evening, like the real one (D-044)."""
    return (quarter - 1.5) * (2.0 + hour)


def _profile_rows(first: date, last: date, seed: int = 112) -> pl.DataFrame:
    rng = random.Random(seed)  # noqa: S311 (made-up data)
    level = {d: rng.uniform(20, 120) for d in [first + timedelta(days=i) for i in range(400)]}

    def value(day: date, start: datetime) -> float:
        local = start.astimezone(MADRID)
        return (
            level[day] + 3 * local.hour + _shape(local.hour, local.minute // 15) + rng.gauss(0, 2)
        )

    return period_rows(first, last, value)


def _hand_profile(rows: pl.DataFrame) -> dict[tuple[int, int], float]:
    """D-044 by hand: last 56 quarter-hour days, deviation from the mean of the hour, mean
    by hour and quarter."""
    known = [r for r in rows.iter_rows(named=True) if r["resolution_min"] == 15]
    last = max(r["delivery_day"] for r in known)
    recent = [r for r in known if r["delivery_day"] > last - timedelta(days=56)]
    by_hour: dict[tuple[date, int], list[float]] = defaultdict(list)
    for r in recent:
        by_hour[r["delivery_day"], r["hour"]].append(r[TARGET])
    deviations: dict[tuple[int, int], list[float]] = defaultdict(list)
    for r in recent:
        mean = statistics.fmean(by_hour[r["delivery_day"], r["hour"]])
        deviations[r["hour"], r["quarter"]].append(r[TARGET] - mean)
    return {key: statistics.fmean(values) for key, values in deviations.items()}


# T-112
def test_t112_the_profile_is_the_mean_deviation_of_the_last_56_quarter_hour_days() -> None:
    rows = _profile_rows(date(2025, 10, 1), date(2025, 12, 10))
    profile = QuarterProfile.fit(rows)
    assert profile.days == 56
    assert profile.offsets is not None
    expected = _hand_profile(rows)
    got = {(r["hour"], r["quarter"]): r["offset"] for r in profile.offsets.iter_rows(named=True)}
    assert got.keys() == expected.keys()
    assert len(got) == 96
    for key, value in expected.items():
        assert got[key] == pytest.approx(value, abs=1e-9), key
    # The four quarters of an hour sum to zero: the mean of the hour does not move.
    for hour in range(24):
        assert sum(got[hour, q] for q in range(4)) == pytest.approx(0.0, abs=1e-9)
    # It finds the ramp that was put in the data.
    assert got[18, 3] - got[18, 0] == pytest.approx(3 * (2.0 + 18), abs=1.0)


# T-112
def test_t112_the_profile_is_zero_before_october_2025_and_with_fewer_than_14_days() -> None:
    hourly = _profile_rows(date(2025, 8, 1), date(2025, 9, 30))
    assert QuarterProfile.fit(hourly).offsets is None
    assert (QuarterProfile.fit(hourly).shift(hourly) == 0.0).all()
    thirteen = _profile_rows(date(2025, 9, 1), date(2025, 10, 13))
    assert QuarterProfile.fit(thirteen).offsets is None
    assert QuarterProfile.fit(thirteen).days == 13
    assert (QuarterProfile.fit(thirteen).shift(thirteen) == 0.0).all()
    fourteen = _profile_rows(date(2025, 9, 1), date(2025, 10, 14))
    assert QuarterProfile.fit(fourteen).offsets is not None
    # Hourly rows never move, even with a profile.
    shifted = QuarterProfile.fit(fourteen).shift(fourteen)
    hourly_rows = fourteen.get_column("resolution_min") == 60
    assert (shifted.filter(hourly_rows) == 0.0).all()


# T-112
def test_t112_the_profile_uses_only_days_with_a_known_price() -> None:
    known = _profile_rows(date(2025, 10, 1), date(2025, 11, 30))
    later = _profile_rows(date(2025, 12, 1), date(2025, 12, 20), seed=7).with_columns(
        pl.lit(None, pl.Float64).alias(TARGET)
    )
    with_unknown = QuarterProfile.fit(pl.concat([known, later]))
    alone = QuarterProfile.fit(known)
    assert with_unknown.offsets is not None
    assert alone.offsets is not None
    assert with_unknown.offsets.equals(alone.offsets)


# T-112
def test_t112_the_profile_moves_every_level_alike_so_they_never_cross() -> None:
    rows = _profile_rows(date(2025, 10, 1), date(2025, 12, 10))
    profile = QuarterProfile.fit(rows)
    day = rows.filter(pl.col("delivery_day") == date(2025, 12, 10))
    hourly = pl.DataFrame(
        {
            "delivery_day": [date(2025, 12, 10)] * 24,
            "hour": list(range(24)),
            "prediction": [50.0 + h for h in range(24)],
            **{c: [40.0 + h + 2 * i for h in range(24)] for i, c in enumerate(COLUMNS)},
        },
        schema_overrides={"hour": pl.Int8},
    )
    point, levels = quarters.back_to_periods(day, hourly, profile)
    assert levels is not None
    assert levels.height == day.height == 96
    values = levels.to_numpy()
    assert (np.diff(values, axis=1) >= 0).all()
    offset = profile.shift(day).to_numpy()
    base = quarters.to_periods(day, hourly, ["prediction", *COLUMNS])
    for c in COLUMNS:
        moved = levels.get_column(c).to_numpy() - base.get_column(c).to_numpy()
        assert np.allclose(moved, offset, atol=1e-9)
    assert np.allclose(point.to_numpy() - base.get_column("prediction").to_numpy(), offset)


# ---------------------------------------------------------------- T-113 hours and back


def _coded(day: date, start: datetime) -> float:
    """100 * day of month + Madrid hour + quarter / 10 (+ 0.05 for the second autumn 02:00)."""
    local = start.astimezone(MADRID)
    second = local.hour == 2 and local.utcoffset() == timedelta(hours=1) and local.month == 10
    return 100.0 * day.day + local.hour + (local.minute // 15) / 10 + 0.05 * second


# T-113
@pytest.mark.parametrize(
    ("day", "periods", "hours"),
    [
        (date(2025, 3, 30), 23, 23),  # spring, hourly
        (date(2024, 10, 27), 25, 24),  # autumn, hourly
        (date(2025, 11, 5), 96, 24),  # ordinary quarter-hour day
        (date(2025, 10, 26), 100, 24),  # autumn, quarter-hours
        (date(2026, 3, 29), 92, 23),  # spring, quarter-hours
    ],
    ids=str,
)
def test_t113_from_periods_to_hours_and_back_on_every_kind_of_day(
    day: date, periods: int, hours: int
) -> None:
    rows = period_rows(day, day, _coded)
    assert rows.height == periods
    hourly = quarters.to_hours(rows, [TARGET])
    assert hourly.height == hours
    # Each hour is the minute-weighted mean of its periods.
    for r in hourly.iter_rows(named=True):
        inside = rows.filter(pl.col("hour") == r["hour"]).get_column(TARGET).to_list()
        assert r[TARGET] == pytest.approx(statistics.fmean(inside), abs=1e-9)
    if day == date(2024, 10, 27):  # the two 02:00 hours are averaged
        assert hourly.filter(pl.col("hour") == 2)[TARGET][0] == pytest.approx(100 * 27 + 2.025)
    full = quarters.fill_missing_hours(hourly, [TARGET])
    assert full.height == 24
    assert full.get_column(TARGET).null_count() == 0
    if hours == 23:  # the missing 02:00 is the mean of 01:00 and 03:00
        at = {r["hour"]: r[TARGET] for r in full.iter_rows(named=True)}
        assert at[2] == pytest.approx((at[1] + at[3]) / 2, abs=1e-9)
    # Back to every period: each takes the forecast of its Madrid hour, none is missing.
    forecast = full.select("delivery_day", "hour", prediction=pl.col(TARGET) * 2)
    point, levels = quarters.back_to_periods(rows, forecast, QuarterProfile(None, 0))
    assert levels is None
    assert point.len() == periods
    assert point.null_count() == 0
    by_hour = {r["hour"]: r["prediction"] for r in forecast.iter_rows(named=True)}
    assert point.to_list() == [by_hour[h] for h in rows.get_column("hour").to_list()]


# ---------------------------------------------------------------- T-114 LEAR's inputs


def _price(n: int, h: int) -> float:
    return 100.0 * n + h


def _demand(n: int, h: int) -> float:
    return 20000.0 + 100 * n + h


def _wind(n: int, h: int) -> float:
    return 5000.0 + 100 * n + h


def _solar(n: int, h: int) -> float:
    return 1000.0 + 100 * n + h


FIRST_CODED = date(2024, 2, 1)


def _lear_rows(first: date, last: date) -> pl.DataFrame:
    """Hourly rows whose every input says where it comes from (n = days from FIRST_CODED)."""
    rows = period_rows(first, last).drop(TARGET)
    out = []
    for r in rows.iter_rows(named=True):
        n, h = (r["delivery_day"] - FIRST_CODED).days, r["hour"]
        out.append(
            {
                **r,
                "price_lag1": _price(n - 1, h),
                "price_lag2": _price(n - 2, h),
                "price_lag3": _price(n - 3, h),
                "price_lag7": _price(n - 7, h),
                "demand_fc": _demand(n, h),
                "demand_fc_lag1": _demand(n - 1, h),
                "demand_fc_lag7": _demand(n - 7, h),
                "wind_solar_fc": _wind(n, h) + _solar(n, h),
                "wind_fc_lag1": _wind(n - 1, h),
                "solar_fc_lag1": _solar(n - 1, h),
                "wind_solar_fc_lag7": _wind(n - 7, h) + _solar(n - 7, h),
                TARGET: _price(n, h),
            }
        )
    return pl.DataFrame(out, schema_overrides=rows.schema)


# T-114
def test_t114_lear_has_the_247_inputs_of_the_publication_from_the_right_days() -> None:
    rows = _lear_rows(date(2024, 3, 4), date(2024, 3, 10))
    matrix = lear.daily_matrix(rows, plan_has_forecasts=True)
    names = lear.input_names(True)
    assert len(names) == 247
    assert matrix.height == 7
    assert matrix.columns == ["delivery_day", *names, *[f"target_h{h:02d}" for h in range(24)]]
    for r in matrix.iter_rows(named=True):
        n = (r["delivery_day"] - FIRST_CODED).days
        expected: dict[str, float] = {}
        for h in range(24):
            for lag, k in (
                ("price_lag1", 1),
                ("price_lag2", 2),
                ("price_lag3", 3),
                ("price_lag7", 7),
            ):
                expected[f"{lag}_h{h:02d}"] = _price(n - k, h)
            for when, k in (("T", 0), ("T-1", 1), ("T-7", 7)):
                expected[f"demand_{when}_h{h:02d}"] = _demand(n - k, h)
                expected[f"wind_solar_{when}_h{h:02d}"] = _wind(n - k, h) + _solar(n - k, h)
            expected[f"target_h{h:02d}"] = _price(n, h)
        weekday = r["delivery_day"].isoweekday()
        for d in range(1, 8):
            expected[f"weekday_{d}"] = float(d == weekday)
        assert {k: r[k] for k in expected} == pytest.approx(expected, abs=1e-9)


# T-114
def test_t114_the_fallback_plan_has_199_inputs_without_the_forecasts_for_the_day() -> None:
    rows = _lear_rows(date(2024, 3, 4), date(2024, 3, 10))
    fallback = rows.with_columns(
        pl.lit(None, pl.Float64).alias("demand_fc"), pl.lit(None, pl.Float64).alias("wind_solar_fc")
    )
    names = lear.input_names(False)
    assert len(names) == 199
    assert not any(n.startswith(("demand_T_", "wind_solar_T_")) for n in names)
    matrix = lear.daily_matrix(fallback, plan_has_forecasts=False)
    official = lear.daily_matrix(rows, plan_has_forecasts=True)
    assert matrix.select(names).equals(official.select(names))


# T-114
def test_t114_the_invariant_scaler_undoes_itself_and_leaves_the_weekday_alone() -> None:
    rng = np.random.default_rng(114)
    data = rng.lognormal(3, 1, size=(300, 5)) - 10
    scaler = lear.InvariantScaler.fit(data)
    median = np.median(data, axis=0)
    mad = np.median(np.abs(data - median), axis=0) / 0.6745
    assert np.allclose(scaler.median, median)
    assert np.allclose(scaler.mad, mad)
    assert np.allclose(scaler.transform(data), np.arcsinh((data - median) / mad))
    assert np.allclose(scaler.inverse(scaler.transform(data)), data, atol=1e-9, rtol=0)
    with_days = np.hstack([data, np.eye(7)[np.arange(300) % 7]])
    scaled = lear._scale_inputs(lear.InvariantScaler.fit(data), with_days)
    assert (scaled[:, -7:] == with_days[:, -7:]).all()


# ---------------------------------------------------------------- T-115 a known model


def _known_matrix(n: int, seed: int) -> tuple[pl.DataFrame, list[str], np.ndarray]:
    """Days whose price of each hour is 10 + 0.8 x yesterday's price - 0.5 x the demand of
    the hour + noise of standard deviation 1; every other input is noise."""
    rng = np.random.default_rng(seed)
    inputs = lear.input_names(True)
    x = rng.normal(50, 10, size=(n, len(inputs)))
    x[:, -7:] = np.eye(7)[np.arange(n) % 7]
    y = np.zeros((n, 24))
    for h in range(24):
        a, b = inputs.index(f"price_lag1_h{h:02d}"), inputs.index(f"demand_T_h{h:02d}")
        y[:, h] = 10 + 0.8 * x[:, a] - 0.5 * x[:, b] + rng.normal(0, 1, size=n)
    matrix = pl.DataFrame(
        {
            "delivery_day": [date(2022, 1, 1) + timedelta(days=i) for i in range(n)],
            **{c: x[:, i] for i, c in enumerate(inputs)},
            **{f"target_h{h:02d}": y[:, h] for h in range(24)},
        }
    )
    return matrix, inputs, y


# T-115
@pytest.mark.image
def test_t115_lear_recovers_a_sparse_model_it_was_given() -> None:
    matrix, inputs, y = _known_matrix(400, 115)
    fit = lear.fit_lear(matrix.head(300), inputs)
    assert fit is not None
    for h in range(24):
        chosen = set(np.flatnonzero(np.abs(fit.coefficients[h]) > 1e-9))
        true = {inputs.index(f"price_lag1_h{h:02d}"), inputs.index(f"demand_T_h{h:02d}")}
        assert true <= chosen, h
        assert len(chosen - true) <= 5, h  # of 245 inputs that are noise
    errors = np.abs(fit.predict(matrix.tail(100)) - y[300:])
    noise_mae = math.sqrt(2 / math.pi)  # MAE of the noise itself
    assert errors.mean() < 2 * noise_mae


# ---------------------------------------------------------------- T-116 the ensemble


@dataclass(frozen=True)
class _FakeFit:
    """Forecasts its window length at every hour; remembers the days it trained on."""

    days: tuple[date, ...]
    alphas: tuple[float, ...] = (0.0,) * 24

    def predict(self, matrix: pl.DataFrame) -> np.ndarray:
        return np.full((matrix.height, 24), float(len(self.days)))


# T-116
def test_t116_the_ensemble_is_the_mean_of_its_four_windows_each_on_its_own_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[_FakeFit] = []

    def fake_fit(matrix: pl.DataFrame, inputs: list[str]) -> _FakeFit:
        fit = _FakeFit(tuple(matrix.get_column("delivery_day").to_list()))
        calls.append(fit)
        return fit

    monkeypatch.setattr(lear, "fit_lear", fake_fit)
    recipe = next(r for r in lear.lear_recipes() if r.name == "lear_ensemble")
    assert recipe.windows == (56, 84, 1092, 1456)
    assert isinstance(recipe.window, Rolling)
    assert recipe.window.days == 1456 + 56
    first, last = date(2020, 1, 1), date(2024, 3, 1)
    data = model_data(first, last)
    decision = date(2024, 2, 29)
    train = training_rows(data, recipe, decision, "official")
    model = recipe.fit(train, None)
    # Four models on the last 56, 84, 1092 and 1456 days, then four more without the last
    # 56 days, for the errors of D-048.
    end = decision
    assert [(c.days[0], c.days[-1]) for c in calls[:4]] == [
        (end - timedelta(days=w - 1), end) for w in (56, 84, 1092, 1456)
    ]
    cut = end - timedelta(days=56)
    assert [(c.days[0], c.days[-1]) for c in calls[4:]] == [
        (cut - timedelta(days=w - 1), cut) for w in (56, 84, 1092, 1456)
    ]
    assert all(len(c.days) == len(set(c.days)) for c in calls)
    rows = prediction_rows(data, decision, "official")
    assert (model.predict(rows) == statistics.fmean([56, 84, 1092, 1456])).all()


# ---------------------------------------------------------------- T-118 LightGBM

GBM_TUNING = {"settings": gbm.AUDIT_SETTINGS, "trees": dict.fromkeys(COLUMNS, 150)}


def _gbm_rows(first: date, last: date, seed: int, plan: str = "official") -> pl.DataFrame:
    """Feature rows with a price whose noise is four times wider at weekends:
    50 + 10 x price_lag2 + noise x (1 + 3 x weekend)."""
    data = model_data(first, last, seed=seed)
    rows = data.features.filter(pl.col("plan") == plan)
    rng = np.random.default_rng(seed)
    weekend = (pl.col("delivery_day").dt.weekday() >= 6).cast(pl.Float64)
    rows = rows.with_columns(weekend=weekend)
    noise = pl.Series(rng.normal(0, 5, size=rows.height))
    return rows.with_columns(
        (50 + 10 * pl.col("price_lag2") + noise * (1 + 3 * pl.col("weekend"))).alias(TARGET)
    )


# T-118
@pytest.mark.image
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t118_seven_lightgbm_models_with_exactly_the_declared_features(plan: str) -> None:
    train = _gbm_rows(date(2024, 1, 1), date(2024, 3, 31), 118, plan)
    recipe = gbm.Gbm("lightgbm_t118", Expanding(date(2024, 1, 1)))
    model = recipe.fit(train, GBM_TUNING)
    declared = [c for c in feature_columns(plan) if c != "quarter"]
    assert model.inputs == declared
    assert len(model.boosters) == 7
    for booster, level in zip(model.boosters, QUANTILES, strict=True):
        assert booster.feature_name() == declared
        assert booster.params["objective"] == "quantile"
        assert booster.params["alpha"] == level
    assert TARGET not in declared
    assert not any("_pt" in c or "portugal" in c for c in declared)
    if plan == "fallback":
        assert not set(OFFICIAL_ONLY) & set(declared)
    else:
        assert set(OFFICIAL_ONLY) <= set(declared)
    again = recipe.fit(train, GBM_TUNING)
    rows = train.filter(pl.col("delivery_day") == date(2024, 3, 31))
    assert model.predict_quantiles(rows).equals(again.predict_quantiles(rows))
    assert model.predict(rows).equals(again.predict(rows))


# T-118
def test_t118_lightgbm_widens_its_ranges_where_the_noise_is_wider_and_covers_80() -> None:
    train = _gbm_rows(date(2023, 1, 1), date(2024, 6, 30), 1)
    fresh = _gbm_rows(date(2024, 7, 1), date(2024, 12, 31), 2)
    model = gbm.Gbm("lightgbm_t118", Expanding(date(2023, 1, 1))).fit(train, GBM_TUNING)
    levels = model.predict_quantiles(fresh)
    width = levels.get_column("q90") - levels.get_column("q10")
    weekend = fresh.get_column("weekend") == 1.0
    assert width.filter(weekend).mean() > 2.5 * width.filter(~weekend).mean()  # type: ignore[operator]
    actual = fresh.get_column(TARGET)
    inside = (actual >= levels.get_column("q10")) & (actual <= levels.get_column("q90"))
    assert 0.75 <= inside.mean() <= 0.85  # type: ignore[operator]
    point = model.predict(fresh)
    assert point.equals(levels.get_column("q50").alias("prediction"))


# ---------------------------------------------------------------- T-119 crossing levels


class _ConstantBooster:
    def __init__(self, values: list[float]) -> None:
        self.values = values

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.resize(np.array(self.values), x.shape[0])


# T-119
def test_t119_crossing_levels_are_put_in_order_and_counted() -> None:
    rows = _gbm_rows(date(2024, 3, 1), date(2024, 3, 1), 119)
    # Each booster forecasts, hour by hour, a value from a cycle of two: the even hours
    # are in order, the odd hours have q25 above q50.
    ordered = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]
    crossed = [10.0, 20.0, 45.0, 40.0, 50.0, 60.0, 70.0]
    boosters = tuple(_ConstantBooster([ordered[i], crossed[i]]) for i in range(7))
    inputs = [c for c in feature_columns("official") if c != "quarter"]
    model = gbm.GbmModel({}, boosters, inputs, QuarterProfile(None, 0))
    levels = model.predict_quantiles(rows)
    values = levels.select(COLUMNS).to_numpy()
    assert (np.diff(values, axis=1) >= 0).all()
    for i, r in enumerate(values):
        assert sorted(r) == sorted(ordered if i % 2 == 0 else crossed)
    assert levels.get_column(REORDERED).to_list() == [h % 2 == 1 for h in range(24)]
    checked = forecast_quantiles(model, rows)
    assert checked is not None
    scored = rows.select(
        "delivery_day", "resolution_min", "iberian_exception", "quarter_hour_market", TARGET
    ).with_columns(
        prediction=model.predict(rows),
        error=model.predict(rows) - pl.col(TARGET),
        **{c: checked.get_column(c) for c in [*COLUMNS, REORDERED]},
    )
    assert summary(scored)["overall"]["reordered_periods"] == 12  # type: ignore[index]


# ---------------------------------------------------------------- T-120 inner tuning


# T-120
def test_t120_twelve_candidates_drawn_with_a_fixed_seed_from_the_grid() -> None:
    drawn = gbm.candidates()
    assert len(drawn) == 12
    assert len({tuple(sorted(c.items())) for c in drawn}) == 12
    for settings in drawn:
        assert settings.keys() == gbm.GRID.keys()
        assert all(settings[k] in gbm.GRID[k] for k in settings)
    assert gbm.candidates() == drawn
    assert gbm.candidates(seed=1) != drawn


def _small_tuning(monkeypatch: pytest.MonkeyPatch, n: int = 3) -> list[tuple[int, int]]:
    """Fewer candidates and trees, for speed; returns the (train, check) sizes of every
    LightGBM training of the tuning."""
    few = gbm.candidates()[:n]
    monkeypatch.setattr(gbm, "candidates", lambda: few)
    monkeypatch.setattr(gbm, "MAX_TREES", 80)
    sizes: list[tuple[int, int]] = []
    real = lgb.train

    def spy(params: dict[str, Any], train_set: Any, **kwargs: Any) -> Any:
        booster = real(params, train_set, **kwargs)
        sizes.append((train_set.num_data(), kwargs["valid_sets"][0].num_data()))
        return booster

    monkeypatch.setattr(lgb, "train", spy)
    return sizes


# T-120
def test_t120_tuning_scores_on_the_last_56_days_unseen_with_early_stopping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sizes = _small_tuning(monkeypatch, n=2)
    train = _gbm_rows(date(2024, 1, 1), date(2024, 4, 30), 120)
    inputs = gbm.inputs_of(train)
    hourly = gbm.hourly_rows(train, inputs).drop_nulls(TARGET)
    result = gbm.tune(hourly, inputs, None)
    cut = hourly.get_column("delivery_day").max() - timedelta(days=56)  # type: ignore[operator]
    check = hourly.filter(pl.col("delivery_day") > cut)
    assert check.get_column("delivery_day").n_unique() == 56
    check_rows = check.height  # 56 x 24, minus the hour lost to the spring clock change
    assert check_rows == 56 * 24 - 1
    assert sizes == [(hourly.height - check_rows, check_rows)] * (2 * 7)
    assert result["inner_days"] == 56
    assert result["candidates"] == 2
    assert result["settings"] in gbm.candidates()
    assert set(result["trees"]) == set(COLUMNS)
    assert all(1 <= t <= 80 for t in result["trees"].values())
    # Pure noise: the extreme levels stop early, well before the 80 trees.
    noise = hourly.with_columns(
        pl.Series(TARGET, np.random.default_rng(0).normal(size=hourly.height))
    )
    stopped = gbm.tune(noise, inputs, None)
    assert min(stopped["trees"].values()) < 80
    # The 56 days decide the choice: changing only their prices changes its score.
    changed = hourly.with_columns(
        pl.when(pl.col("delivery_day") > cut).then(pl.col(TARGET) * 3).otherwise(pl.col(TARGET))
    )
    assert gbm.tune(changed, inputs, None)["inner_pinball"] != result["inner_pinball"]


@dataclass
class _TuneSpy:
    days: list[date]

    def __call__(
        self, hourly: pl.DataFrame, inputs: list[str], half_life: int | None
    ) -> dict[str, Any]:
        last: date = hourly.get_column("delivery_day").max()  # type: ignore[assignment]
        self.days.append(last)
        settings = gbm.candidates()[len(self.days) % 12]
        return {"settings": settings, "trees": dict.fromkeys(COLUMNS, 20), "inner_pinball": 1.0,
                "inner_days": 56, "candidates": 12}  # fmt: skip


# T-120
def test_t120_retuning_every_91_days_weekly_refits_reuse_it_and_resume_gives_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _TuneSpy([])
    monkeypatch.setattr(gbm, "tune", spy)
    recipe = gbm.Gbm("lightgbm_t120", Expanding(date(2023, 12, 1)))
    assert (recipe.refit_every, recipe.retune_every) == (7, 91)
    first, last = date(2024, 1, 1), date(2024, 4, 5)  # 96 days
    data = model_data(date(2023, 12, 1), last, seed=120)
    result = run(recipe, data, "official", first, last, tmp_path, commit="t120", audit_days=0)
    # Tuned on the decision days before delivery days 0 and 91 of the period, only there.
    assert spy.days == [first - timedelta(days=1), first + timedelta(days=90)]
    assert result.fits == math.ceil(96 / 7)
    stored = sorted(p.stem for p in (result.folder / "tuning").glob("*.json"))
    assert stored == [first.isoformat(), (first + timedelta(days=91)).isoformat()]
    choices = result.summary["tuning_choices"]
    assert [c["day"] for c in choices] == stored
    assert [c["settings"] for c in choices] == [gbm.candidates()[1], gbm.candidates()[2]]
    # A run that stopped after day 60 goes on with the stored tuning and gives the same.
    for path in (result.folder / "days").glob("*.parquet"):
        if path.stem > (first + timedelta(days=60)).isoformat():
            path.unlink()
    resumed = run(recipe, data, "official", first, last, tmp_path, commit="t120", audit_days=0)
    assert len(spy.days) == 2
    assert resumed.predictions.equals(result.predictions)
    assert json.loads((result.folder / "summary.json").read_text())["tuning_choices"] == choices


# ---------------------------------------------------------------- T-121 LEAR's quantiles


def _noisy_price(day: date, start: datetime) -> float:
    """A trend plus noise fixed by the period (made-up, T-14)."""
    local = start.astimezone(MADRID)
    rng = random.Random(day.toordinal() * 100 + local.hour * 4 + local.minute // 15)  # noqa: S311
    return 0.1 * (day - date(2023, 1, 1)).days + 10 * local.hour + rng.gauss(0.0, 5.0)


# T-121
def test_t121_lear_quantiles_are_its_forecast_plus_out_of_sample_errors() -> None:
    recipe = lear.Lear("lear_t121", (200,), Rolling(256))
    # Noisy prices: on a straight line the price lags are exact combinations of each other
    # and LARS warns that its regressors are degenerate (E-035).
    data = model_data(date(2023, 1, 1), date(2024, 1, 31), seed=121, target=_noisy_price)
    decision = date(2024, 1, 30)
    train = training_rows(data, recipe, decision, "official")
    model = recipe.fit(train, None)
    assert model.error_offsets is not None
    # By hand: a LEAR on the 200 days up to 56 days before the end forecasts the 56 after.
    inputs = lear.input_names(True)
    matrix = lear.daily_matrix(train, True)
    cut = decision - timedelta(days=56)
    held = lear.fit_lear(
        matrix.filter(pl.col("delivery_day").is_between(cut - timedelta(days=199), cut)), inputs
    )
    assert held is not None
    later = matrix.filter(pl.col("delivery_day") > cut)
    assert later.height == 56
    targets = later.select([f"target_h{h:02d}" for h in range(24)]).to_numpy()
    errors = targets - held.predict(later)
    for r in model.error_offsets.iter_rows(named=True):
        for q in QUANTILES:
            assert r[column(q)] == pytest.approx(np.quantile(errors[:, r["hour"]], q), abs=1e-9)
    rows = prediction_rows(data, decision, "official")
    point = model.predict(rows)
    levels = model.predict_quantiles(rows)
    offsets = {r["hour"]: r for r in model.error_offsets.iter_rows(named=True)}
    for i, hour in enumerate(rows.get_column("hour").to_list()):
        for c in COLUMNS:
            assert levels[c][i] == pytest.approx(point[i] + offsets[hour][c], abs=1e-9)
    # Changing only the prices of those 56 days changes the errors, not the held-out model.
    changed = train.with_columns(
        pl.when(pl.col("delivery_day") > cut).then(pl.col(TARGET) + 50 * pl.col("hour"))
        .otherwise(pl.col(TARGET))
    )  # fmt: skip
    matrix2 = lear.daily_matrix(changed, True)
    held2 = lear.fit_lear(
        matrix2.filter(pl.col("delivery_day").is_between(cut - timedelta(days=199), cut)), inputs
    )
    assert held2 is not None
    assert np.array_equal(held2.coefficients, held.coefficients)
    offsets2 = recipe.fit(changed, None).error_offsets
    assert offsets2 is not None
    assert not offsets2.equals(model.error_offsets)


# ---------------------------------------------------------------- T-122 Diebold-Mariano


def _losses(values: list[float], first: date = date(2025, 1, 1)) -> pl.DataFrame:
    return pl.DataFrame(
        {"delivery_day": [first + timedelta(days=i) for i in range(len(values))], "loss": values}
    )


# T-122
def test_t122_diebold_mariano_matches_a_hand_example_with_the_small_sample_correction() -> None:
    candidate = [10.0, 12.0, 9.0, 11.0, 8.0, 10.0]
    reference = [12.0, 13.0, 9.5, 13.0, 9.0, 11.5]
    # By hand: d = -2, -1, -0.5, -2, -1, -1.5; mean -1.333...; variance with divisor 6 is
    # (0.4444 + 0.1111 + 0.6944 + 0.4444 + 0.1111 + 0.0278) / 6 = 0.30556.
    d = [c - r for c, r in zip(candidate, reference, strict=True)]
    mean = sum(d) / 6
    variance = sum((x - mean) ** 2 for x in d) / 6
    assert mean == pytest.approx(-4 / 3)
    assert variance == pytest.approx(0.305556, abs=1e-6)
    dm = mean / math.sqrt(variance / 6)
    hln = dm * math.sqrt((6 + 1 - 2 + 0) / 6)
    result = compare.diebold_mariano(_losses(candidate), _losses(reference))
    assert result.days == 6
    assert result.mean_difference == pytest.approx(mean, abs=1e-12)
    assert result.statistic == pytest.approx(hln, abs=1e-12)
    assert result.statistic == pytest.approx(-5.3936, abs=1e-4)
    assert result.p_value == pytest.approx(stats.t.cdf(hln, df=5), abs=1e-12)
    assert result.better


# T-122
def test_t122_equal_forecasts_show_no_difference_and_a_clear_winner_is_significant() -> None:
    rng = random.Random(122)  # noqa: S311 (made-up data)
    same = [rng.uniform(5, 30) for _ in range(365)]
    tie = compare.diebold_mariano(_losses(same), _losses(same))
    assert (tie.statistic, tie.p_value, tie.better) == (0.0, 0.5, False)
    worse = [x + rng.uniform(0, 3) for x in same]
    assert compare.diebold_mariano(_losses(same), _losses(worse)).p_value < 1e-6
    assert not compare.diebold_mariano(_losses(worse), _losses(same)).better
    noisy = [x + rng.gauss(0, 5) for x in same]
    assert not compare.diebold_mariano(_losses(noisy), _losses(same)).better


# T-122
def test_t122_the_loss_of_a_day_is_one_number_weighted_by_minutes() -> None:
    day = date(2025, 11, 5)
    rows = period_rows(day, day + timedelta(days=1), lambda d, s: 50.0)
    forecasts = rows.with_columns(
        prediction=pl.when(pl.col("delivery_day") == day)
        .then(pl.col(TARGET) + pl.col("quarter").cast(pl.Float64))
        .otherwise(pl.col(TARGET) - 2.0),
        **{column(q): pl.col(TARGET) for q in QUANTILES},
    )
    mae = compare.daily_loss(forecasts, "mae")
    assert mae.height == 2
    assert mae.get_column("loss").to_list() == pytest.approx([1.5, 2.0])
    assert compare.daily_loss(forecasts, "pinball").get_column("loss").to_list() == [0.0, 0.0]


# T-122
def test_t122_the_compare_command_tests_the_newest_runs_of_two_recipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.unit.backtest_samples import synthetic

    first, last = date(2024, 3, 1), date(2024, 3, 30)
    data = synthetic(first - timedelta(days=10), last)
    root = tmp_path / "backtests"
    good = run(Constant(2950.0, "close"), data, "official", first, last, root, commit="a")
    run(Constant(0.0, "far"), data, "official", first, last, root, commit="a")
    assert compare.latest_run(root, "close", "official", "custom") == good.folder
    result = compare.compare_runs(
        compare.latest_run(root, "close", "official", "custom"),
        compare.latest_run(root, "far", "official", "custom"),
    )
    assert result.days == 30
    assert result.better
    with pytest.raises(compare.CompareError, match="no finished run"):
        compare.latest_run(root, "missing", "official", "custom")
    monkeypatch.setattr(cli, "RECIPES", {"close": Constant(), "far": Constant()})
    monkeypatch.setattr(cli, "PERIODS", {"custom": None})
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    code = cli.main(
        ["compare", "--recipe", "close", "--against", "far", "--period", "custom",
         "--plan", "official", "--loss", "mae", "--loss", "pinball"]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 0
    assert "mae:" in out
    assert "better at 5%" in out
    assert "pinball: skipped" in out
