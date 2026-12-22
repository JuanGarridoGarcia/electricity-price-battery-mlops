"""Tests of step 3.5: the conformal recalibration (T-143 to T-147, D-054) and the scenarios
of whole days (T-148 to T-152, D-055). Made-up data only (T-14)."""

import dataclasses
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery.backtest import calibrate, calibration_run, engine, scenarios
from electricity_battery.backtest.calibration_run import (
    CORRELATION_GAP,
    correlation_check,
    source_days,
)
from electricity_battery.backtest.engine import BacktestData, poison_future
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, REORDERED, check
from electricity_battery.ingest.timeutil import days
from tests.unit.calibration_samples import day_frame, fake_run, gaussian

PAIRS = {50: ("q25", "q75"), 80: ("q10", "q90"), 90: ("q05", "q95")}


def _calibrate_all(
    folder: Path, data: BacktestData, first: date, last: date, window: int = 56, draw: bool = False
) -> tuple[calibration_run.Calibrator, dict[date, pl.DataFrame], list[dict[str, object]]]:
    span = list(days(first, last))
    worker = engine.calibrator(
        source_days(folder, span), data, "official", window, draw_scenarios=draw
    )
    out, records = {}, []
    for day in span:
        frame, record, _, _ = worker.day(day)
        out[day] = frame
        records.append(record)
    return worker, out, records


def _held(frames: list[pl.DataFrame], data: BacktestData) -> dict[int, float]:
    """The share of the time each central interval held the actual price, in %."""
    joined = pl.concat(frames).join(data.final_labels(), on="delivery_start")
    weight = joined.get_column("resolution_min").cast(pl.Float64)
    out = {}
    for size, (low, high) in PAIRS.items():
        inside = (
            (joined.get_column("target_price") >= joined.get_column(low))
            & (joined.get_column("target_price") <= joined.get_column(high))
        ).cast(pl.Float64)
        out[size] = 100 * float((inside * weight).sum()) / float(weight.sum())
    return out


# ---------------------------------------------------------------- T-143 synthetic coverage


# T-143
@pytest.mark.parametrize("sigma_true", [2.0, 0.5, 1.0])
def test_t143_calibration_brings_the_coverage_to_its_nominal_size(
    tmp_path: Path, sigma_true: float
) -> None:
    first, last = date(2023, 1, 1), date(2024, 2, 4)  # 400 days
    data, _ = gaussian(first, last, sigma_true, seed=143)
    folder = fake_run(tmp_path, data, first, last, 1.0)
    _, frames, records = _calibrate_all(folder, data, first, last)
    calibrated = [frames[r["delivery_day"]] for r in records if r["calibrated"]]  # type: ignore[index]
    assert len(calibrated) == 400 - calibrate.MIN_DAYS
    held = _held(calibrated, data)
    for size, share in held.items():
        assert abs(share - size) <= 2.0, (sigma_true, held)
    if sigma_true == 1.0:  # honest ranges: the amounts stay near zero
        amounts = [abs(float(r["amount_q10_q90"])) for r in records if r["calibrated"]]  # type: ignore[arg-type]
        assert np.mean(amounts) < 0.15


def test_t143_calibration_follows_a_change_of_regime(tmp_path: Path) -> None:
    first, last = date(2023, 1, 1), date(2024, 2, 4)
    change = first + timedelta(days=200)
    data, _ = gaussian(first, last, lambda d: 1.0 if d < change else 2.0, seed=1431)
    folder = fake_run(tmp_path, data, first, last, 1.0)
    _, frames, _ = _calibrate_all(folder, data, first, last)
    after = [frames[d] for d in days(change + timedelta(days=60), last)]
    held = _held(after, data)
    for size, share in held.items():
        assert abs(share - size) <= 2.0, held


# ---------------------------------------------------------------- T-144 by hand


# T-144
def test_t144_the_amount_is_the_conformal_quantile_of_the_scores() -> None:
    values = np.array([5.0, -1.0, 2.0, 0.0])
    ones = np.ones(4)
    # level * (n + 1): 2.5 -> third score; 4 -> fourth; 4.5 > 4 -> the largest
    assert calibrate.adjustment(values, ones, 0.5) == 2.0
    assert calibrate.adjustment(values, ones, 0.8) == 5.0
    assert calibrate.adjustment(values, ones, 0.9) == 5.0
    # every price well inside: the amount is negative and narrows
    assert calibrate.adjustment(np.array([-3.0, -2.0, -1.0]), np.ones(3), 0.5) == -2.0
    with pytest.raises(calibrate.CalibrationError):
        calibrate.adjustment(np.array([]), np.array([]), 0.8)


