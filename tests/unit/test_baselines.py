"""Tests of the baselines, quantile forecasts and tracking of step 3.2 (D-042, D-043):
T-103 to T-110. Made-up data only (T-14)."""

import json
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from mlflow.tracking import MlflowClient

from electricity_battery import cli
from electricity_battery.backtest import probabilistic, tracking
from electricity_battery.backtest.engine import BacktestError, RunResult, run
from electricity_battery.backtest.metrics import summary
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.backtest.probabilistic import COLUMNS, INTERVALS, QUANTILES, column
from electricity_battery.backtest.recipes import (
    RECIPES,
    NaiveDaily,
    NaiveMixed,
    NaiveQuantiles,
    NaiveWeekly,
    Recipe,
)
from electricity_battery.features.labels import TARGET
from electricity_battery.ingest.timeutil import MADRID
from tests.unit.backtest_samples import FROM_2019, synthetic


def _run(recipe: Recipe, first: date, last: date, folder: Path, **data_args: Any) -> RunResult:
    data = synthetic(first - timedelta(days=70), last, **data_args)
    return run(recipe, data, "official", first, last, folder, commit="abc")


def _hand_quantile(values: list[float], level: float) -> float:
    """Linear interpolation between the two nearest ordered values (numpy's default)."""
    ordered = sorted(values)
    at = (len(ordered) - 1) * level
    low = math.floor(at)
    if low + 1 >= len(ordered):
        return ordered[low]
    return ordered[low] + (at - low) * (ordered[low + 1] - ordered[low])


# ---------------------------------------------------------------- T-103 weekly and mixed


# T-103
def test_t103_the_weekly_naive_is_last_weeks_price_of_the_same_period(tmp_path: Path) -> None:
    result = _run(NaiveWeekly(), date(2024, 3, 4), date(2024, 3, 17), tmp_path)
    p = result.predictions
    assert p.get_column("delivery_day").dt.weekday().unique().sort().to_list() == list(range(1, 8))
    # Coded prices: one week earlier is 700 below, at every period.
    assert (p.get_column("error") == -700.0).all()


# T-103
def test_t103_the_mixed_naive_uses_last_week_on_mondays_and_weekends_only(
    tmp_path: Path,
) -> None:
    result = _run(NaiveMixed(), date(2024, 3, 4), date(2024, 3, 17), tmp_path)
    p = result.predictions.with_columns(weekday=pl.col("delivery_day").dt.weekday())
    assert p.get_column("weekday").unique().sort().to_list() == list(range(1, 8))
    weekly = p.filter(pl.col("weekday").is_in([1, 6, 7]))
    daily = p.filter(~pl.col("weekday").is_in([1, 6, 7]))
    assert weekly.get_column("delivery_day").n_unique() == 6  # two weeks: Mon, Sat, Sun
    assert (weekly.get_column("error") == -700.0).all()
    assert daily.get_column("delivery_day").n_unique() == 8
    assert (daily.get_column("error") == -100.0).all()


# ---------------------------------------------------------------- T-104 probabilistic naive

FIRST = date(2024, 1, 1)


def _noisy(day: date, start: datetime) -> float:
    """A price with no pattern, fixed by the day and the hour."""
    hour = start.astimezone(MADRID).hour
    return ((day.toordinal() * 7919 + hour * 104729) % 1000) / 10.0


