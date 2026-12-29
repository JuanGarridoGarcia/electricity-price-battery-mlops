"""The daily flow, step by step (step 5.1, D-072 to D-074).

`run` does the work of one slot (`slots`): the morning makes tomorrow's plans, the evening
evaluates and prepares. Every step is idempotent: it looks for its own output first and
does nothing when it is there (test T-240), so a run can be repeated, or a second trigger
can relieve a first one that never came (test T-247), without duplicating anything. A step
that fails is recorded and the run goes on: the later steps check what they need, and the
chain of plans of D-074 takes over when a plan cannot be made (test T-241).

Every run leaves a record (`state.LiveStore.save_run`): its steps with their durations and
outcomes, the plan used, the data and model versions, the commit and what started it
(test T-252).
"""

import logging
import time as wall
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from electricity_battery.backtest import calibrate, probabilistic
from electricity_battery.backtest import engine as backtest
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.recipes import Recipe
from electricity_battery.battery.baselines import (
    BaselineError,
    actual_prices,
    recent_mean_prices,
    run_baselines,
)
from electricity_battery.battery.model import REFERENCE
from electricity_battery.battery.optimiser import optimise, settle
from electricity_battery.clean.calendar import OMIE_ES, SERIES
from electricity_battery.clean.query import (
    as_of,
    border_capacity,
    calendar_gaps,
    decision_time,
    missing_at,
)
from electricity_battery.clean.table import build_clean, read_clean
from electricity_battery.features.store import build_features, features_path
from electricity_battery.ingest import pipeline, timeutil
from electricity_battery.ingest.sources import SourceError
from electricity_battery.ingest.tables import RawStore
from electricity_battery.live import alerts as alerting
from electricity_battery.live import needs, slots, snapshot
from electricity_battery.live import remote as remotes
from electricity_battery.live.clock import Clock, SystemClock, wait_until
from electricity_battery.live.state import IDLE, KINDS, LiveStore, choose
from electricity_battery.monitoring import notices
from electricity_battery.monitoring import run as monitoring
from electricity_battery.quality import validate as quality
from electricity_battery.registry import forecaster as fc
from electricity_battery.registry import store as registry

log = logging.getLogger(__name__)

FEATURES_FROM = date(2019, 1, 1)  # the first decision day the recipes train on (D-051)
COMPUTE_BUDGET_S = 20 * 60  # T-252: the morning's own work, waits and downloads left out
DOWNLOAD_BUDGET_S = 45 * 60  # T-290 (D-084): the morning's time spent downloading
ACTOR = "daily flow"
CALIBRATION_WINDOW = 182  # D-069
# D-092: how long a source no model uses may fail before it is a problem.
PATIENCE = timedelta(hours=24)
SNAPSHOT_PENDING = "no-snapshot"  # T-344: a run that had to copy the state file by file
IMAGE_PULL = "image-pull"  # T-288: the workflow could not pull the published image (step 5.3)


@dataclass
class Settings:
    """How a run reaches the world. The defaults are the real ones; the tests replace the
    clock, the sources, the copy of the state and the issues."""

    data_dir: Path
    clock: Clock = field(default_factory=SystemClock)
    clients: Callable[[tuple[str, ...]], pipeline.Clients] | None = None  # None: no download
    remote: remotes.Remote | None = None
    issues: alerting.Issues | None = None
    trigger: str = "manual"
    commit: str = "unknown"
    where: str = "a local run"
    # Step 5.3 (D-082, D-083): the version that runs (`2026-12-22-b2b4df2` in the image,
    # `uv b2b4df2` outside), the image's digest, and whether the workflow could pull the
    # image ("ok" or "failed"; None outside the workflow, where nothing is checked).
    version: str = "unknown"
    image: str | None = None
    image_pull: str | None = None
    features_from: date = FEATURES_FROM
    # The champion's recipes; the tests give small made-up ones (fitting the real three
    # members takes minutes).
    forecasters: Mapping[str, fc.ForecasterRecipe] = field(default_factory=lambda: fc.FORECASTERS)
    recipes: Mapping[str, Recipe] = field(default_factory=lambda: RECIPES)


@dataclass
class StepRecord:
    name: str
    outcome: str  # done, skipped, failed
    seconds: float
    detail: str