def test_t144_a_day_is_calibrated_by_hand_and_its_median_is_untouched() -> None:
    day = date(2024, 3, 10)
    past = pl.concat([day_frame(day - timedelta(days=k), 1.0) for k in (1, 2, 3)]).with_columns(
        known_price=pl.col("q50")
    )
    # one price per day far above its P95 (by 10, 20 and 30): the rest sit on the median
    first_periods = past.group_by("delivery_day").agg(pl.col("delivery_start").min())
    above = pl.col("delivery_start").is_in(first_periods.get_column("delivery_start").implode())
    offset = (day - pl.col("delivery_day")).dt.total_days().cast(pl.Float64) * 10
    past = past.with_columns(
        known_price=pl.when(above).then(pl.col("q95") + offset).otherwise(pl.col("known_price"))
    )
    forecast = day_frame(day, 1.0)
    out, record = calibrate.calibrate_day(day, forecast, past, window=56, min_days=3)
    assert record["calibrated"] is True
    for pair, (low, high) in zip(
        calibrate.PAIRS, (("q05", "q95"), ("q10", "q90"), ("q25", "q75")), strict=True
    ):
        scores = (
            past.select(
                pl.max_horizontal(
                    pl.col(low) - pl.col("known_price"), pl.col("known_price") - pl.col(high)
                )
            )
            .to_series()
            .to_numpy()
        )
        n = scores.size
        k = int(np.ceil((n + 1) * (pair[1] - pair[0])))
        expected = np.sort(scores)[min(k, n) - 1]
        amount = record[f"amount_{low}_{high}"]
        assert amount == pytest.approx(expected)
        assert np.allclose(out.get_column(low), forecast.get_column(low) - expected)
        assert np.allclose(out.get_column(high), forecast.get_column(high) + expected)
    assert out.get_column("q50").equals(forecast.get_column("q50"))
    assert out.get_column("prediction").equals(forecast.get_column("prediction"))


# ---------------------------------------------------------------- T-145 no leak, window


# T-145
def test_t145_the_future_does_not_change_a_day(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 3, 31)
    data, _ = gaussian(first, last, 2.0, seed=145)
    folder = fake_run(tmp_path, data, first, last, 1.0)
    span = list(days(first, last))
    target = date(2024, 3, 1)
    clean = engine.calibrator(source_days(folder, span), data, "official", 56)
    poisoned = poison_future(data, target - timedelta(days=1), seed=1450)
    source = source_days(folder, span)
    for later in days(target + timedelta(days=1), last):  # later forecasts changed too
        source[later] = source[later].with_columns(pl.col(c) * 7 + 3 for c in COLUMNS)
    dirty = engine.calibrator(source, poisoned, "official", 56)
    for day in days(first, target - timedelta(days=1)):
        clean.day(day)
        dirty.day(day)
    a, b = clean.day(target), dirty.day(target)
    assert a[0].equals(b[0])
    assert a[1] == b[1]
    assert a[2] is not None
    assert b[2] is not None
    assert a[2].equals(b[2])


def test_t145_the_window_counts_calendar_days_and_the_first_days_are_not_calibrated(
    tmp_path: Path,
) -> None:
    first, last = date(2024, 1, 1), date(2024, 3, 31)
    data, _ = gaussian(first, last, 2.0, seed=1451)
    holes = {date(2024, 2, 1), date(2024, 2, 2)}
    frames = {d: day_frame(d, 1.0).with_columns(pl.lit(None, pl.Float64).alias(c) for c in COLUMNS)
              for d in holes}  # fmt: skip
    folder = fake_run(tmp_path, data, first, last, 1.0, frames=frames)
    _, out, records = _calibrate_all(folder, data, first, last)
    by_day = {r["delivery_day"]: r for r in records}
    for k, day in enumerate(days(first, date(2024, 1, 28))):
        assert by_day[day]["calibrated"] is False
        assert by_day[day]["days_in_window"] == k
        assert out[day].select(COLUMNS).equals(day_frame(day, 1.0).select(COLUMNS))
    assert by_day[date(2024, 1, 29)]["calibrated"] is True
    # 56 calendar days before 2024-03-10 hold the two days without forecasts: 54 are used
    assert by_day[date(2024, 3, 10)]["days_in_window"] == 54
    assert by_day[date(2024, 3, 31)]["days_in_window"] == 56
    for day in holes:  # a day without forecasts stays without them
        assert by_day[day]["calibrated"] is False
        assert out[day].get_column("q10").is_null().all()