# T-104
def test_t104_the_quantiles_are_those_of_the_last_56_days_of_errors_at_that_hour(
    tmp_path: Path,
) -> None:
    # Summer time all along (the made-up lags shift by 24 h of UTC, as the clock is steady).
    data = synthetic(date(2024, 4, 5), date(2024, 7, 3), target=_noisy)
    first, last = date(2024, 7, 1), date(2024, 7, 3)
    result = run(NaiveQuantiles(), data, "official", first, last, tmp_path, commit="abc")
    assert result.summary["leak_audit"]["result"] == "passed"
    p = result.predictions
    checked = 0
    for row in p.iter_rows(named=True):
        day: date = row["delivery_day"]
        start: datetime = row["delivery_start"]
        # Delivery days known on the decision day (the day before `day`): the 56 before.
        known = [day - timedelta(days=k) for k in range(1, 57)]
        errors = [
            _noisy(y, start - timedelta(days=(day - y).days))
            - _noisy(y - timedelta(days=1), start - timedelta(days=(day - y).days + 1))
            for y in known
        ]
        base = _noisy(day - timedelta(days=1), start - timedelta(days=1))
        assert row["prediction"] == pytest.approx(base, abs=1e-9)
        for level in QUANTILES:
            expected = base + _hand_quantile(errors, level)
            assert row[column(level)] == pytest.approx(expected, abs=1e-9)
        checked += 1
    assert checked == 72


# T-104
def test_t104_with_fewer_than_28_days_of_errors_there_are_no_quantiles(tmp_path: Path) -> None:
    data = synthetic(FIRST, date(2024, 1, 29), target=_noisy)
    # 28 January is forecast on the 27th with 27 known days; 29 January has 28.
    result = run(NaiveQuantiles(), data, "official", date(2024, 1, 28), date(2024, 1, 29),
                 tmp_path, commit="abc", audit_days=0)  # fmt: skip
    p = result.predictions
    short = p.filter(pl.col("delivery_day") == date(2024, 1, 28))
    enough = p.filter(pl.col("delivery_day") == date(2024, 1, 29))
    assert short.select(COLUMNS).null_count().row(0) == (24,) * len(COLUMNS)
    assert short.get_column("prediction").null_count() == 0  # the point forecast stays
    assert enough.select(COLUMNS).null_count().row(0) == (0,) * len(COLUMNS)
    overall = result.summary["overall"]
    assert overall["quantile_minutes"] == 24 * 60
    assert overall["minutes"] == 48 * 60


# ---------------------------------------------------------------- T-105 quantile rules


@dataclass(frozen=True)
class _Quantiled:
    tuning: Mapping[str, Any]
    shift: Mapping[str, float]

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return rows.get_column("price_lag1")

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        return rows.select([(pl.col("price_lag1") + self.shift[c]).alias(c) for c in COLUMNS])


@dataclass(frozen=True)
class FixedQuantiles:
    shift: Mapping[str, float]
    name: str = "fixed_quantiles"
    window: Any = FROM_2019
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"shift": dict(self.shift)}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> _Quantiled:
        return _Quantiled({}, self.shift)


GOOD = dict(zip(COLUMNS, (-30.0, -20.0, -10.0, 0.0, 10.0, 20.0, 30.0), strict=True))


# T-105
def test_t105_the_seven_levels_live_in_one_constant() -> None:
    assert QUANTILES == (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
    assert COLUMNS == ("q05", "q10", "q25", "q50", "q75", "q90", "q95")
    assert {level for pair in INTERVALS.values() for level in pair} <= set(QUANTILES)
    assert NaiveQuantiles().params()["quantiles"] == list(QUANTILES)


# T-105
def test_t105_quantiles_are_stored_per_period_with_the_point_forecast(tmp_path: Path) -> None:
    result = _run(FixedQuantiles(GOOD), date(2024, 3, 4), date(2024, 3, 5), tmp_path)
    stored = pl.read_parquet(result.folder / "days" / "2024-03-04.parquet")
    assert stored.height == 24
    for frame in (stored, result.predictions):
        assert set(COLUMNS) <= set(frame.columns)
        assert (frame.get_column("q90") - frame.get_column("prediction") == 20.0).all()


# T-105
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"q10": -5.0}, "crossing"),
        ({"q50": math.nan}, "NaN or infinite"),
        ({"q95": math.inf}, "NaN or infinite"),
    ],
    ids=["crossing", "nan", "infinite"],
)
def test_t105_crossing_nan_or_infinite_quantiles_stop_the_run(
    tmp_path: Path, change: dict[str, float], reason: str
) -> None:
    with pytest.raises(BacktestError, match=reason):
        _run(FixedQuantiles({**GOOD, **change}), date(2024, 3, 4), date(2024, 3, 5), tmp_path)