class Run:
    """One run of a slot: its steps, problems and record."""

    def __init__(self, settings: Settings, slot: str | None) -> None:
        self.s = settings
        self.clock = settings.clock
        self.started = self.clock.now()
        self.slot = slot
        self.day = slots.today(self.started)
        self.store = RawStore(settings.data_dir)
        self.live = LiveStore(settings.data_dir)
        self.steps: list[StepRecord] = []
        self.problems: dict[str, str] = {}
        self.checked: set[str] = set()
        # Step 6.2 (D-089, D-090): what the monitoring warns of. Not problems of the run.
        self.warnings: dict[str, str] = {}
        # D-092: what failed or is late in sources no model uses: key -> detail, and then
        # key -> since when, in the record. Not a problem until it lasts over a day.
        self.delays: dict[str, str] = {}
        self.pending: dict[str, dict[str, str]] = {}
        self._needed: frozenset[str] | None = None
        self.waited = 0.0
        # D-084: the time spent downloading (answers and retries of the sources), and from
        # which sources; neither is the run's own work.
        self.downloading = 0.0
        self.downloaded_from: set[str] = set()
        self.versions: dict[str, Any] = {}
        self.data_version: str | None = None
        # What this run already validated and built, for the retries that download nothing
        # new: (first, check_to, sources) of each validation, and the last clean table.
        self.validated: set[tuple[date, date, tuple[str, ...]]] = set()
        self.table: pl.DataFrame | None = None
        self.serious = 0
        self.pulled = remotes.Transfer()
        self.pushed = remotes.Transfer()
        # D-099: whether the run started from the snapshot and saved the next one.
        self.snapshot: dict[str, Any] = {"opened": False, "saved": False}
        stamp = self.started.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.run_id = f"{stamp}-{slot or 'none'}-{uuid.uuid4().hex[:6]}"
        if settings.image_pull is not None:
            # T-288: the issue closes on its own once a run is back in the image.
            self.checked.add(IMAGE_PULL)
            if settings.image_pull != "ok":
                self.problems[IMAGE_PULL] = (
                    f"The image of the daily flow could not be pulled on {self.day}: the run "
                    f"used the code of the commit with uv ({settings.version}, step 5.3)"
                )

    # ------------------------------------------------------------ plumbing

    def wait(self, moment: datetime) -> None:
        before = self.clock.now()
        wait_until(self.clock, moment)
        self.waited += max(0.0, (self.clock.now() - before).total_seconds())

    def sleep(self, seconds: float) -> None:
        self.clock.sleep(seconds)
        self.waited += seconds

    def step(self, name: str, action: Callable[[], str | None]) -> bool:
        """Run one step; a failure is recorded, raised as a problem and the run goes on."""
        key = f"step-{name}"
        self.checked.add(key)
        start = wall.perf_counter()
        try:
            detail = action()
            outcome = "skipped" if detail is not None and detail.startswith("skipped") else "done"
            ok = True
        except Exception as error:
            detail = alerting.clean(f"{type(error).__name__}: {error}")
            outcome = "failed"
            ok = False
            self.problems[key] = f"The step {name} failed on {self.day}: {detail}"
            log.exception("step %s failed", name)
        seconds = round(wall.perf_counter() - start, 2)
        self.steps.append(StepRecord(name, outcome, seconds, detail or ""))
        log.info("step %s: %s (%.1f s) %s", name, outcome, seconds, detail or "")
        return ok

    def record(self) -> dict[str, Any]:
        ended = self.clock.now()
        total = (ended - self.started).total_seconds()
        return {
            "run_id": self.run_id,
            "slot": self.slot,
            "trigger": self.s.trigger,
            "commit": self.s.commit,
            "software": {"version": self.s.version, "image": self.s.image},
            "where": self.s.where,
            "decision_day": self.day.isoformat(),
            "started_at": self.started.isoformat(),
            "ended_at": ended.isoformat(),
            "seconds": round(total, 1),
            "waited_seconds": round(self.waited, 1),
            "download_seconds": round(self.downloading, 1),
            "compute_seconds": round(max(0.0, total - self.waited - self.downloading), 1),
            "steps": [s.__dict__ for s in self.steps],
            "problems": dict(sorted(self.problems.items())),
            "warnings": sorted(self.warnings),
            "pending": self.pending,
            "checked": sorted(self.checked),
            "data_version": self.data_version,
            "model_versions": self.versions,
            "plan_used": self.live.choice(self.day + timedelta(days=1)),
            "pulled": {"files": self.pulled.files, "bytes": self.pulled.bytes},
            "snapshot": self.snapshot,
            "pushed": {"files": self.pushed.files, "bytes": self.pushed.bytes},
        }

    # ------------------------------------------------------------ state in and out

    def pull(self) -> str:
        remote = self.s.remote
        if remote is None:
            return "skipped: no copy of the state"
        loose = remotes.Transfer()
        opened = self.open_snapshot(remote)
        for key in remotes.AREAS:
            loose.add(remote.pull(key, self.s.data_dir))
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        for key in needed_artifacts(reg, self.s.data_dir, list(self.s.forecasters)):
            loose.add(remote.pull(key, self.s.data_dir))
        self.pulled.add(loose)
        self.checked |= {"pull-size", "pull-files", SNAPSHOT_PENDING}
        if loose.files > remotes.PULL_FILES:
            detail = f"The run copied {loose.files} files one by one, over {remotes.PULL_FILES}"
            if self.snapshot["opened"]:
                self.problems["pull-files"] = f"{detail}, after opening the snapshot (T-344)"
            else:  # expected once; every day, it is E-102 again
                self.delays[SNAPSHOT_PENDING] = f"{detail}: {opened}"
        if self.pulled.bytes > remotes.PULL_BUDGET:
            self.problems["pull-size"] = (
                f"The run pulled {self.pulled.bytes / 2**20:.0f} MB, over the budget of "
                f"{remotes.PULL_BUDGET / 2**20:.0f} MB (T-251)"
            )
        return f"{self.pulled.files} files, {self.pulled.bytes / 2**20:.1f} MB; {opened}"

    def open_snapshot(self, remote: remotes.Remote) -> str:
        """Start from the snapshot of the state (D-099) if this machine has none of it. It is
        only a shortcut: whatever goes wrong, the areas are copied file by file."""
        if snapshot.has_state(self.s.data_dir):
            return "snapshot not needed"
        try:
            found = remote.pull(snapshot.SNAPSHOT, self.s.data_dir)
            if not (self.s.data_dir / snapshot.SNAPSHOT).exists():
                return "no snapshot"
            count = snapshot.restore(self.s.data_dir)
        except (remotes.RemoteError, snapshot.SnapshotError, OSError) as error:
            log.warning("the snapshot was not used: %s", error)
            return f"snapshot not used: {alerting.clean(str(error))}"
        self.pulled.add(found)
        self.snapshot["opened"] = True
        return f"snapshot of {count} files"

    def save_snapshot(self) -> str:
        """Save the snapshot for the next run, once the loose files are in the copy. Failing
        costs the next run some reads, never this one its plans (test T-343)."""
        remote = self.s.remote
        if remote is None:
            return "skipped: no copy of the state"
        if any(s.name == "push" and s.outcome == "failed" for s in self.steps):
            return "skipped: the state was not pushed whole"
        try:
            count = snapshot.save(self.s.data_dir)
            self.pushed.add(remote.push(self.s.data_dir, snapshot.SNAPSHOT))
        except (remotes.RemoteError, OSError) as error:
            log.warning("the snapshot was not saved: %s", error)
            self.snapshot["error"] = alerting.clean(str(error))
            return f"not saved: {self.snapshot['error']}"
        self.snapshot["saved"] = True
        return f"{count} files"

    def push(self) -> str:
        remote = self.s.remote
        if remote is None:
            return "skipped: no copy of the state"
        for key in (*remotes.AREAS, remotes.ARTIFACTS):
            self.pushed.add(remote.push(self.s.data_dir, key))
        return f"{self.pushed.files} files, {self.pushed.bytes / 2**20:.1f} MB"

    # ------------------------------------------------------------ data

    def refresh(self, first: date, last: date, sources: tuple[str, ...], check_to: date) -> str:
        """Download days `first` to `last` from `sources` (when downloads are on), check
        `first` to `check_to` (critical findings go to the quarantine, D-029) and build the
        clean and feature tables again."""
        parts = []
        changed = True
        if self.s.clients is not None:
            try:
                clients = self.s.clients(sources)
            except SourceError as error:  # a missing ENTSO-E token: Spain goes on (D-076)
                if "entsoe" not in pipeline.source_names(sources):
                    raise
                self.problems["download-entsoe"] = f"Download failed: {error}"
                self.checked.add("download-entsoe")
                sources = tuple(s for s in sources if not s.startswith("entsoe"))
                clients = self.s.clients(sources)
            before = self.clock.now()
            try:
                loaded = pipeline.load(
                    self.store,
                    clients,
                    first,
                    last,
                    sources,
                    now=self.clock.now,
                    skip_unchanged=True,
                )
            finally:
                self.downloading += max(0.0, (self.clock.now() - before).total_seconds())
                self.downloaded_from.update(pipeline.source_names(sources))
            changed = loaded.downloads > 0
            parts.append(f"{loaded.downloads} downloads, {loaded.unchanged} unchanged")
            for item in loaded.failures:
                source = item.split()[0].lower()
                self.trouble(f"download-{source}", source, f"Download failed: {item}")
            for source in pipeline.source_names(sources):
                self.checked.add(f"download-{source}")
        if changed:
            self.validated.clear()
        key = (first, check_to, sources)
        if key not in self.validated:
            result = quality.validate(
                self.store, first, check_to, pipeline.source_names(sources), now=self.clock.now
            )
            self.checked.add("validation")
            due = [f for f in result.critical if not not_due(f, self.clock.now())]
            serious = [f for f in due if not self.can_wait(f)]
            # A day of a source nothing uses that is missing or half there can wait (D-092).
            late = sorted({f"{f.series} {f.delivery_day}" for f in due if f not in serious})
            self.checked.add("data-incomplete-unused")
            self.delays.pop("data-incomplete-unused", None)
            if late:
                self.delays["data-incomplete-unused"] = "Not whole yet: " + ", ".join(late[:10])
            if serious:
                names = sorted({f"{f.series} {f.delivery_day}" for f in serious})
                self.problems["validation"] = (
                    "Critical findings, left out by the quarantine: " + ", ".join(names[:10])
                )
            self.serious = len(serious)
            self.validated.add(key)
            changed = True
        if changed or self.table is None:
            build = build_clean(self.store, now=self.clock.now())
            self.data_version = build.version
            self.table = build.table
            build_features(self.store, self.s.features_from, self.day)
        gaps = calendar_gaps(
            self.table,
            [first + timedelta(days=k) for k in range((last - first).days + 1)],
            self.clock.now(),
            quality.read_quarantine(self.store),
        )
        self.checked.add("data-late")
        needed = [g for g in gaps if SERIES[g.series].source in self.needed()] if gaps else []
        if needed:
            self.problems["data-late"] = "; ".join(g.line() for g in needed[:5])
        self.checked.add("data-late-unused")
        if spare := [g for g in gaps if g not in needed]:
            self.delays["data-late-unused"] = "; ".join(g.line() for g in spare[:5])
        else:
            self.delays.pop("data-late-unused", None)
        parts.append(f"data {self.data_version}, {self.serious} critical findings")
        return ", ".join(parts)

    # ------------------------------------------------------------ plans

    def safety_plan(self, delivery_day: date) -> str:
        """The plan of the 7-day mean (D-063, D-074), made as soon as its prices are known:
        the evening two days before, or the morning before if that evening failed."""
        key = "plan-safety"
        self.checked.add(key)
        if self.live.plan("safety", delivery_day) is not None:
            return f"skipped: the safety plan of {delivery_day} exists"
        if self.clock.now() >= slots.deadline(delivery_day):
            return f"skipped: too late for {delivery_day}"
        table = read_clean(self.store).table
        periods = day_periods(delivery_day)
        try:
            prices = recent_mean_prices(table, periods, "fallback", 7)
        except BaselineError as error:
            self.problems[key] = f"No safety plan for {delivery_day}: {error}"
            raise
        rows = plan_rows(prices.rename({"price": "forecast_price"}))
        self.live.save_plan(
            "safety",
            delivery_day,
            rows,
            self.clock.now(),
            {"strategy": "mean7", "data_version": self.data_version or ""},
        )
        return f"safety plan of {delivery_day} made"

    def forecast_plan(self, plan: str) -> str:
        """The champion's forecast and plan of `plan` for tomorrow (D-067: the battery is
        planned on the point forecast)."""
        delivery_day = self.day + timedelta(days=1)
        if self.live.plan(plan, delivery_day) is not None:
            return f"skipped: the {plan} plan of {delivery_day} exists"
        data = backtest.load_data(self.store)
        rows = backtest.prediction_rows(data, self.day, plan)
        if rows.is_empty():
            raise fc.RegistryError(f"no rows to forecast on {self.day} ({plan})")
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        promoted = judge_new_version(reg, plan, self.day, rows)
        champion_version = reg.alias(plan, registry.CHAMPION)
        if champion_version is None:
            raise fc.RegistryError(f"the {plan} plan has no champion")
        champion = reg.load(plan, alias=registry.CHAMPION)
        raw = champion.predict(rows)
        known = as_of(data.history, slots.plan_hour(self.day, plan), [OMIE_ES.name])
        forecast = calibrated(raw, self.live.forecasts(plan), known, delivery_day)
        made_at = self.clock.now()
        if made_at >= slots.deadline(delivery_day):
            raise TimeoutError(f"the {plan} plan of {delivery_day} would be made after 12:00")
        meta = {
            "plan": plan,
            "decision_day": self.day.isoformat(),
            "model_version": str(champion_version),
            "data_version": data.version,
        }
        self.live.save_forecast(plan, delivery_day, forecast, meta)
        self.live.save_plan(
            plan,
            delivery_day,
            plan_rows(
                forecast.select(
                    "delivery_day",
                    "delivery_start",
                    "resolution_min",
                    forecast_price=pl.col("prediction"),
                )
            ),
            made_at,
            meta,
        )
        self.versions[plan] = {"champion": champion_version, "new": promoted}
        return f"{plan} plan of {delivery_day} made with version {champion_version}"

    def plan_with_retries(
        self, plan: str, last_try: datetime, sources: tuple[str, ...], check_to: date
    ) -> str:
        """Make `plan` once its inputs are known, downloading again every 5 minutes until
        `last_try` (D-031 for the official plan)."""
        key = f"plan-{plan}"
        self.checked.add(key)
        delivery_day = self.day + timedelta(days=1)
        if self.live.plan(plan, delivery_day) is not None:
            return f"skipped: the {plan} plan of {delivery_day} exists"
        while True:
            self.refresh(self.day - timedelta(days=1), delivery_day, sources, check_to)
            missing = missing_at(
                self.table if self.table is not None else read_clean(self.store).table,
                self.day,
                plan,
            )
            if not missing:
                return self.forecast_plan(plan)
            if self.clock.now() + timedelta(minutes=slots.RETRY_MINUTES) > last_try:
                self.problems[key] = (
                    f"No {plan} plan for {delivery_day}: still missing at "
                    f"{slots.madrid(self.clock.now()):%H:%M}: {', '.join(missing)}"
                )
                return f"not made: missing {', '.join(missing)}"
            self.sleep(slots.RETRY_MINUTES * 60)

    def border_capacity(self, delivery_day: date) -> str:
        """Which capacity of the French border the official plan of `delivery_day` sees
        (D-076): the offered one, or the forecast one with a warning while it is late."""
        key = "fr-capacity"
        self.checked.add(key)
        at = decision_time(self.day, "official")
        table = self.table if self.table is not None else read_clean(self.store).table
        seen = border_capacity(table, delivery_day, at)
        if seen.source != "offered":
            self.trouble(key, "entsoe", seen.message)
        return f"{seen.source or 'none'}: {seen.values.height} periods"

    def choose(self, delivery_day: date) -> str:
        """Record which plan the battery uses (D-074)."""
        plans = {kind: self.live.plan(kind, delivery_day) for kind in KINDS}
        kind, reason = choose(plans, slots.deadline(delivery_day))
        self.live.save_choice(
            delivery_day, {"delivery_day": delivery_day.isoformat(), "used": kind, "reason": reason}
        )
        self.checked.add("plan-used")
        if kind == IDLE:
            self.problems["plan-used"] = f"The battery has no plan for {delivery_day}: {reason}"
        return f"{delivery_day}: {kind} ({reason})"

    # ------------------------------------------------------------ evening

    def evaluate(self, first: date, last: date) -> str:
        """The euros of every evaluable day from `first` to `last` not evaluated yet."""
        done = []
        table = read_clean(self.store).table
        start = first_live_day(self.live)
        self.checked.add("evaluation-gap")
        edge = first - timedelta(days=1)  # the day that has just left the window
        if start is not None and start <= edge and self.live.evaluation(edge) is None:
            self.problems["evaluation-gap"] = (
                f"{edge} was never evaluated and is now older than the "
                f"{slots.CATCH_UP_DAYS} days the flow recovers"
            )
        for k in range((last - first).days + 1):
            day = first + timedelta(days=k)
            if start is None or day < start or self.live.evaluation(day) is not None:
                continue
            try:
                actual = actual_prices(table, day, day)
            except BaselineError:
                continue
            rows = evaluation_rows(self.live, table, actual, day)
            self.live.save_evaluation(day, rows, {"data_version": self.data_version or ""})
            done.append(day.isoformat())
        return f"evaluated {', '.join(done) or 'nothing new'}"

    def register(self, plan: str, decision_day: date) -> str:
        """Fit and register the version of `decision_day`, the evening before it (D-060,
        test T-255)."""
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        if version_of_day(reg, plan, decision_day) is not None:
            return f"skipped: {plan} version of {decision_day} exists"
        data = backtest.load_data(self.store)
        schema_rows = backtest.prediction_rows(data, decision_day - timedelta(days=1), plan)
        previous = (
            reg.load(plan, alias=registry.CHAMPION)
            if reg.alias(plan, registry.CHAMPION) is not None
            else None
        )
        made = fc.fit(
            data,
            self.s.forecasters[plan],
            decision_day,
            self.s.recipes,
            previous,
            schema_rows=schema_rows,
        )
        version = reg.register(made, data_version=data.version, commit=self.s.commit)
        self.versions.setdefault(plan, {})["registered"] = version
        return f"{plan} version {version} of {decision_day} ({made.describe()['parts']})"

    def cleanup(self) -> str:
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        removed = []
        for plan in self.s.forecasters:
            places = {
                v: artifact_key(m.source, self.s.data_dir) for v, m in reg.versions(plan).items()
            }
            for version in reg.cleanup(plan, self.day):
                removed.append(f"{plan} {version}")
                key = places.get(version)
                if key and self.s.remote is not None:
                    self.s.remote.delete(key)
        return f"removed {', '.join(removed) or 'nothing'}"

    def watch(self, first: date, last: date) -> list[date]:
        """The live days from `first` to `last` with an evaluation: the ones to watch."""
        start = first_live_day(self.live)
        days = [first + timedelta(days=k) for k in range((last - first).days + 1)]
        return [
            d
            for d in days
            if start is not None and d >= start and self.live.evaluation(d) is not None
        ]

    def metrics(self, first: date, last: date) -> str:
        """The scores of the evaluated days and their means over 7 and 28 days (D-086,
        D-087, step 6.1)."""
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        recipes = {}
        for plan in self.s.forecasters:
            version = reg.alias(plan, registry.CHAMPION)
            recipes[plan] = reg.tags(plan, version)["recipe_spec"] if version is not None else None
        table = read_clean(self.store).table
        return monitoring.save_metrics(self.s.data_dir, table, self.watch(first, last), recipes)

    def drift(self, first: date, last: date) -> str:
        """The drift of the champion's inputs on the evaluated days (D-088, step 6.1)."""
        reg = registry.Registry(self.s.data_dir, actor=ACTOR)
        schemas = {
            plan: reg.load(plan, alias=registry.CHAMPION).schema
            if reg.alias(plan, registry.CHAMPION) is not None
            else None
            for plan in self.s.forecasters
        }
        rows = pl.read_parquet(features_path(self.store))
        return monitoring.save_drift(self.s.data_dir, rows, self.watch(first, last), schemas)

    def watched(self, first: date, last: date) -> str:
        """Whether every evaluated day has been watched (test T-316). When a step of the
        monitoring has just failed its own issue says so: one cause, one e-mail."""
        if {"step-metrics", "step-drift"} & self.problems.keys():
            return "skipped: a step of the monitoring failed, and its issue says so"
        return monitoring.confirm(self.s.data_dir, self.watch(first, last))

    def warn(self) -> str:
        """Whether the model or its margin deserve a warning (D-089, D-090, step 6.2)."""
        self.warnings, judged = notices.active(self.s.data_dir)
        self.checked |= judged
        return f"active: {', '.join(sorted(self.warnings)) or 'none'}"

    # ------------------------------------------------------------ what can wait (D-092)

    def needed(self) -> frozenset[str]:
        """The sources behind the champions' inputs (test T-319): all of them when there is
        no champion to ask, or it cannot be read."""
        if self._needed is None:
            reg = registry.Registry(self.s.data_dir, actor=ACTOR)
            found: set[str] = set()
            try:
                for plan in self.s.forecasters:
                    if reg.alias(plan, registry.CHAMPION) is None:
                        return frozenset(pipeline.SOURCES)
                    found |= needs.sources_of(reg.load(plan, alias=registry.CHAMPION).schema)
            except Exception:  # whatever is wrong with the model, the download goes on
                log.exception("the champions could not be read: every source counts as needed")
                found = set(pipeline.SOURCES)
            self._needed = frozenset(found)
        return self._needed

    def can_wait(self, finding: quality.Finding) -> bool:
        """Whether a finding is only a day missing (R-16) or without all its periods (R-20)
        of a source no model uses. A wrong value never waits."""
        if finding.rule not in ("R-16", "R-20"):
            return False
        sources = {s.source for s in SERIES.values() if s.checked_as == finding.series}
        return bool(sources) and sources.isdisjoint(self.needed())

    def trouble(self, key: str, source: str, detail: str) -> None:
        """A failure of `source`: a problem at once if a model needs it, or something that
        can wait."""
        if source in self.needed():
            self.problems[key] = detail
        else:
            self.delays[key] = detail

    def settle(self) -> str:
        """What can wait, with since when (from the records of the runs before): over a day
        without a good download it becomes a problem (test T-318)."""
        now = self.clock.now()
        before = sorted(self.live.runs(), key=lambda r: str(r.get("started_at", "")), reverse=True)
        for key, detail in sorted(self.delays.items()):
            last = next((r for r in before if key in r.get("checked", ())), {})
            since = last.get("pending", {}).get(key, {}).get("since", now.isoformat())
            self.pending[key] = {"since": since, "detail": alerting.clean(detail)}
            if now - datetime.fromisoformat(since) > PATIENCE:
                self.problems[key] = f"{detail} (failing since {since[:16]} UTC)"
        waiting = sorted(self.pending.keys() - self.problems.keys())
        return f"waiting: {', '.join(waiting) or 'nothing'}"

    def evening_done(self) -> bool:
        """Whether an evening run of this day already ended with nothing left to do: no
        problem, no failed step and nothing waiting (test T-320)."""
        return any(
            r.get("slot") == slots.EVENING
            and r.get("decision_day") == self.day.isoformat()
            and "pending" in r  # a record of before D-092 does not say what was left
            and not r["problems"]
            and not r["pending"].keys() - {SNAPSHOT_PENDING}
            and all(s["outcome"] != "failed" for s in r["steps"])
            for r in self.live.runs()
        )

    def alert(self) -> str:
        if self.s.issues is None:
            return "skipped: no issues to write to"
        done = alerting.sync(
            self.s.issues,
            self.problems,
            # What waits is not fixed: an issue already open on it stays as it is.
            self.checked - self.pending.keys(),
            self.s.where,
            self.warnings,
        )
        return (
            f"opened {done.opened or 'none'}, commented {done.commented or 'none'}, "
            f"closed {done.closed or 'none'}"
        )


