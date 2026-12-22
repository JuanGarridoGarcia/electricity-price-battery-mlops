"""The backtest engine: for each delivery day of a period, the recipe gets only what was
known at the plan's hour of the day before, (re)trains on its calendar and forecasts
(D-039 to D-041).

`forecast_day` is the step of one day; the engine repeats it, and the live flow (F5) will
call it once a day, so both compute the same thing (test T-101).

Leakage is stopped twice: training rows are delivery days up to the decision day inside the
window, and their target is the version of OMIE's price known at the decision time (D-032).
Every run also audits a few days by poisoning the future (test T-92).
"""

import hashlib
import json
import logging
import os
import random
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.backtest import (
    behaviour,
    calibrate,
    calibration_run,
    combine,
    compare,
    explain,
    metrics,
    probabilistic,
    scenarios,
)
from electricity_battery.backtest.periods import PERIODS, VALIDATION, check_lock, touches_test
from electricity_battery.backtest.recipes import FIRST_FEATURE_DAY, Model, Recipe
from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.clean.query import as_of, decision_time
from electricity_battery.clean.table import VERSION_KEY, read_clean
from electricity_battery.features.labels import TARGET, label_history
from electricity_battery.features.store import features_path
from electricity_battery.ingest.tables import RawStore

log = logging.getLogger(__name__)

BUDGET_SECONDS = 2 * 60 * 60  # one validation run of one window (D-041)
AUDIT_DAYS = 5
AUDIT_SEED = 2026
DAY_COLUMNS = (
    "decision_day",
    "plan",
    "delivery_day",
    "delivery_start",
    "resolution_min",
    "quarter_hour_market",
    "iberian_exception",
)
TEST_LOG = Path("docs/test_runs.md")


class BacktestError(RuntimeError):
    """The backtest cannot run as asked."""


class LeakError(BacktestError):
    """A forecast changed when only the future changed (test T-92)."""


class NotReproducibleError(BacktestError):
    """The same day, with the same data, gave two different forecasts (test T-92)."""


# ---------------------------------------------------------------- data


@dataclass(frozen=True)
class BacktestData:
    """What the engine holds: the feature table (both plans), every version of the target
    with the time it became known, and the data version (D-034). `begins` is the first
    delivery day a whole feature table holds; made-up data says its own."""

    features: pl.DataFrame
    history: pl.DataFrame  # OMIE's price of Spain, every version, clean-table columns
    version: str
    begins: date = FIRST_FEATURE_DAY

    def final_labels(self) -> pl.DataFrame:
        """The last version of each price: what the battery is paid with, used to score."""
        final = self.history.unique(subset=["delivery_start"], keep="last", maintain_order=True)
        return final.select("delivery_start", pl.col("value").alias(TARGET))


def load_data(store: RawStore) -> BacktestData:
    """The stored features and the target history, refused if they come from different
    versions of the clean table."""
    clean = read_clean(store)
    path = features_path(store)
    if not path.exists():
        raise BacktestError(f"no feature table in {path}: run `make features`")
    built_from = pl.read_parquet_metadata(path).get(VERSION_KEY, "unknown")
    if built_from != clean.version:
        raise BacktestError(
            f"the feature table was built from {built_from} but the clean table is "
            f"{clean.version}: run `make features` again"
        )
    return BacktestData(pl.read_parquet(path), label_history(clean.table), clean.version)