# ---------------------------------------------------------------- T-106 pinball by hand


def _scored_frame() -> pl.DataFrame:
    """Three periods with the same quantiles (30, 35, 40, 45, 55, 60, 65). An hour on
    2025-03-01 with actual 50; a quarter-hour on 2025-10-02 with actual 100; and a quarter
    with one level missing, which is not scored for quantiles."""
    levels = [30.0, 35.0, 40.0, 45.0, 55.0, 60.0, 65.0]
    rows: list[tuple[date, int, float, list[float | None], bool]] = [
        (date(2025, 3, 1), 60, 50.0, list(levels), False),
        (date(2025, 10, 2), 15, 100.0, list(levels), True),
        (date(2025, 10, 2), 15, 70.0, [*levels[:3], None, *levels[4:]], True),
    ]
    frame = pl.DataFrame(
        {
            "delivery_day": [r[0] for r in rows],
            "resolution_min": [r[1] for r in rows],
            TARGET: [r[2] for r in rows],
            "prediction": [45.0, 45.0, 45.0],
            "quarter_hour_market": [r[4] for r in rows],
            "iberian_exception": [False] * 3,
            **{c: [r[3][i] for r in rows] for i, c in enumerate(COLUMNS)},
        },
        schema_overrides=dict.fromkeys(COLUMNS, pl.Float64),
    )
    return frame.with_columns(error=pl.col("prediction") - pl.col(TARGET))


# T-106
def test_t106_pinball_and_interval_coverage_match_the_hand_computation() -> None:
    overall = summary(_scored_frame())["overall"]
    assert isinstance(overall, dict)
    # Hour, actual 50 (between q50 = 45 and q75 = 55): below a level the loss is
    # level * (actual - q); above it, (1 - level) * (q - actual).
    hour = [0.05 * 20, 0.10 * 15, 0.25 * 10, 0.50 * 5, 0.25 * 5, 0.10 * 10, 0.05 * 15]
    # Quarter, actual 100 (above every level): level * (100 - q).
    quarter = [0.05 * 70, 0.10 * 65, 0.25 * 60, 0.50 * 55, 0.75 * 45, 0.90 * 40, 0.95 * 35]
    for i, name in enumerate(COLUMNS):
        expected = (60 * hour[i] + 15 * quarter[i]) / 75
        assert overall[f"pinball_{name}"] == pytest.approx(expected, abs=1e-9)
    mean = sum((60 * h + 15 * q) / 75 for h, q in zip(hour, quarter, strict=True)) / 7
    assert overall["pinball"] == pytest.approx(mean, abs=1e-9)
    # The hour is inside every interval, the quarter inside none: 60 of 75 minutes.
    for size in (50, 80, 90):
        assert overall[f"interval_{size}"] == pytest.approx(60 / 75, abs=1e-9)
    assert overall["quantile_minutes"] == 75
    assert overall["minutes"] == 90  # the point forecast scores all three


# T-106
def test_t106_quantile_scores_add_up_over_the_segments() -> None:
    result = summary(_scored_frame())
    overall = result["overall"]
    assert isinstance(overall, dict)
    for key in ("by_half", "by_resolution", "by_regime"):
        parts = result[key].values()  # type: ignore[attr-defined]
        minutes = sum(p["quantile_minutes"] for p in parts)
        assert minutes == overall["quantile_minutes"]
        for metric in ("pinball", "interval_80", "pinball_q05"):
            weighted = sum(
                p[metric] * p["quantile_minutes"] for p in parts if p[metric] is not None
            )
            assert weighted / minutes == pytest.approx(overall[metric], abs=1e-9)


# T-106
def test_t106_the_pinball_loss_is_lowest_at_the_true_quantile() -> None:
    rng = random.Random(7)  # noqa: S311 (made-up data)
    actual = pl.Series([rng.uniform(0, 100) for _ in range(4001)])
    frame = pl.DataFrame({"a": actual})

    def loss(at: float) -> float:
        value = frame.select(probabilistic.pinball(pl.lit(at), pl.col("a"), 0.9).mean()).item()
        return float(value)

    true = float(actual.quantile(0.9, interpolation="linear") or 0)
    assert loss(true) < loss(true - 5)
    assert loss(true) < loss(true + 5)