# ---------------------------------------------------------------- the slots


def morning(r: Run) -> None:
    d = r.day
    tomorrow = d + timedelta(days=1)
    r.step("pull", r.pull)
    r.step(
        "data",
        lambda: r.refresh(d - timedelta(days=slots.CATCH_UP_DAYS), tomorrow, pipeline.SOURCES, d),
    )
    r.step("safety", lambda: r.safety_plan(tomorrow))
    r.wait(slots.plan_hour(d, "fallback"))
    r.step(
        "fallback",
        lambda: r.plan_with_retries(
            "fallback", slots.at(d, slots.FALLBACK_LAST_TRY), pipeline.SOURCES, d
        ),
    )
    r.wait(slots.plan_hour(d, "official"))
    r.step(
        "official",
        lambda: r.plan_with_retries(
            "official",
            slots.at(d, slots.OFFICIAL_LAST_TRY),
            ("esios", pipeline.ENTSOE_OFFICIAL),
            tomorrow,
        ),
    )
    r.step("fr-capacity", lambda: r.border_capacity(tomorrow))
    r.step("choose", lambda: r.choose(tomorrow))
    compute = (r.clock.now() - r.started).total_seconds() - r.waited - r.downloading
    r.checked.add("compute-time")
    if compute > COMPUTE_BUDGET_S:
        r.problems["compute-time"] = (
            f"The morning's own work took {compute / 60:.0f} min, over {COMPUTE_BUDGET_S // 60}"
            " (waits and downloads left out)"
        )
    r.checked.add("download-time")
    if r.downloading > DOWNLOAD_BUDGET_S:
        r.problems["download-time"] = (
            f"The morning spent {r.downloading / 60:.0f} min downloading, over "
            f"{DOWNLOAD_BUDGET_S // 60} (from {', '.join(sorted(r.downloaded_from))})"
        )