def training_rows(
    data: BacktestData, recipe: Recipe, decision_day: date, plan: str
) -> pl.DataFrame:
    """The rows a recipe may train with on `decision_day`: its plan, delivery days inside
    its window up to the decision day, each with the version of the price known at the
    plan's hour (test T-93). Refused when the feature table starts after the window does:
    training with fewer years than the recipe asks for looks like any other (E-095, T-322)."""
    at = decision_time(decision_day, plan)
    first = recipe.window.first_day(decision_day)
    table = data.features.filter(pl.col("plan") == plan)
    wanted, starts = max(first, data.begins), table.get_column("delivery_day").min()
    if starts is None or starts > wanted:  # type: ignore[operator]
        raise BacktestError(
            f"{recipe.name} ({plan} plan, {decision_day}) trains from {wanted}, and the feature "
            f"table starts on {starts!s}: build it again with `electricity-battery "
            f"features --from {wanted - timedelta(days=1)}`"
        )
    rows = table.filter(pl.col("delivery_day").is_between(first, decision_day))
    known = as_of(data.history, at, [OMIE_ES.name]).select(
        "delivery_start", pl.col("value").alias(TARGET)
    )
    return rows.join(known, on="delivery_start", how="inner").sort("delivery_start")


def prediction_rows(data: BacktestData, decision_day: date, plan: str) -> pl.DataFrame:
    """The rows to forecast on `decision_day`: every period of the next day, as known at
    the plan's hour; never the target (test T-93)."""
    rows = data.features.filter(
        (pl.col("decision_day") == decision_day) & (pl.col("plan") == plan)
    ).sort("delivery_start")
    return rows.drop(TARGET, strict=False)


def forecast_day(model: Model, rows: pl.DataFrame) -> pl.Series:
    """The model's forecast for `rows`, checked: one value per row, null allowed (counted
    as missing), NaN and infinity refused (test T-98)."""
    predicted = model.predict(rows)
    if len(predicted) != rows.height:
        raise BacktestError(f"the model gave {len(predicted)} forecasts for {rows.height} rows")
    values = predicted.cast(pl.Float64).alias("prediction")
    bad = values.drop_nulls().filter(~values.drop_nulls().is_finite())
    if len(bad):
        raise BacktestError(f"the model gave {len(bad)} forecasts that are NaN or infinite")
    return values


def forecast_quantiles(model: Model, rows: pl.DataFrame) -> pl.DataFrame | None:
    """The model's quantile forecast for `rows` (the levels of D-043), checked: one row per
    row, no NaN or infinity, no crossing levels (test T-105). None for a point model."""
    predict = getattr(model, "predict_quantiles", None)
    if predict is None:
        return None
    frame: pl.DataFrame = predict(rows)
    allowed = {*probabilistic.COLUMNS, probabilistic.REORDERED}
    members = [c for c in frame.columns if c.startswith(probabilistic.MEMBER_PREFIX)]
    if (
        frame.height != rows.height
        or not set(probabilistic.COLUMNS) <= set(frame.columns)
        or not set(frame.columns) - set(members) <= allowed
    ):
        raise BacktestError(
            f"the model gave {frame.height} quantile rows with columns {frame.columns} for "
            f"{rows.height} rows; expected {list(probabilistic.COLUMNS)}"
        )
    flags = (
        [pl.col(probabilistic.REORDERED).cast(pl.Boolean)]
        if probabilistic.REORDERED in frame.columns
        else []
    )
    frame = frame.select(
        *[pl.col(c).cast(pl.Float64) for c in probabilistic.COLUMNS],
        *flags,
        *[pl.col(c).cast(pl.Float64).fill_nan(None) for c in members],
    )
    problem = probabilistic.check(frame)
    if problem:
        raise BacktestError(f"the model gave {problem}")
    return frame


# ---------------------------------------------------------------- the run's identity


