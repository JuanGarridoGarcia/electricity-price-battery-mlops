"""A calibrated run: the conformal recalibration (D-054) and the scenarios (D-055) of a
finished run, written as a run folder of its own (step 3.5).

Like a combination, it fits nothing: it reads the source run's day files and, day by day,
uses only the days before (with the price known at the day's decision time, D-032). The
folder holds the usual spec, day files, predictions and summary, plus:

- `adjustments.parquet`: each day's amounts, its days in the window and whether it was
  calibrated (the first days are not, test T-145);
- `scenarios/<day>.parquet`: the 100 scenarios of each day and the past day each came from;
- `scenario_scores.parquet`: the energy and variogram scores of each day for the empirical
  copula and the three comparisons (independent, comonotone, error days).

Its audit poisons the future of a few days, as the engine's (test T-92).
"""

import json
import random
import time
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from electricity_battery.backtest import (
    calibrate,
    combine,
    compare,
    metrics,
    probabilistic,
    scenarios,
)
from electricity_battery.backtest.engine import (
    AUDIT_DAYS,
    AUDIT_SEED,
    DAY_COLUMNS,
    BacktestData,
    LeakError,
    RunResult,
    RunSpec,
    git_commit,
    poison_future,
    scored,
)
from electricity_battery.backtest.periods import PERIODS, check_lock
from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.clean.query import as_of, decision_time
from electricity_battery.ingest.tables import RawStore

SUFFIX = "_calibrated_w"


def name_of(recipe: str, window: int) -> str:
    return f"{recipe}{SUFFIX}{window}"