def evening(r: Run) -> None:
    d = r.day
    r.step("pull", r.pull)
    # GitHub's crons arrive hours after the clock's run (E-074): with the work done, they
    # would only download again, with one more chance to fail (D-092).
    if r.s.trigger in slots.ON_SCHEDULE and r.evening_done():
        r.steps.append(StepRecord("evening", "skipped", 0.0, f"the evening of {d} is done"))
        return
    r.step(
        "data",
        lambda: r.refresh(
            d - timedelta(days=slots.CATCH_UP_DAYS),
            d + timedelta(days=1),
            pipeline.SOURCES,
            d + timedelta(days=1),
        ),
    )
    r.step(
        "evaluate",
        lambda: r.evaluate(d - timedelta(days=slots.CATCH_UP_DAYS - 1), d + timedelta(days=1)),
    )
    r.step("safety", lambda: r.safety_plan(d + timedelta(days=2)))
    for plan in r.s.forecasters:
        r.step(f"register-{plan}", partial(r.register, plan, d + timedelta(days=1)))
    r.step("cleanup", r.cleanup)
    # Last, so a failure here leaves the plans, the evaluations and the refits done (T-304).
    first, last = d - timedelta(days=slots.CATCH_UP_DAYS - 1), d + timedelta(days=1)
    r.step("metrics", lambda: r.metrics(first, last))
    r.step("drift", lambda: r.drift(first, last))
    r.step("warnings", r.warn)
    r.step("watched", lambda: r.watched(first, last))