# ---------------------------------------------------------------- T-146 order and quarters


# T-146
def test_t146_levels_never_cross_and_a_reorder_is_marked() -> None:
    day = date(2024, 5, 5)
    forecast = day_frame(day, 1.0)
    # a large narrowing of the 25-75 interval puts the P25 above the median
    out = calibrate.apply(forecast, {(0.05, 0.95): 0.0, (0.10, 0.90): 0.0, (0.25, 0.75): -2.0})
    assert check(out) is None
    assert out.get_column(REORDERED).all()
    values = out.select(COLUMNS).to_numpy()
    assert np.all(np.diff(values, axis=1) >= 0)
    untouched = calibrate.apply(forecast, dict.fromkeys(calibrate.PAIRS, 0.5))
    assert not untouched.get_column(REORDERED).any()


def test_t146_every_past_day_weighs_the_same_whatever_its_periods() -> None:
    # an hourly day of scores 0 (24 periods) and a quarter-hour day of scores 10 (96):
    # by hours the window holds 48 hours; 0.3 * 49 = 14.7 hours -> 0. Counting rows instead
    # (120), 0.3 * 121 = 36.3 rows would reach the quarter-hour day and give 10.
    values = np.concatenate([np.zeros(24), np.full(96, 10.0)])
    weights = np.concatenate([np.ones(24), np.full(96, 0.25)])
    assert calibrate.adjustment(values, weights, 0.3) == 0.0
    assert calibrate.adjustment(values, weights, 0.5) == 10.0  # 24.5 hours: past the first day
    assert calibrate.adjustment(values, np.ones(120), 0.3) == 10.0


@pytest.mark.parametrize(("first", "last", "special", "count"), [
    (date(2024, 2, 1), date(2024, 4, 5), date(2024, 3, 31), 23),
    (date(2024, 9, 1), date(2024, 11, 5), date(2024, 10, 27), 25),
    (date(2025, 8, 20), date(2025, 10, 28), date(2025, 10, 26), 100),
])  # fmt: skip
def test_t146_clock_change_and_quarter_hour_days_are_calibrated(
    tmp_path: Path, first: date, last: date, special: date, count: int
) -> None:
    data, _ = gaussian(first, last, 2.0, seed=1460)
    folder = fake_run(tmp_path, data, first, last, 1.0)
    _, out, _records = _calibrate_all(folder, data, first, last, draw=True)
    frame = out[special]
    assert frame.height == count
    assert frame.get_column(calibrate.CALIBRATED).all()
    assert frame.select(COLUMNS).null_count().sum_horizontal().item() == 0
    assert check(frame) is None


# ---------------------------------------------------------------- T-147 the folder


# T-147
def test_t147_a_calibrated_run_is_a_folder_of_its_own(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 3, 10)
    data, _ = gaussian(first, last, 2.0, seed=147)
    source = fake_run(tmp_path / "runs", data, first, last, 1.0)
    result = engine.run_calibration(source, data, tmp_path / "out", 56, audit_days=2)
    assert result.folder.name.startswith("fake_calibrated_w56-official-custom-")
    spec = json.loads((result.folder / "spec.json").read_text())
    assert spec["params"]["source"] == source.name
    assert spec["params"]["window_days"] == 56
    assert spec["data_version"] == data.version
    assert spec["params"]["method"] == calibrate.METHOD
    adjustments = pl.read_parquet(result.folder / "adjustments.parquet")
    assert adjustments.height == (last - first).days + 1
    assert adjustments.filter(~pl.col("calibrated")).height == calibrate.MIN_DAYS
    summary = result.summary
    assert summary["calibration"]["days_not_calibrated"] == calibrate.MIN_DAYS
    assert summary["leak_audit"]["result"] == "passed"
    assert summary["calibrated_days"]["overall"]["days"] == (last - first).days + 1 - 28
    again = engine.run_calibration(source, data, tmp_path / "again", 56, audit_days=2)
    assert again.run_id == result.run_id
    for day in days(first, last):
        name = f"days/{day.isoformat()}.parquet"
        assert pl.read_parquet(result.folder / name).equals(pl.read_parquet(again.folder / name))