# ---------------------------------------------------------------- T-107 coverage sanity


def _uniform_walk(first: date, last: date, seed: int = 11) -> dict[tuple[date, int], float]:
    """A price per day and hour that moves by a uniform step in [-50, 50] each day: the
    daily naive's errors are exactly those steps."""
    rng = random.Random(seed)  # noqa: S311 (made-up data)
    level = dict.fromkeys(range(24), 100.0)
    prices = {}
    day = first
    while day <= last:
        for hour in range(24):
            level[hour] += rng.uniform(-50, 50)
            prices[day, hour] = level[hour]
        day += timedelta(days=1)
    return prices


# T-107
def test_t107_the_80_interval_of_the_probabilistic_naive_holds_about_80_percent(
    tmp_path: Path,
) -> None:
    first, last = date(2023, 1, 1), date(2024, 3, 3)  # one year scored, from 3 March 2023
    prices = _uniform_walk(first - timedelta(days=7), last)  # the lags reach a week back
    data = synthetic(first, last, target=lambda d, s: prices[d, s.astimezone(MADRID).hour])
    scored_from = date(2023, 3, 4)
    result = run(NaiveQuantiles(), data, "official", scored_from, last, tmp_path,
                 commit="abc", audit_days=0)  # fmt: skip
    overall = result.summary["overall"]
    assert overall["days"] == 366
    assert overall["interval_80"] == pytest.approx(0.80, abs=0.05)
    assert overall["interval_50"] == pytest.approx(0.50, abs=0.05)


# ---------------------------------------------------------------- T-108 reproducible


# T-108
@pytest.mark.parametrize("name", sorted(RECIPES))
def test_t108_two_new_runs_of_a_baseline_give_the_same_metrics(tmp_path: Path, name: str) -> None:
    data = synthetic(date(2024, 1, 1), date(2024, 3, 10), target=_noisy)
    a = run(RECIPES[name], data, "official", date(2024, 3, 1), date(2024, 3, 10),
            tmp_path / "a", commit="abc")  # fmt: skip
    b = run(RECIPES[name], data, "official", date(2024, 3, 1), date(2024, 3, 10),
            tmp_path / "b", commit="abc")  # fmt: skip
    assert a.run_id == b.run_id
    for key in ("overall", "by_half", "by_resolution", "by_regime"):
        assert a.summary[key] == b.summary[key]
    assert a.predictions.equals(b.predictions, null_equal=True)


# T-108
def test_t108_every_baseline_is_registered() -> None:
    assert set(RECIPES) == {"naive_daily", "naive_weekly", "naive_mixed", "naive_quantiles"}
    for name, recipe in RECIPES.items():
        assert recipe.name == name
    assert isinstance(RECIPES["naive_daily"], NaiveDaily)


# ---------------------------------------------------------------- T-109 MLflow record