def git_commit(repo: Path | None = None) -> str:
    """The commit of the code, with `-dirty` if tracked files changed. Outside a git
    checkout, the commit the image was built from (`ELECTRICITY_BATTERY_REVISION`, step
    5.3), or `unknown`."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607 (git from PATH, read-only)
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],  # noqa: S607
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except OSError, subprocess.CalledProcessError:
        return os.environ.get("ELECTRICITY_BATTERY_REVISION", "").strip() or "unknown"
    return f"{head}-dirty" if status else head


@dataclass(frozen=True)
class RunSpec:
    """Everything that defines a run; its hash is the run id (test T-97)."""

    recipe: str
    params: Mapping[str, Any]
    window: str
    refit_every: int
    retune_every: int
    plan: str
    period: str
    first: date
    last: date
    data_version: str
    commit: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "recipe": self.recipe,
            "params": dict(self.params),
            "window": self.window,
            "refit_every": self.refit_every,
            "retune_every": self.retune_every,
            "plan": self.plan,
            "period": self.period,
            "first": self.first.isoformat(),
            "last": self.last.isoformat(),
            "data_version": self.data_version,
            "commit": self.commit,
        }

    def run_id(self) -> str:
        text = json.dumps(self.as_dict(), sort_keys=True, default=str)
        digest = hashlib.sha256(text.encode()).hexdigest()[:12]
        return f"{self.recipe}-{self.plan}-{self.period}-{digest}"


def period_of(first: date, last: date) -> str:
    for period in PERIODS.values():
        if (first, last) == (period.first, period.last):
            return period.name
    return "custom"


# ---------------------------------------------------------------- the run


@dataclass
class RunResult:
    run_id: str
    folder: Path
    predictions: pl.DataFrame
    summary: dict[str, Any]
    fits: int = 0
    audit: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Fitter:
    """Fits on the calendar of D-041 and remembers the model in use and the tunings."""

    recipe: Recipe
    data: BacktestData
    plan: str
    days: list[date]
    folder: Path | None
    fits: int = 0
    model: Model | None = None
    fitted_at: int | None = None
    empty: bool = False

    def _tuning_path(self, index: int) -> Path | None:
        if self.folder is None:
            return None
        return self.folder / "tuning" / f"{self.days[index].isoformat()}.json"

    def _stored_tuning(self, index: int) -> Mapping[str, Any] | None:
        path = self._tuning_path(index)
        if path is None or not path.exists():
            return None
        loaded: Mapping[str, Any] = json.loads(path.read_text())
        return loaded

    def _fit(self, index: int, tuning: Mapping[str, Any] | None) -> Model | None:
        decision_day = self.days[index] - timedelta(days=1)
        train = training_rows(self.data, self.recipe, decision_day, self.plan)
        if train.is_empty():
            return None
        self.fits += 1
        model = self.recipe.fit(train, tuning)
        path = self._tuning_path(index)
        if tuning is None and path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(dict(model.tuning), sort_keys=True, default=str))
        return model

    def _tuning_for(self, refit: int) -> Mapping[str, Any] | None:
        """The tuning a fit on day `refit` uses: None on a re-tuning day without a stored
        tuning (the recipe tunes), otherwise the stored tuning of the last re-tuning day."""
        retune = refit - refit % self.recipe.retune_every
        stored = self._stored_tuning(retune)
        if stored is not None or retune == refit:
            return stored
        model = self._fit(retune, None)  # resumed after the re-tuning day: tune again
        return None if model is None else dict(model.tuning)

    def model_for(self, index: int) -> Model | None:
        refit = index - index % self.recipe.refit_every
        if self.fitted_at != refit:
            self.model = self._fit(refit, self._tuning_for(refit))
            self.fitted_at = refit
        return self.model


def _check_recipe(recipe: Recipe) -> None:
    if recipe.refit_every < 1 or recipe.retune_every < 1:
        raise BacktestError("refit_every and retune_every must be at least 1")
    if recipe.retune_every % recipe.refit_every:
        raise BacktestError("retune_every must be a multiple of refit_every (D-041)")


def _day_frame(
    rows: pl.DataFrame,
    prediction: pl.Series | None,
    quantiles: pl.DataFrame | None,
    note: str | None,
) -> pl.DataFrame:
    frame = rows.select(DAY_COLUMNS)
    empty = pl.Series("prediction", [None] * rows.height, pl.Float64)
    values = prediction if prediction is not None else empty
    frame = frame.with_columns(values.alias("prediction"), note=pl.lit(note, pl.String))
    if quantiles is not None:
        frame = pl.concat([frame, quantiles], how="horizontal")
    return frame


def member_day(model: Model, rows: pl.DataFrame) -> pl.DataFrame:
    """A fitted model's forecast for `rows` as a run's day file holds it: the columns that
    describe each period, the point forecast and the levels (the registry, D-060)."""
    return _day_frame(rows, forecast_day(model, rows), forecast_quantiles(model, rows), None)


def _one_day(
    recipe: Recipe, data: BacktestData, plan: str, day: date, tuning: Mapping[str, Any] | None
) -> pl.DataFrame | None:
    """A fresh fit and forecast for delivery day `day`, point and quantiles (used by the
    audit, so a leak in the quantiles is caught as well as one in the point forecast)."""
    decision_day = day - timedelta(days=1)
    train = training_rows(data, recipe, decision_day, plan)
    if train.is_empty():
        return None
    model = recipe.fit(train, tuning)
    rows = prediction_rows(data, decision_day, plan)
    point = forecast_day(model, rows).alias("prediction").to_frame()
    quantiles = forecast_quantiles(model, rows)
    return point if quantiles is None else pl.concat([point, quantiles], how="horizontal")


def poison_future(data: BacktestData, decision_day: date, seed: int) -> BacktestData:
    """`data` with everything after `decision_day` replaced by noise: the target of every
    delivery day after it, and every feature row of later decision days. The rows of the
    day being forecast keep their features."""
    rng = random.Random(seed)  # noqa: S311 (noise, not security)
    later_target = pl.col("delivery_day") > decision_day
    history = data.history.with_columns(
        pl.when(later_target)
        .then(pl.Series([rng.uniform(-500, 3000) for _ in range(data.history.height)]))
        .otherwise(pl.col("value"))
        .alias("value")
    )
    numeric = [
        c for c, t in data.features.schema.items() if t.is_numeric() and c != "resolution_min"
    ]
    later_rows = pl.col("decision_day") > decision_day
    noise = {
        c: pl.when(later_rows)
        .then(pl.Series([rng.uniform(-500, 3000) for _ in range(data.features.height)]))
        .otherwise(pl.col(c))
        .cast(data.features.schema[c], strict=False)
        .alias(c)
        for c in numeric
    }
    return replace(data, features=data.features.with_columns(**noise), history=history)


def _same(a: pl.DataFrame | None, b: pl.DataFrame | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return a.equals(b, null_equal=True)


def leak_audit(
    recipe: Recipe, data: BacktestData, plan: str, days: list[date], n: int = AUDIT_DAYS
) -> dict[str, Any]:
    """Fit and forecast `n` days (fixed seed) twice with the real data and once with the
    future poisoned. Different forecasts with the same data: not reproducible. Different
    forecasts when only the future changed: a leak (test T-92)."""
    pick = random.Random(AUDIT_SEED)  # noqa: S311 (a fixed sample of days, not a secret)
    chosen = sorted(pick.sample(days, min(n, len(days))))
    # A recipe that tunes for minutes may give fixed settings for the audit: the audit checks
    # where the data comes from, and tuning only sees the training rows given here.
    audit_tuning = getattr(recipe, "audit_tuning", None)
    tuning = audit_tuning() if audit_tuning is not None else None
    for day in chosen:
        decision_day = day - timedelta(days=1)
        first = _one_day(recipe, data, plan, day, tuning)
        again = _one_day(recipe, data, plan, day, tuning)
        if not _same(first, again):
            raise NotReproducibleError(
                f"{recipe.name} gave two different forecasts for {day} with the same data: "
                "fix its random seeds before the backtest can audit it"
            )
        poisoned = poison_future(data, decision_day, seed=AUDIT_SEED + day.toordinal())
        if not _same(first, _one_day(recipe, poisoned, plan, day, tuning)):
            raise LeakError(
                f"{recipe.name}: the forecast for {day} changed when only data after "
                f"{decision_day} changed: it uses the future"
            )
    return {"days": [d.isoformat() for d in chosen], "result": "passed"}


def _log_test_run(test_log: Path, spec: RunSpec, run_id: str) -> None:
    if not test_log.exists():
        raise BacktestError(f"the test-run log {test_log} is missing")
    line = (
        f"| {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} UTC | {spec.recipe} | {spec.plan} "
        f"| {spec.commit} | {spec.data_version} | {run_id} |\n"
    )
    with test_log.open("a") as handle:
        handle.write(line)


def run(
    recipe: Recipe,
    data: BacktestData,
    plan: str,
    first: date,
    last: date,
    out_root: Path,
    *,
    final: bool = False,
    commit: str | None = None,
    test_log: Path = TEST_LOG,
    audit_days: int = AUDIT_DAYS,
    after_day: Callable[[Path], None] | None = None,
) -> RunResult:
    """Backtest `recipe` for `plan` over delivery days `first` to `last`. Results go to
    `out_root/<run id>`; a run that stopped half way goes on from the first missing day
    and gives the same result as one that never stopped (test T-96). `after_day` is called
    with the run folder after every new day (to save a run that is still going, D-066)."""
    _check_recipe(recipe)
    if first > last:
        raise BacktestError(f"the range starts ({first}) after it ends ({last})")
    check_lock(first, last, final=final)
    commit = commit if commit is not None else git_commit()
    if final and (commit == "unknown" or commit.endswith("-dirty")):
        raise BacktestError(
            "a final run needs committed code, so the commit in the test log is the code that "
            f"ran (commit: {commit})"
        )
    spec = RunSpec(
        recipe.name,
        recipe.params(),
        recipe.window.describe(),
        recipe.refit_every,
        recipe.retune_every,
        plan,
        period_of(first, last),
        first,
        last,
        data.version,
        commit,
    )
    run_id = spec.run_id()
    folder = out_root / run_id
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    started = time.perf_counter()
    part_started = time.monotonic()  # for progress.json only (E-033)

    # The audit runs once per run id: a resumed run keeps the result it already has.
    audit_path = folder / "audit.json"
    if audit_path.exists():
        audit = json.loads(audit_path.read_text())
    else:
        audit = leak_audit(recipe, data, plan, days, audit_days) if audit_days else {}
    if final and touches_test(first, last):
        _log_test_run(test_log, spec, run_id)

    folder.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, sort_keys=True))
    (folder / "spec.json").write_text(json.dumps(spec.as_dict(), indent=2, sort_keys=True))
    fitter = _Fitter(recipe, data, plan, days, folder)
    # Time and fits of earlier, stopped parts of this run (E-033): kept in the folder after
    # every day, so a resumed run reports its whole cost. Its own clock (monotonic) only
    # counts this part for that file; the summary adds this part's perf_counter time.
    progress_path = folder / "progress.json"
    before = (
        json.loads(progress_path.read_text())
        if progress_path.exists()
        else {"seconds": 0.0, "fits": 0}
    )
    for index, day in enumerate(days):
        path = folder / "days" / f"{day.isoformat()}.parquet"
        if path.exists():
            continue
        decision_day = day - timedelta(days=1)
        rows = prediction_rows(data, decision_day, plan)
        model = fitter.model_for(index)
        if model is None:
            frame = _day_frame(rows, None, None, "no training data")
        else:
            point = forecast_day(model, rows)
            frame = _day_frame(rows, point, forecast_quantiles(model, rows), None)
        RawStore.write_safely(frame, path)
        progress = {
            "seconds": before["seconds"] + time.monotonic() - part_started,
            "fits": before["fits"] + fitter.fits,
        }
        progress_path.write_text(json.dumps(progress))
        if after_day is not None:
            after_day(folder)

    seconds = before["seconds"] + time.perf_counter() - started
    predictions = scored(folder, days, data)
    summary = metrics.summary(predictions)
    summary.update(
        run_id=run_id,
        spec=spec.as_dict(),
        fits=before["fits"] + fitter.fits,
        seconds=round(seconds, 1),
        leak_audit=audit,
        days_without_training=predictions.filter(pl.col("note") == "no training data")
        .get_column("delivery_day")
        .n_unique(),
        use=PERIODS[spec.period].use if spec.period in PERIODS else "custom range",
    )
    members = metrics.members(predictions)
    if members:
        summary["members"] = members
    choices = tuning_choices(folder)
    if choices:
        summary["tuning_choices"] = choices
    if spec.period == VALIDATION.name and seconds > BUDGET_SECONDS:
        summary["warning"] = (
            f"the run took {seconds / 3600:.1f} h, over the 2 h budget of D-041: lower the "
            "retraining frequency"
        )
    overall = summary["overall"]
    if isinstance(overall, dict) and (overall.get("coverage") or 0) < metrics.COVERAGE_WARNING:
        summary["coverage_warning"] = "less than 99 % of the time was scored"
    RawStore.write_safely(predictions, folder / "predictions.parquet")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return RunResult(run_id, folder, predictions, summary, fitter.fits, audit)


def tuning_choices(folder: Path) -> list[dict[str, Any]]:
    """The settings each re-tuning day of a run chose (D-047, test T-120), for recipes whose
    tuning is a choice among candidate settings; empty for the others."""
    out = []
    for path in sorted((folder / "tuning").glob("*.json")):
        stored = json.loads(path.read_text())
        if "settings" in stored:
            out.append(
                {
                    "day": path.stem,
                    "settings": stored["settings"],
                    "trees": stored.get("trees"),
                    "inner_pinball": stored.get("inner_pinball"),
                }
            )
    return out


def scored(folder: Path, days: list[date], data: BacktestData) -> pl.DataFrame:
    """The day files of a run joined with the final price of each period (what is scored)."""
    frames = [pl.read_parquet(folder / "days" / f"{d.isoformat()}.parquet") for d in days]
    predictions = pl.concat(frames, how="diagonal_relaxed")
    if any(c in predictions.columns for c in probabilistic.COLUMNS):
        missing = [c for c in probabilistic.COLUMNS if c not in predictions.columns]
        if probabilistic.REORDERED in predictions.columns:
            predictions = predictions.with_columns(pl.col(probabilistic.REORDERED).fill_null(False))
        predictions = predictions.with_columns(pl.lit(None, pl.Float64).alias(c) for c in missing)
    final = data.final_labels()
    scored = predictions.join(final, on="delivery_start", how="left")
    return scored.with_columns(error=pl.col("prediction") - pl.col(TARGET))


# ---------------------------------------------------------------- combinations (D-053)


def run_combination(
    name: str, folders: list[Path], data: BacktestData, out_root: Path
) -> RunResult:
    """Combine the finished runs in `folders` into the run `name` under `out_root`."""
    started = time.perf_counter()
    members = [combine.Member.read(f) for f in folders]
    combine.check(members)
    first = date.fromisoformat(members[0].spec["first"])
    last = date.fromisoformat(members[0].spec["last"])
    if data.version != members[0].spec["data_version"]:
        raise combine.CombineError(
            f"the runs used {members[0].spec['data_version']}, the data is {data.version}"
        )
    spec = RunSpec(
        name,
        {
            "method": combine.METHOD,
            "members": [m.run_id for m in members],
            "recipes": [m.spec["recipe"] for m in members],
        },
        "the members' windows",
        1,
        1,
        members[0].spec["plan"],
        members[0].spec["period"],
        first,
        last,
        data.version,
        git_commit(),
    )
    run_id = spec.run_id()
    folder = out_root / run_id
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    for day in days:
        frames = [pl.read_parquet(m.folder / "days" / f"{day.isoformat()}.parquet")
                  for m in members]  # fmt: skip
        RawStore.write_safely(
            combine.combine_day(frames, DAY_COLUMNS), folder / "days" / f"{day.isoformat()}.parquet"
        )
    audit = {
        "result": "passed",
        "how": "a mean of runs that passed their own audit; nothing is fitted",
        "members": {m.run_id: m.audit.get("result") for m in members},
    }
    (folder / "audit.json").write_text(json.dumps(audit, sort_keys=True))
    (folder / "spec.json").write_text(json.dumps(spec.as_dict(), indent=2, sort_keys=True))
    predictions = scored(folder, days, data)
    summary = metrics.summary(predictions)
    seconds = time.perf_counter() - started
    summary.update(
        run_id=run_id,
        spec=spec.as_dict(),
        fits=0,
        seconds=round(seconds, 1),
        leak_audit=audit,
        days_without_training=0,
        use=PERIODS[spec.period].use if spec.period in PERIODS else "custom range",
    )
    RawStore.write_safely(predictions, folder / "predictions.parquet")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return RunResult(run_id, folder, predictions, summary, 0, audit)


# ---------------------------------------------------------------- calibration (D-054, D-055)


def known_prices(data: BacktestData, plan: str) -> Callable[[date, date], pl.DataFrame]:
    """For a calibration: the price of each period from a first day to the day before a
    delivery day, as known at that day's decision time in `plan` (D-032)."""

    def known(day: date, first: date) -> pl.DataFrame:
        at = decision_time(day - timedelta(days=1), plan)
        window = data.history.filter(
            pl.col("delivery_day").is_between(first, day - timedelta(days=1))
        )
        return as_of(window, at, [OMIE_ES.name]).select(
            "delivery_start", pl.col("value").alias("known_price")
        )

    return known