def test_t147_runs_that_cannot_be_calibrated_are_refused(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 2, 20)
    data, _ = gaussian(first, last, 2.0, seed=1471)
    point = fake_run(tmp_path / "a", data, first, last, quantiles=False)
    with pytest.raises(calibrate.CalibrationError, match="no quantile"):
        engine.run_calibration(point, data, tmp_path / "out", 56)
    unaudited = fake_run(tmp_path / "b", data, first, last, audit="failed")
    with pytest.raises(calibrate.CalibrationError, match="audit"):
        engine.run_calibration(unaudited, data, tmp_path / "out", 56)
    other = fake_run(tmp_path / "c", data, first, last)
    newer = dataclasses.replace(data, version="data-test-11111111")
    with pytest.raises(calibrate.CalibrationError, match="data"):
        engine.run_calibration(other, newer, tmp_path / "out", 56)
    with pytest.raises(calibrate.CalibrationError, match="shorter"):
        engine.run_calibration(other, data, tmp_path / "out", 20)
    test_first, test_last = date(2025, 12, 1), date(2026, 1, 31)
    test_data, _ = gaussian(test_first, test_last, 2.0, seed=1472)
    locked = fake_run(tmp_path / "d", test_data, test_first, test_last)
    with pytest.raises(LockedPeriodError):
        engine.run_calibration(locked, test_data, tmp_path / "out", 56)


def test_t147_a_combination_is_calibrated_after_combining(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 2, 25)
    data, _ = gaussian(first, last, 2.0, seed=1473)
    a = fake_run(tmp_path / "a", data, first, last, 0.5, recipe="member_a")
    b = fake_run(tmp_path / "b", data, first, last, 1.5, recipe="member_b")
    combined = engine.run_combination("combination_classics", [a, b], data, tmp_path / "c")
    mean = fake_run(tmp_path / "m", data, first, last, 1.0, recipe="by_hand")
    from_combination = engine.run_calibration(
        combined.folder, data, tmp_path / "out", 56, audit_days=1
    )
    from_mean = engine.run_calibration(mean, data, tmp_path / "out2", 56, audit_days=1)
    assert from_combination.folder.name.startswith("combination_classics_calibrated_w56-")
    for day in days(first, last):
        name = f"days/{day.isoformat()}.parquet"
        left = pl.read_parquet(from_combination.folder / name).select(COLUMNS).to_numpy()
        right = pl.read_parquet(from_mean.folder / name).select(COLUMNS).to_numpy()
        assert np.allclose(left, right, atol=1e-9)


# ---------------------------------------------------------------- T-148 PIT by hand


# T-148
def test_t148_pit_and_its_inverse_by_hand() -> None:
    q = np.array([[10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]])
    # inside: linear between levels; the tails reach 1.5 gaps (15) at 0 and 1
    cases = {35.0: 0.375, 20.0: 0.10, 10.0: 0.05, 2.5: 0.025, -5.0: 0.0, 77.5: 0.975, 85.0: 1.0}
    for price, u in cases.items():
        assert scenarios.pit(q, np.array([price]))[0] == pytest.approx(u)
        assert scenarios.inverse(q, np.array([[u]]))[0, 0] == pytest.approx(price)
    # beyond the ends a price gets 0 or 1, and a scenario never goes past them
    assert scenarios.pit(q, np.array([-50.0]))[0] == 0.0
    assert scenarios.pit(q, np.array([500.0]))[0] == 1.0
    assert scenarios.inverse(q, np.array([[0.0, 1.0]]).T.reshape(2, 1)).ravel().tolist() == [
        -5.0,
        85.0,
    ]


def test_t148_a_day_s_pit_on_its_own_quantiles_gives_back_its_prices() -> None:
    rng = np.random.default_rng(148)
    q = np.sort(rng.normal(60, 25, size=(96, 7)), axis=1)
    y = rng.normal(60, 30, size=96)
    u = scenarios.pit(q, y)
    back = scenarios.inverse(q, u[None, :])[0]
    _probs, prices = scenarios.curve(q)
    inside = (y >= prices[:, 0]) & (y <= prices[:, -1])
    assert 60 < inside.sum() < 96  # both cases are exercised
    assert np.allclose(back[inside], y[inside])
    assert np.all((back[~inside] == prices[~inside, 0]) | (back[~inside] == prices[~inside, -1]))