def run(settings: Settings, slot: str | None = None) -> dict[str, Any]:
    """Run the slot of the clock's time (or `slot`), push the state back, write the record
    and the issues; returns the record."""
    now = settings.clock.now()
    chosen = slot or slots.slot_at(now)
    r = Run(settings, chosen)
    if chosen is None:
        # GitHub's crons can arrive hours late, between two slots. The run changes nothing,
        # but the page is built after it (D-079), and it is made only from the saved state.
        r.step("pull", r.pull)
        r.steps.append(
            StepRecord("slot", "skipped", 0.0, f"{slots.madrid(now):%H:%M} Madrid is in no slot")
        )
        return r.record()
    if chosen == slots.MORNING:
        if now >= slots.at(r.day, slots.PLAN_DEADLINE):
            r.step("pull", r.pull)
            r.step(
                "data",
                lambda: r.refresh(
                    r.day - timedelta(days=slots.CATCH_UP_DAYS), r.day, pipeline.SOURCES, r.day
                ),
            )
            r.steps.append(StepRecord("plans", "skipped", 0.0, "after 12:00: no plan"))
        else:
            morning(r)
    else:
        evening(r)
    r.step("waiting", r.settle)
    r.step("alerts", r.alert)
    record = r.record()
    r.live.save_run(r.run_id, record)
    r.step("push", r.push)
    r.step("snapshot", r.save_snapshot)
    record = r.record()
    r.live.save_run(r.run_id, record)
    if settings.remote is not None:
        settings.remote.push(settings.data_dir, f"live/runs/{r.run_id}.json")
    return record