def calibrator(
    source: dict[date, pl.DataFrame],
    data: BacktestData,
    plan: str,
    window: int,
    *,
    draw_scenarios: bool = True,
) -> calibration_run.Calibrator:
    """The day-by-day calibration of a run's day files, fed with the known prices."""
    return calibration_run.Calibrator(
        source, known_prices(data, plan), window, draw_scenarios=draw_scenarios
    )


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
        calibration_run.name_of(spec_in["recipe"], window),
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
    worker = calibrator(calibration_run.source_days(folder, days), data, plan, window)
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
    audit = _calibration_audit(worker, data, folder, days, window, plan, audit_days)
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


def _calibration_audit(
    worker: calibration_run.Calibrator,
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
        clean = replace(worker, calibrated=dict(earlier), pool=calibration_run.Pool())
        dirty = replace(
            worker,
            known=known_prices(poisoned, plan),
            calibrated=dict(earlier),
            pool=calibration_run.Pool(),
        )
        if not _same_day(clean.day(day), dirty.day(day)):
            raise LeakError(f"the calibration of {day} changed when only later data changed")
    return {
        "days": [d.isoformat() for d in chosen],
        "result": "passed",
        "how": "each audited day calibrated again with the prices after its decision day "
        "poisoned; the source run passed its own audit",
        "source": folder.name,
    }


# ---------------------------------------------------------------- model tests (D-056 to D-058)


def calendar(data: BacktestData, plan: str) -> pl.DataFrame:
    """Weekend and national holiday of each period of `plan` (for the segments of D-056 and
    the holidays of D-057)."""
    rows = data.features.filter(pl.col("plan") == plan)
    return rows.select("delivery_start", "weekend", "holiday_national")


@dataclass(frozen=True)
class FittedMember:
    """A member of a combination fitted as in its run for one delivery day, with the rows it
    trained on (for the reference input of the explanations, D-058)."""

    name: str
    model: Model
    train: pl.DataFrame

    @property
    def fitted_on(self) -> date:
        """The decision day of the fit: the last delivery day it trained on."""
        last: date = self.train.get_column("delivery_day").max()  # type: ignore[assignment]
        return last


def fitted_members(
    data: BacktestData, combination: Path, day: date, recipes: Mapping[str, Recipe]
) -> list[FittedMember]:
    """The members of the combination run in `combination` as they forecast delivery day
    `day`: each fitted on its own calendar (D-041) with the tuning its run stored, so the
    forecast is the run's (tests T-161, T-167)."""
    spec = json.loads((combination / "spec.json").read_text())
    plan = spec["plan"]
    first, last = date.fromisoformat(spec["first"]), date.fromisoformat(spec["last"])
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    if day not in days:
        raise BacktestError(f"{day} is not a day of {combination.name}")
    out = []
    for name, run_id in zip(spec["params"]["recipes"], spec["params"]["members"], strict=True):
        recipe = recipes[name]
        fitter = _Fitter(recipe, data, plan, days, combination.parent / run_id)
        model = fitter.model_for(days.index(day))
        if model is None or fitter.fitted_at is None:
            raise BacktestError(f"{name} has no model for {day}")
        decision_day = days[fitter.fitted_at] - timedelta(days=1)
        out.append(FittedMember(name, model, training_rows(data, recipe, decision_day, plan)))
    return out


def explain_forecast(
    data: BacktestData, plan: str, day: date, hour: int, members: list[FittedMember]
) -> tuple[explain.Explanation, list[explain.Explanation]]:
    """Why the combination of `members` (fitted for `day` by `fitted_members`) forecast
    what it did for `hour` (Madrid) of `day` (D-058): each member's explanation and their
    mean."""
    rows = prediction_rows(data, day - timedelta(days=1), plan)
    parts = [explain.explain_model(m.model, m.train, rows, hour, m.name) for m in members]
    return explain.combine(parts), parts


def behaviour_changes(
    data: BacktestData, plan: str, fitted: Mapping[date, list[FittedMember]]
) -> pl.DataFrame:
    """The forecast of each fitted member before and after each change of D-057, on the
    days of `fitted` (from `fitted_members`), with their mean (`behaviour.with_combination`)."""
    tables = []
    for day, members in sorted(fitted.items()):
        rows = prediction_rows(data, day - timedelta(days=1), plan)
        for member in members:

            def predict(r: pl.DataFrame, model: Model = member.model) -> pl.Series:
                return forecast_day(model, r)

            tables.append(behaviour.changes_of(rows, predict, member.name))
    return behaviour.with_combination(pl.concat(tables))


def importance(
    data: BacktestData,
    plan: str,
    fitted: Mapping[date, list[FittedMember]],
    last: date,
    *,
    week: int = 7,
    repeats: int = explain.REPEATS,
) -> pl.DataFrame:
    """Permutation importance (D-058) of the families for the members and their mean, on
    the `week` days that start at each day of `fitted` and end at `last` at the latest (the
    last day of the period, so a week never runs into the next one, E-045). Each week is
    forecast by the members fitted for its first day (LightGBM and the network refit
    weekly; LEAR, refitted daily in its run, keeps its first day's fit for the week here)."""
    weeks = [
        (members, [d for i in range(week) if (d := start + timedelta(days=i)) <= last])
        for start, members in sorted(fitted.items())
    ]
    every = [d for _, span in weeks for d in span]
    check_lock(min(every), max(every), final=False)
    rows = (
        data.features.filter((pl.col("plan") == plan) & pl.col("delivery_day").is_in(every))
        .drop(TARGET, strict=False)
        .sort("delivery_start")
    )
    actual = rows.join(data.final_labels(), on="delivery_start", how="left").get_column(TARGET)

    def predict(frame: pl.DataFrame) -> dict[str, pl.Series]:
        parts: dict[str, list[pl.DataFrame]] = {}
        for members, span in weeks:
            chunk = frame.with_row_index("_i").filter(pl.col("delivery_day").is_in(span))
            for m in members:
                values = forecast_day(m.model, chunk.drop("_i"))
                parts.setdefault(m.name, []).append(chunk.select("_i").with_columns(p=values))
        out = {name: pl.concat(found).sort("_i").get_column("p") for name, found in parts.items()}
        out[behaviour.COMBINATION] = pl.DataFrame(out).mean_horizontal(ignore_nulls=False)
        return out

    return explain.permutation_importance(rows, actual, predict, repeats=repeats)