# ---------------------------------------------------------------- T-149 shapes and matching


def _clock(day: date) -> np.ndarray:
    from tests.unit.backtest_samples import periods

    starts = pl.Series(periods(day), dtype=pl.Datetime("us", "UTC"))
    minutes = (starts.diff().shift(-1).dt.total_minutes()).fill_null(
        int((starts[-1] - starts[-2]).total_seconds() // 60)
    )
    return scenarios.clock(starts, minutes)


# T-149
def test_t149_days_are_matched_by_local_clock_time() -> None:
    hourly, quarters = _clock(date(2025, 9, 20)), _clock(date(2025, 10, 20))
    u = np.linspace(0.01, 0.99, 24)
    carried = scenarios.align(u, hourly, quarters)
    assert carried.shape == (96,)
    assert np.allclose(carried, np.repeat(u, 4))  # the four quarters share their hour's value
    back = scenarios.align(
        np.repeat(u, 4) + np.tile([0, 0.001, 0.002, 0.003], 24), quarters, hourly
    )
    assert np.allclose(back, u + 0.0015)  # an hour takes the mean of its quarters
    spring, normal = _clock(date(2024, 3, 31)), _clock(date(2024, 3, 30))
    v = np.arange(23) / 100
    to_normal = scenarios.align(v, spring, normal)
    assert to_normal[2] == v[1]  # the missing 02:00 takes the value of 01:00
    assert np.allclose(np.delete(to_normal, 2), v)
    autumn = _clock(date(2024, 10, 27))
    w = np.arange(25) / 100
    assert np.allclose(scenarios.align(w, autumn, autumn), w)  # each 02:00 with its own
    to_autumn = scenarios.align(np.arange(24) / 100, normal, autumn)
    assert to_autumn[2] == to_autumn[3] == 0.02  # the second 02:00 repeats the first
    assert scenarios.align(w, autumn, normal)[2] == 0.02  # a normal day takes the first


@pytest.mark.parametrize(("first", "last", "checks"), [
    (date(2025, 8, 20), date(2025, 10, 28), {date(2025, 10, 26): 100, date(2025, 10, 27): 96}),
    (date(2026, 1, 25), date(2026, 3, 30), {date(2026, 3, 29): 92}),
    (date(2024, 2, 1), date(2024, 4, 1), {date(2024, 3, 31): 23, date(2024, 4, 1): 24}),
])  # fmt: skip
def test_t149_every_day_gets_100_whole_scenarios(
    tmp_path: Path, first: date, last: date, checks: dict[date, int]
) -> None:
    data, _ = gaussian(first, last, 2.0, rho=0.8, seed=149)
    folder = fake_run(tmp_path, data, first, last, 1.0)
    span = list(days(first, last))
    worker = engine.calibrator(source_days(folder, span), data, "official", 56)
    results = {d: worker.day(d) for d in span}
    for day, count in checks.items():
        draws = results[day][2]
        assert draws is not None
        assert draws.height == scenarios.N_SCENARIOS * count
        assert draws.null_count().sum_horizontal().item() == 0
        per = draws.group_by("scenario").agg(pl.len(), pl.col("source_day").n_unique())
        assert per.get_column("len").to_list() == [count] * scenarios.N_SCENARIOS
        assert per.get_column("source_day").to_list() == [1] * scenarios.N_SCENARIOS
        sources = draws.get_column("source_day").to_list()
        assert min(sources) >= day - timedelta(days=56)
        assert max(sources) < day


# ---------------------------------------------------------------- T-150 reproducible


# T-150
def test_t150_scenarios_are_reproducible_and_start_on_day_29(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 3, 5)
    data, _ = gaussian(first, last, 2.0, rho=0.8, seed=150)
    source = fake_run(tmp_path / "runs", data, first, last, 1.0)
    result = engine.run_calibration(source, data, tmp_path / "out", 56, audit_days=1)
    files = sorted((result.folder / "scenarios").glob("*.parquet"))
    assert files[0].stem == (first + timedelta(days=calibrate.MIN_DAYS)).isoformat()
    assert len(files) == (last - first).days + 1 - calibrate.MIN_DAYS
    # one day again, alone, from the saved calibrated days before it
    day = date(2024, 2, 20)
    span = list(days(first, last))
    worker = engine.calibrator(source_days(source, span), data, "official", 56)
    worker.calibrated = {
        d: pl.read_parquet(result.folder / "days" / f"{d.isoformat()}.parquet")
        for d in span if d < day
    }  # fmt: skip
    _, _, draws, _ = worker.day(day)
    assert draws is not None
    assert draws.equals(pl.read_parquet(result.folder / "scenarios" / f"{day.isoformat()}.parquet"))
    # another seed draws other days
    q = worker.calibrated[day].select(COLUMNS).to_numpy()
    pool = [np.linspace(0.02, 0.98, len(q)) * (k + 1) / 40 for k in range(40)]
    a, picks_a = scenarios.draw(day, q, pool)
    b, picks_b = scenarios.draw(day, q, pool)
    _c, picks_c = scenarios.draw(day, q, pool, seed=scenarios.SEED + 1)
    assert np.array_equal(a, b)
    assert np.array_equal(picks_a, picks_b)
    assert not np.array_equal(picks_a, picks_c)
    assert result.summary["leak_audit"]["result"] == "passed"


# ---------------------------------------------------------------- T-151 synthetic correlation


# T-151
def test_t151_scenarios_keep_the_correlation_and_the_levels(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 5, 31)
    data, _ = gaussian(first, last, 1.0, rho=0.9, seed=151)
    folder = fake_run(tmp_path, data, first, last, 1.0)  # honest quantiles
    span = list(days(first, last))
    worker = engine.calibrator(source_days(folder, span), data, "official", 56)
    deviations: list[np.ndarray] = []
    below: dict[float, list[float]] = {q: [] for q in QUANTILES}
    for day in span:
        frame, _, draws, _ = worker.day(day)
        if draws is None or frame.height != 24:
            continue
        values = draws.sort("scenario", "delivery_start").get_column("price").to_numpy()
        values = values.reshape(scenarios.N_SCENARIOS, 24)
        centre = frame.get_column("q50").to_numpy()
        deviations.append(values - centre)
        for q, c in zip(QUANTILES, COLUMNS, strict=True):
            below[q].append(np.mean(values < frame.get_column(c).to_numpy()[None, :]))
    stacked = np.concatenate(deviations)
    corr = np.corrcoef(stacked.T)
    consecutive = np.mean([corr[h, h + 1] for h in range(23)])
    assert consecutive == pytest.approx(0.9, abs=0.05)
    for q, shares in below.items():
        assert np.mean(shares) == pytest.approx(q, abs=0.03), q


# ---------------------------------------------------------------- T-152 scores by hand


# T-152
def test_t152_energy_and_variogram_scores_by_hand() -> None:
    s = np.array([[1.0, 2.0], [3.0, 4.0]])
    y = np.array([1.0, 2.0])
    # distances to y: 0 and sqrt(8); between scenarios (4 pairs): 0, sqrt(8), sqrt(8), 0
    assert scenarios.energy_score(s, y) == pytest.approx(np.sqrt(8) / 2 - 0.5 * np.sqrt(8) / 2)
    assert scenarios.variogram_score(s, y) == pytest.approx(0.0)  # same steps of 1
    assert scenarios.variogram_score(s, np.array([0.0, 4.0])) == pytest.approx((2.0 - 1.0) ** 2)
    exact = np.tile(y, (5, 1))
    assert scenarios.energy_score(exact, y) == 0.0
    assert scenarios.variogram_score(exact, y) == 0.0


# T-154
def test_t154_the_correlation_check_tells_good_scenarios_from_bad(tmp_path: Path) -> None:
    first, last = date(2024, 1, 1), date(2024, 5, 31)
    data, _ = gaussian(first, last, 1.0, rho=0.8, seed=1520)
    source = fake_run(tmp_path / "runs", data, first, last, 1.0)
    result = engine.run_calibration(source, data, tmp_path / "out", 56, audit_days=1)
    gaps = correlation_check(result.folder)
    assert gaps["empirical_copula"]["mean_gap"] <= CORRELATION_GAP
    assert gaps["empirical_copula"]["consecutive_gap"] <= CORRELATION_GAP
    for bad in ("independent", "comonotone"):
        assert max(gaps[bad]["mean_gap"], gaps[bad]["consecutive_gap"]) > CORRELATION_GAP
    assert set(result.summary["scenarios"]) == set(scenarios.METHODS)