# ---------------------------------------------------------------- helpers


def not_due(finding: quality.Finding, now: datetime) -> bool:
    """A missing day (R-16) whose calendar hour has not come yet: expected, no warning."""
    if finding.rule != "R-16" or finding.delivery_day is None:
        return False
    hours = [
        s.known_at(finding.delivery_day) for s in SERIES.values() if s.checked_as == finding.series
    ]
    return bool(hours) and min(hours) > now


def day_periods(day: date) -> pl.DataFrame:
    """Every day-ahead period of the Madrid day `day`: delivery_day, delivery_start (UTC)
    and resolution_min (hours before 1 October 2025, quarters after)."""
    minutes = timeutil.market_resolution_minutes(day)
    starts = pl.datetime_range(
        timeutil.day_start_utc(day),
        timeutil.day_end_utc(day),
        interval=f"{minutes}m",
        closed="left",
        time_unit="us",
        time_zone="UTC",
        eager=True,
    )
    return pl.DataFrame({"delivery_start": starts}).select(
        pl.lit(day).alias("delivery_day"),
        "delivery_start",
        pl.lit(minutes, dtype=pl.Int16).alias("resolution_min"),
    )


def plan_rows(prices: pl.DataFrame) -> pl.DataFrame:
    """A battery plan for each delivery day of `prices` (columns delivery_day,
    delivery_start, resolution_min, forecast_price), with what it expects to earn."""
    parts = []
    for _, part in prices.sort("delivery_start").group_by("delivery_day", maintain_order=True):
        dt = float(part["resolution_min"][0]) / 60.0
        made = optimise(part["forecast_price"].to_numpy(), dt, REFERENCE)
        parts.append(
            part.with_columns(
                charge_mw=pl.Series(made.charge),
                discharge_mw=pl.Series(made.discharge),
                stored_mwh=pl.Series(made.stored),
                planned_euros=pl.lit(made.euros),
            )
        )
    return pl.concat(parts)