@dataclass
class _Pool:
    """PIT vectors of past days, computed once for each version of their prices."""

    pit: dict[date, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = field(
        default_factory=dict
    )

    def get(
        self, day: date, frame: pl.DataFrame, known: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        cached = self.pit.get(day)
        if cached is not None and np.array_equal(cached[0], known, equal_nan=True):
            return cached[1], cached[2], cached[3]
        quantiles = frame.select(probabilistic.COLUMNS).to_numpy()
        u = scenarios.pit(quantiles, known)
        median = quantiles[:, probabilistic.QUANTILES.index(0.5)]
        clock = scenarios.clock(
            frame.get_column("delivery_start"), frame.get_column("resolution_min")
        )
        self.pit[day] = (known, u, known - median, clock)
        return u, known - median, clock


def _known_prices(history: pl.DataFrame, day: date, plan: str, first: date) -> pl.DataFrame:
    """The price of each period from `first` to the day before `day`, as known at the
    decision time of `day` (decided the day before)."""
    at = decision_time(day - timedelta(days=1), plan)
    window = history.filter(pl.col("delivery_day").is_between(first, day - timedelta(days=1)))
    return as_of(window, at, [OMIE_ES.name]).select(
        "delivery_start", pl.col("value").alias("known_price")
    )


@dataclass
class _Calibrator:
    source: dict[date, pl.DataFrame]
    history: pl.DataFrame
    plan: str
    window: int
    min_days: int = calibrate.MIN_DAYS
    n: int = scenarios.N_SCENARIOS
    seed: int = scenarios.SEED
    calibrated: dict[date, pl.DataFrame] = field(default_factory=dict)
    pool: _Pool = field(default_factory=_Pool)
    final: dict[date, np.ndarray] = field(default_factory=dict)
    draw_scenarios: bool = True

    def day(
        self, day: date
    ) -> tuple[pl.DataFrame, dict[str, Any], pl.DataFrame | None, list[dict[str, Any]]]:
        first, _ = calibrate.window_days(day, self.window)
        known = _known_prices(self.history, day, self.plan, first)
        past_days = [d for d in self.source if first <= d < day]
        past = (
            pl.concat([self.source[d] for d in past_days], how="diagonal_relaxed").join(
                known, on="delivery_start", how="left"
            )
            if past_days
            else None
        )
        forecast = self.source[day]
        if past is None:
            out = forecast.with_columns(pl.lit(False).alias(calibrate.CALIBRATED))
            record: dict[str, Any] = {"delivery_day": day, "days_in_window": 0, "calibrated": False}
            for pair in calibrate.PAIRS:
                record[calibrate._amount_name(pair)] = None
        else:
            out, record = calibrate.calibrate_day(day, forecast, past, self.window, self.min_days)
        self.calibrated[day] = out
        draws, scores = self._scenarios(day, out, known, past_days)
        return out, record, draws, scores

    def _scenarios(
        self, day: date, today: pl.DataFrame, known: pl.DataFrame, past_days: list[date]
    ) -> tuple[pl.DataFrame | None, list[dict[str, Any]]]:
        quantiles = today.select(probabilistic.COLUMNS).to_numpy()
        if (
            not self.draw_scenarios
            or np.isnan(quantiles).any()
            or not today.get_column(calibrate.CALIBRATED).all()
        ):
            return None, []
        clock = scenarios.clock(
            today.get_column("delivery_start"), today.get_column("resolution_min")
        )
        pool_u, pool_err, sources = [], [], []
        for past_day in past_days:
            frame = self.calibrated.get(past_day)
            if frame is None:
                continue
            prices = frame.select("delivery_start").join(known, on="delivery_start", how="left")
            values = prices.get_column("known_price").to_numpy().astype(float)
            q = frame.select(probabilistic.COLUMNS).to_numpy()
            if np.isnan(values).any() or np.isnan(q).any():
                continue
            u, err, past_clock = self.pool.get(past_day, frame, values)
            pool_u.append(scenarios.align(u, past_clock, clock))
            pool_err.append(scenarios.align(err, past_clock, clock))
            sources.append(past_day)
        if len(sources) < self.min_days:
            return None, []
        values, picks = scenarios.draw(day, quantiles, pool_u, self.n, self.seed)
        starts = today.get_column("delivery_start")
        periods = len(starts)
        draws = pl.DataFrame(
            {
                "delivery_day": [day] * (self.n * periods),
                "scenario": np.repeat(np.arange(self.n), periods),
                "source_day": [sources[k] for k in picks for _ in range(periods)],
                "delivery_start": pl.concat([starts] * self.n),
                "price": values.reshape(-1),
            }
        )
        return draws, self._scores(day, quantiles, pool_u, pool_err, values)

    def _scores(
        self,
        day: date,
        quantiles: np.ndarray,
        pool_u: list[np.ndarray],
        pool_err: list[np.ndarray],
        copula: np.ndarray,
    ) -> list[dict[str, Any]]:
        actual = self.final.get(day)
        if actual is None or np.isnan(actual).any():
            return []
        out = []
        for method in scenarios.METHODS:
            if method == "empirical_copula":
                values = copula
            else:
                values, _ = scenarios.draw(
                    day, quantiles, pool_u, self.n, self.seed, method, median_errors=pool_err
                )
            out.append(
                {
                    "delivery_day": day,
                    "method": method,
                    "energy": scenarios.energy_score(values, actual),
                    "variogram": scenarios.variogram_score(values, actual),
                    "periods": len(actual),
                }
            )
        return out


def _source_days(folder: Path, days: list[date]) -> dict[date, pl.DataFrame]:
    out = {}
    for day in days:
        frame = pl.read_parquet(folder / "days" / f"{day.isoformat()}.parquet")
        if probabilistic.REORDERED in frame.columns:
            frame = frame.with_columns(pl.col(probabilistic.REORDERED).fill_null(False))
        out[day] = frame
    return out


def run_calibration(
    folder: Path,
    data: BacktestData,
    out_root: Path,
    window: int,
    *,
    final: bool = False,
    audit_days: int = AUDIT_DAYS,
) -> RunResult:
    """Calibrate the finished run in `folder` with a window of `window` days and write it,
    with its scenarios, as a run of its own under `out_root`."""
    started = time.perf_counter()
    calibrate.check_window(window)
    source = combine.Member.read(folder)
    spec_in = source.spec
    if not compare.has_quantiles(folder):
        raise calibrate.CalibrationError(f"{source.run_id} has no quantile forecasts")
    if source.audit.get("result") != "passed":
        raise calibrate.CalibrationError(f"{source.run_id} has no passed leak audit")
    first = date.fromisoformat(spec_in["first"])
    last = date.fromisoformat(spec_in["last"])
    check_lock(first, last, final=final)
    if data.version != spec_in["data_version"]:
        raise calibrate.CalibrationError(
            f"the run used {spec_in['data_version']}, the data is {data.version}"
        )
    plan = spec_in["plan"]
    spec = RunSpec(
        name_of(spec_in["recipe"], window),
        {
            "method": calibrate.METHOD,
            "source": source.run_id,
            "window_days": window,
            "min_days": calibrate.MIN_DAYS,
            "scenarios": {
                "method": "empirical copula of the ranked PIT vectors of the window's days",
                "n": scenarios.N_SCENARIOS,
                "seed": scenarios.SEED,
                "tail": scenarios.TAIL,
            },
        },
        f"the {window} days before each delivery day",
        1,
        1,
        plan,
        spec_in["period"],
        first,
        last,
        data.version,
        git_commit(),
    )
    run_id = spec.run_id()
    out = out_root / run_id
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    worker = _Calibrator(_source_days(folder, days), data.history, plan, window)
    final_prices = data.final_labels()
    for day in days:
        frame = (
            worker.source[day]
            .select("delivery_start")
            .join(final_prices, on="delivery_start", how="left")
        )
        worker.final[day] = frame.get_column("target_price").to_numpy().astype(float)
    records, all_scores = [], []
    for day in days:
        calibrated, record, draws, day_scores = worker.day(day)
        records.append(record)
        all_scores.extend(day_scores)
        RawStore.write_safely(calibrated, out / "days" / f"{day.isoformat()}.parquet")
        if draws is not None:
            RawStore.write_safely(draws, out / "scenarios" / f"{day.isoformat()}.parquet")
    audit = _audit(worker, data, folder, days, window, plan, audit_days)
    (out / "audit.json").write_text(json.dumps(audit, sort_keys=True))
    (out / "spec.json").write_text(json.dumps(spec.as_dict(), indent=2, sort_keys=True))
    RawStore.write_safely(pl.DataFrame(records), out / "adjustments.parquet")
    score_frame = pl.DataFrame(all_scores) if all_scores else pl.DataFrame()
    RawStore.write_safely(score_frame, out / "scenario_scores.parquet")
    predictions = scored(out, days, data)
    summary = metrics.summary(predictions)
    calibrated_only = predictions.filter(pl.col(calibrate.CALIBRATED))
    summary["calibrated_days"] = metrics.summary(calibrated_only) if calibrated_only.height else {}
    summary["calibration"] = {
        "window_days": window,
        "days_calibrated": int(sum(bool(r["calibrated"]) for r in records)),
        "days_not_calibrated": int(sum(not r["calibrated"] for r in records)),
        "reordered_periods": int(predictions.get_column(probabilistic.REORDERED).sum()),
    }
    if all_scores:
        summary["scenarios"] = {
            row["method"]: {
                "energy": row["energy"],
                "variogram": row["variogram"],
                "days": row["days"],
            }
            for row in score_frame.group_by("method")
            .agg(
                pl.col("energy").mean(),
                pl.col("variogram").mean(),
                pl.col("delivery_day").n_unique().alias("days"),
            )
            .iter_rows(named=True)
        }
    summary.update(
        run_id=run_id,
        spec=spec.as_dict(),
        fits=0,
        seconds=round(time.perf_counter() - started, 1),
        leak_audit=audit,
        days_without_training=0,
        use=PERIODS[spec.period].use if spec.period in PERIODS else "custom range",
    )
    RawStore.write_safely(predictions, out / "predictions.parquet")
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return RunResult(run_id, out, predictions, summary, 0, audit)


def _same_day(a: tuple[Any, ...], b: tuple[Any, ...]) -> bool:
    frame_a, _, draws_a, _ = a
    frame_b, _, draws_b, _ = b
    if not frame_a.equals(frame_b, null_equal=True):
        return False
    if draws_a is None or draws_b is None:
        return draws_a is None and draws_b is None
    return bool(draws_a.equals(draws_b))


def _audit(
    worker: _Calibrator,
    data: BacktestData,
    folder: Path,
    days: list[date],
    window: int,
    plan: str,
    n: int,
) -> dict[str, Any]:
    """Calibrate a few days again with everything after their decision day poisoned: the
    result must not change (test T-145, T-150)."""
    pick = random.Random(AUDIT_SEED)  # noqa: S311 (a fixed sample of days, not a secret)
    chosen = sorted(pick.sample(days, min(n, len(days))))
    for day in chosen:
        poisoned = poison_future(data, day - timedelta(days=1), seed=AUDIT_SEED + day.toordinal())
        earlier = {d: f for d, f in worker.calibrated.items() if d < day}
        clean = replace(worker, calibrated=dict(earlier), pool=_Pool())
        dirty = replace(worker, history=poisoned.history, calibrated=dict(earlier), pool=_Pool())
        if not _same_day(clean.day(day), dirty.day(day)):
            raise LeakError(f"the calibration of {day} changed when only later data changed")
    return {
        "days": [d.isoformat() for d in chosen],
        "result": "passed",
        "how": "each audited day calibrated again with the prices after its decision day "
        "poisoned; the source run passed its own audit",
        "source": folder.name,
    }


__all__ = ["DAY_COLUMNS", "name_of", "run_calibration"]


# ---------------------------------------------------------------- correlation (test T-154)

CORRELATION_GAP = 0.10


def _hourly(values: np.ndarray, clock: np.ndarray) -> np.ndarray:
    """Values of a 24-hour day (scenarios x periods) averaged into its 24 local hours."""
    hours = clock[:, 0] // 60
    return np.column_stack([values[:, hours == h].mean(axis=1) for h in range(24)])


def correlation_check(folder: Path, data: BacktestData) -> dict[str, dict[str, float]]:
    """How far the correlation between the hours of the scenarios is from the history's,
    over the calibrated 24-hour days of a calibrated run (quarters averaged into hours; the
    deviations from the median are divided by the day's P25-P75 width). For each method:
    the mean absolute gap over the 276 pairs of hours, and the gap of the mean correlation
    of consecutive hours."""
    predictions = pl.read_parquet(folder / "predictions.parquet")
    actual_rows: list[np.ndarray] = []
    scenario_rows: dict[str, list[np.ndarray]] = {
        m: [] for m in ("empirical_copula", "independent", "comonotone")
    }
    for (day,), frame in sorted(predictions.partition_by("delivery_day", as_dict=True).items()):
        path = folder / "scenarios" / f"{day.isoformat()}.parquet"
        frame = frame.sort("delivery_start")
        if not path.exists() or frame.get_column("target_price").is_null().any():
            continue
        clock = scenarios.clock(
            frame.get_column("delivery_start"), frame.get_column("resolution_min")
        )
        if len(np.unique(clock[:, 0] // 60)) != 24 or clock[:, 2].any():
            continue
        q = frame.select(probabilistic.COLUMNS).to_numpy()
        hq = _hourly(q.T, clock).T  # 24 x 7
        centre, width = hq[:, 3], np.maximum(hq[:, 4] - hq[:, 2], 1e-6)
        actual = _hourly(frame.get_column("target_price").to_numpy()[None, :], clock)[0]
        actual_rows.append((actual - centre) / width)
        draws = pl.read_parquet(path).sort("scenario", "delivery_start")
        n = draws.get_column("scenario").n_unique()
        copula = draws.get_column("price").to_numpy().reshape(n, -1)
        for method in scenario_rows:
            values = (
                copula
                if method == "empirical_copula"
                else scenarios.draw(day, q, [np.zeros(len(q))], n, method=method)[0]
            )
            scenario_rows[method].append((_hourly(values, clock) - centre) / width)
    history = np.corrcoef(np.array(actual_rows).T)
    pairs = np.triu_indices(24, 1)
    lag = np.arange(23)
    out = {}
    for method, rows in scenario_rows.items():
        corr = np.corrcoef(np.concatenate(rows).T)
        out[method] = {
            "mean_gap": float(np.abs(corr[pairs] - history[pairs]).mean()),
            "consecutive_gap": float(abs(corr[lag, lag + 1].mean() - history[lag, lag + 1].mean())),
            "mean_correlation": float(corr[pairs].mean()),
            "consecutive_correlation": float(corr[lag, lag + 1].mean()),
        }
    out["history"] = {
        "mean_correlation": float(history[pairs].mean()),
        "consecutive_correlation": float(history[lag, lag + 1].mean()),
        "days": float(len(actual_rows)),
    }
    return out