def _logged(data_dir: Path) -> list[Any]:
    client = MlflowClient(tracking_uri=tracking.tracking_uri(data_dir))
    experiment = client.get_experiment_by_name(tracking.EXPERIMENT)
    assert experiment is not None
    return list(client.search_runs([experiment.experiment_id]))


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder for MLflow, with the working folder elsewhere and no tracking URI set,
    so a store made in the wrong place would show."""
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return tmp_path / "data"


def _probabilistic_run(data_dir: Path) -> RunResult:
    data = synthetic(date(2024, 1, 1), date(2024, 3, 3), target=_noisy)
    return run(NaiveQuantiles(), data, "official", date(2024, 3, 1), date(2024, 3, 3),
               data_dir / "backtests", commit="abc")  # fmt: skip


# T-109
def test_t109_a_run_is_logged_with_every_mandatory_field(store: Path) -> None:
    result = _probabilistic_run(store)
    tracking.log_run(result.folder, store)
    (logged,) = _logged(store)
    spec = result.summary["spec"]
    params = logged.data.params
    for key in ("recipe", "plan", "period", "first", "last", "window", "refit_every",
                "retune_every", "data_version", "commit"):  # fmt: skip
        assert params[key] == str(spec[key]), key
    assert params["params.errors_days"] == "56"
    tags = logged.data.tags
    assert tags["backtest_run_id"] == result.run_id
    assert tags["data_version"] == "data-test-00000000"
    assert tags["commit"] == "abc"
    assert tags["use"] == "custom range"
    assert tags["leak_audit"] == "passed"
    client = MlflowClient(tracking_uri=tracking.tracking_uri(store))
    artifacts = {a.path for a in client.list_artifacts(logged.info.run_id)}
    assert {"spec.json", "summary.json"} <= artifacts
    assert logged.info.status == "FINISHED"


# T-109
@pytest.mark.image
def test_t109_the_figures_in_mlflow_are_those_of_summary_json(store: Path) -> None:
    result = _probabilistic_run(store)
    tracking.log_run(result.folder, store)
    (logged,) = _logged(store)
    saved = json.loads((result.folder / "summary.json").read_text())
    metrics = logged.data.metrics
    for key, value in saved["overall"].items():
        if isinstance(value, int | float) and not isinstance(value, bool):
            assert metrics[key] == value, key
    for name in ("pinball", "interval_50", "interval_80", "interval_90", "pinball_q95"):
        assert name in metrics
    for segment in ("by_half", "by_resolution", "by_regime"):
        for part, values in saved[segment].items():
            key = f"{segment}.{part}.mae".replace(" ", "_")
            assert metrics[key] == values["mae"]
    assert metrics == tracking.metrics_of(saved)


# T-109
def test_t109_logging_the_same_run_twice_keeps_one_and_the_store_is_in_data_dir(
    store: Path,
) -> None:
    result = _probabilistic_run(store)
    first = tracking.log_run(result.folder, store)
    again = tracking.log_run(result.folder, store)
    assert first == again
    assert len(_logged(store)) == 1
    assert (store / "mlflow" / "mlflow.db").is_file()
    assert list(Path.cwd().iterdir()) == []  # nothing in the working folder (the repository)


# T-109
def test_t109_every_run_of_the_command_is_logged(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = synthetic(date(2024, 11, 25), VALIDATION.last, plans=("official",))
    monkeypatch.setenv("DATA_DIR", str(store))
    monkeypatch.setattr("electricity_battery.backtest.engine.load_data", lambda s: data)
    code = cli.main(["backtest", "--recipe", "naive_quantiles", "--period", "validation",
                     "--plan", "official"])  # fmt: skip
    assert code == 0
    out = capsys.readouterr().out
    assert "logged in MLflow" in out
    assert "pinball" in out
    (logged,) = _logged(store)
    assert logged.data.tags["recipe"] == "naive_quantiles"
    assert logged.data.tags["use"] == "to choose"


# ---------------------------------------------------------------- T-110 rebuild


# T-110
def test_t110_a_lost_store_is_rebuilt_from_the_run_folders(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = synthetic(date(2024, 1, 1), date(2024, 3, 3), target=_noisy)
    for recipe in (NaiveDaily(), NaiveQuantiles()):
        result = run(recipe, data, "official", date(2024, 3, 1), date(2024, 3, 3),
                     store / "backtests", commit="abc")  # fmt: skip
        tracking.log_run(result.folder, store)
    before = {r.data.tags["backtest_run_id"]: r.data.metrics for r in _logged(store)}
    assert len(before) == 2
    for path in sorted((store / "mlflow").rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    monkeypatch.setenv("DATA_DIR", str(store))
    assert cli.main(["track"]) == 0
    assert "2 runs in MLflow" in capsys.readouterr().out
    after = {r.data.tags["backtest_run_id"]: r.data.metrics for r in _logged(store)}
    assert after == before