def calibrated(
    raw: pl.DataFrame, history: pl.DataFrame, known: pl.DataFrame, day: date
) -> pl.DataFrame:
    """The champion's forecast with its levels recalibrated on the past forecasts of the
    plan (D-054, window of D-069); the raw levels stay for the next days' calibration."""
    past = pl.DataFrame()
    if history.height:
        prices = known.select("delivery_start", known_price=pl.col("value"))
        past = history.drop("known_price", strict=False).join(
            prices, on="delivery_start", how="inner"
        )
    if past.height == 0:
        done = raw.with_columns(pl.lit(False).alias(calibrate.CALIBRATED))
    else:
        done, _ = calibrate.calibrate_day(day, raw, past, CALIBRATION_WINDOW)
    levels = list(probabilistic.COLUMNS)
    return raw.with_columns(
        *[done[c].alias(f"calibrated_{c}") for c in levels],
        done[calibrate.CALIBRATED].alias(calibrate.CALIBRATED),
    )


def judge_new_version(reg: registry.Registry, plan: str, day: date, rows: pl.DataFrame) -> str:
    """Put the version fitted for `day` through the gates of D-061, once."""
    version = version_of_day(reg, plan, day)
    if version is None:
        return "no new version"
    if any(m.get("to") == version for m in reg.moves(plan)):
        return f"version {version} already judged"
    result = registry.auto_promote(reg, plan, version, rows)
    return f"version {version}: {result.action}"


def version_of_day(reg: registry.Registry, plan: str, day: date) -> int | None:
    found = [
        v for v, m in reg.versions(plan).items() if m.tags.get("decision_day") == day.isoformat()
    ]
    return max(found) if found else None


def artifact_key(source: str, data_dir: Path) -> str | None:
    """The folder of a version's files relative to the data folder, or None."""
    path = Path(source.removeprefix("file://"))
    try:
        return path.resolve().relative_to(data_dir.resolve()).as_posix() + "/"
    except ValueError:
        return None


def needed_artifacts(reg: registry.Registry, data_dir: Path, plans: list[str]) -> list[str]:
    """The registry files a run needs: the champion's and the challenger's, and the newest
    version of each plan (the one the morning judges)."""
    keys = []
    for plan in plans:
        found = reg.versions(plan)
        wanted = {reg.alias(plan, registry.CHAMPION), reg.alias(plan, registry.CHALLENGER)}
        if found:
            wanted.add(max(found))
        for version in sorted(v for v in wanted if v is not None and v in found):
            key = artifact_key(found[version].source, data_dir)
            if key:
                keys.append(key)
    return keys


def first_live_day(live: LiveStore) -> date | None:
    """The first delivery day the flow could plan: the first whose deadline (12:00 the day
    before) came after the flow's first run started."""
    runs = live.runs()
    if not runs:
        return None
    started = min(datetime.fromisoformat(r["started_at"]) for r in runs)
    day = slots.today(started) + timedelta(days=1)
    return day if started < slots.deadline(day) else day + timedelta(days=1)


def evaluation_rows(
    live: LiveStore, table: pl.DataFrame, actual: pl.DataFrame, day: date
) -> pl.DataFrame:
    """The euros of a delivery day: every stored plan, the plan used, the baselines and the
    ceiling, with the forecast errors of each plan's forecast (step 6.1 builds on these)."""
    plans = {kind: live.plan(kind, day) for kind in KINDS}
    used, reason = choose(plans, slots.deadline(day))
    if live.choice(day) is None:
        live.save_choice(day, {"delivery_day": day.isoformat(), "used": used, "reason": reason})
    base = run_baselines(table, day, day, "official")
    best = float(base.days.filter(pl.col("strategy") == "perfect_foresight")["euros"][0])
    prices = actual.sort("delivery_start")["price"].to_numpy()
    rows: list[dict[str, Any]] = []
    for kind, found in plans.items():
        if found is None:
            continue
        part = found.rows.sort("delivery_start")
        if (
            part["delivery_start"].to_list()
            != actual.sort("delivery_start")["delivery_start"].to_list()
        ):
            raise ValueError(f"the {kind} plan of {day} does not cover the day's periods")
        dt = float(part["resolution_min"][0]) / 60.0
        euros = settle(prices, part["charge_mw"].to_numpy(), part["discharge_mw"].to_numpy(), dt)
        error = np.abs(part["forecast_price"].to_numpy() - prices)
        weights = part["resolution_min"].to_numpy() / 60.0
        rows.append(
            {"strategy": kind, "euros": euros, "mae": float(np.average(error, weights=weights))}
        )
    found_used = next((r for r in rows if r["strategy"] == used), None)
    rows.append(
        {
            "strategy": "used",
            "euros": found_used["euros"] if found_used else 0.0,
            "mae": found_used["mae"] if found_used else None,
            "used": used,
        }
    )
    for record in base.days.iter_rows(named=True):
        rows.append({"strategy": record["strategy"], "euros": record["euros"], "mae": None})
    frame = pl.DataFrame(
        rows,
        schema={"strategy": pl.String, "euros": pl.Float64, "mae": pl.Float64, "used": pl.String},
    )
    return frame.with_columns(
        delivery_day=pl.lit(day),
        max_euros=pl.lit(best),
        capture_rate=pl.col("euros") / best if best > 1e-9 else pl.lit(None, pl.Float64),
    ).select("delivery_day", "strategy", "euros", "max_euros", "capture_rate", "mae", "used")
