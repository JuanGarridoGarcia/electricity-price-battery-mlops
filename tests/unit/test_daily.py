"""Tests of the daily flow of step 5.1 (D-070 to D-075): T-239 to T-243, T-245 to T-248,
T-251 to T-254, T-256, T-339, T-340, T-363 and T-364. A made-up world (`live_samples`): fake
sources that publish at their calendar hours on a fake clock, small made-up forecasters, the
state in a folder.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery.backtest.engine import load_data, prediction_rows
from electricity_battery.backtest.recipes import Expanding
from electricity_battery.battery.baselines import run_baselines
from electricity_battery.battery.optimiser import plan_days
from electricity_battery.clean.table import read_clean
from electricity_battery.cli import main
from electricity_battery.features.catalogue import FEATURES
from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import Response, SourceError
from electricity_battery.ingest.tables import RawStore
from electricity_battery.live import alerts, commands, daily, needs, remote, slots, state
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import notices
from electricity_battery.monitoring import store as monitored
from electricity_battery.monitoring.commands import report as commands_report
from electricity_battery.monitoring.drift import watched
from electricity_battery.monitoring.health import health
from electricity_battery.monitoring.store import MonitoringStore
from electricity_battery.public import build
from electricity_battery.quality.validate import read_quarantine
from electricity_battery.registry.forecaster import FORECASTERS, signature_columns
from electricity_battery.registry.store import CHAMPION, Registry
from tests.unit import live_samples as ls
from tests.unit.ingest_samples import omie_file
from tests.unit.registry_samples import Shifted
from tests.unit.registry_samples import recipes as made_up_recipes
from tests.unit.watch_samples import save_days, table_of, verdict

D = ls.DAY
TOMORROW = ls.TOMORROW
YESTERDAY = D - timedelta(days=1)


@pytest.fixture(autouse=True)
def _own_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The made-up history up to the evening before the day before the tests."""
    folder = tmp_path_factory.mktemp("world") / "data"
    ls.build_world(folder, D - timedelta(days=2))
    return folder


@pytest.fixture
def data_dir(world: Path, tmp_path: Path) -> Path:
    return ls.copy_world(world, tmp_path / "data")


def run_at(
    data_dir: Path,
    moment: tuple[date, int, int],
    holds: ls.Holds | None = None,
    **changes: object,
) -> dict[str, Any]:
    clock = ls.FakeClock(ls.madrid(*moment))
    settings = ls.settings(data_dir, clock, ls.World(clock, holds), **changes)  # type: ignore[arg-type]
    return daily.run(settings)


def evening(data_dir: Path, day: date, **changes: Any) -> dict[str, Any]:
    return run_at(data_dir, (day, 16, 5), **changes)


def morning(data_dir: Path, day: date, **changes: Any) -> dict[str, Any]:
    return run_at(data_dir, (day, 9, 35), **changes)


def outcomes(record: dict[str, Any]) -> dict[str, str]:
    steps = record["steps"]
    assert isinstance(steps, list)
    return {s["name"]: s["outcome"] for s in steps}


def fingerprints(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and "runs" not in p.parts
    }


def a_full_day(data_dir: Path, **changes: Any) -> list[dict[str, Any]]:
    """The evening before, the morning and the evening of D."""
    return [
        evening(data_dir, YESTERDAY, **changes),
        morning(data_dir, D, **changes),
        evening(data_dir, D, **changes),
    ]


# ---------------------------------------------------------------- T-239


# T-239
# T-272 (the public page built from this day)
def test_a_whole_day_from_end_to_end(data_dir: Path, tmp_path: Path) -> None:
    copy = tmp_path / "state"
    issues = ls.FakeIssues()
    records = a_full_day(data_dir, state=copy, issues=issues)
    for record in records:
        assert not record["problems"], record["problems"]
        assert "failed" not in outcomes(record).values()
    live = LiveStore(data_dir)
    for kind in state.KINDS:
        assert live.plan(kind, TOMORROW) is not None, kind
    assert live.plan("safety", TOMORROW + timedelta(days=1)) is not None
    assert (live.choice(TOMORROW) or {})["used"] == "official"
    # The euros of the evaluation are those of steps 4.1 to 4.3, to the cent.
    table = read_clean(RawStore(data_dir)).table
    evaluation = live.evaluation(TOMORROW)
    assert evaluation is not None
    euros = dict(zip(evaluation["strategy"], evaluation["euros"], strict=True))
    official = live.plan("official", TOMORROW)
    assert official is not None
    actual = run_baselines(table, TOMORROW, TOMORROW, "official")
    prices = official.rows.select(
        "delivery_day", "delivery_start", "resolution_min", price="forecast_price"
    )
    paid = actual.plans.filter(pl.col("strategy") == "perfect_foresight").select(
        "delivery_day", "delivery_start", "resolution_min", price="actual_price"
    )
    expected = plan_days(prices, paid).days["euros"][0]
    assert euros["official"] == pytest.approx(expected, abs=0.005)
    assert euros["used"] == pytest.approx(euros["official"], abs=1e-9)
    for row in actual.days.iter_rows(named=True):
        assert euros[row["strategy"]] == pytest.approx(row["euros"], abs=0.005)
    assert evaluation["max_euros"].n_unique() == 1
    assert evaluation["max_euros"][0] == pytest.approx(euros["perfect_foresight"])
    # Every run left its record, here and in the copy.
    assert len(live.runs()) == 3
    assert len(list((copy / "live" / "runs").glob("*.json"))) == 3
    assert not issues.issues
    # T-272: the public page is built from what this real day saved, with its real euros.
    from electricity_battery.public import build as site

    built = site.build(data_dir, tmp_path / "site")
    assert (built.days, built.evaluated) == (1, 1)
    page = json.loads((tmp_path / "site" / "api" / "v1" / "days" / f"{TOMORROW}.json").read_text())
    assert page["plan_used"] == "official"
    assert page["euros"]["used"] == pytest.approx(euros["used"], abs=0.006)
    assert None not in page["periods"]["price"]


# ---------------------------------------------------------------- T-240


# T-240
def test_running_a_slot_again_changes_nothing(data_dir: Path) -> None:
    a_full_day(data_dir)
    live_before = fingerprints(data_dir / "live")
    versions_before = {p: sorted(Registry(data_dir).versions(p)) for p in ls.PAIRS}
    # By hand: a repeat on schedule stops before it starts (T-320).
    again = [morning(data_dir, D, trigger="manual"), evening(data_dir, D, trigger="manual")]
    assert fingerprints(data_dir / "live") == live_before
    assert {p: sorted(Registry(data_dir).versions(p)) for p in ls.PAIRS} == versions_before
    steps = outcomes(again[0])
    for name in ("safety", "fallback", "official"):
        assert steps[name] == "skipped", name
    steps = outcomes(again[1])
    for name in ("safety", "register-official", "register-fallback"):
        assert steps[name] == "skipped", name
    details = [s["detail"] for s in again[1]["steps"]]
    assert "evaluated nothing new" in details


# ---------------------------------------------------------------- T-241


def used(data_dir: Path, day: date = TOMORROW) -> str:
    return str((LiveStore(data_dir).choice(day) or {}).get("used"))


# T-241
def test_without_ree_forecasts_the_fallback_plan_is_used(data_dir: Path) -> None:
    issues = ls.FakeIssues()
    evening(data_dir, YESTERDAY, issues=issues)
    record = morning(data_dir, D, holds=ls.Holds(ree={TOMORROW}), issues=issues)
    assert used(data_dir) == "fallback"
    assert LiveStore(data_dir).plan("official", TOMORROW) is None
    assert "plan-official" in record["problems"]
    assert "plan-official" in issues.open_issues()
    # It retried every 5 minutes until 11:30, then gave up.
    official = next(s for s in record["steps"] if s["name"] == "official")
    assert "missing" in official["detail"]


# T-241
def test_without_gas_the_safety_plan_is_used(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    record = morning(data_dir, D, holds=ls.Holds(gas={D}))
    assert used(data_dir) == "safety"
    reason = (LiveStore(data_dir).choice(TOMORROW) or {})["reason"]
    assert "no official plan" in reason
    assert "no fallback plan" in reason
    assert {"plan-official", "plan-fallback"} <= set(record["problems"])


# T-241
def test_bad_data_goes_to_quarantine_and_the_safety_plan_is_used(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evening(data_dir, YESTERDAY)
    monkeypatch.setattr(ls, "gas_price", lambda day: -50.0 if day == D else 30.0)
    record = morning(data_dir, D)
    assert "validation" in record["problems"]
    assert used(data_dir) == "safety"


# T-241
def test_without_a_morning_run_the_safety_plan_of_the_evening_before_is_used(
    data_dir: Path,
) -> None:
    evening(data_dir, YESTERDAY)
    evening(data_dir, D)
    assert used(data_dir) == "safety"
    evaluation = LiveStore(data_dir).evaluation(TOMORROW)
    assert evaluation is not None
    euros = dict(zip(evaluation["strategy"], evaluation["euros"], strict=True))
    assert euros["used"] == pytest.approx(euros["safety"])


# T-241
def test_with_no_plan_at_all_the_battery_is_idle_and_earns_nothing(data_dir: Path) -> None:
    issues = ls.FakeIssues()
    evening(data_dir, D - timedelta(days=3), issues=issues)  # the flow starts, then stops
    record = evening(data_dir, D, issues=issues)
    assert used(data_dir) == state.IDLE
    evaluation = LiveStore(data_dir).evaluation(TOMORROW)
    assert evaluation is not None
    used_row = evaluation.filter(pl.col("strategy") == "used")
    assert used_row["euros"][0] == 0.0
    assert "plan-used" not in record["problems"]
    morning_record = morning(data_dir, TOMORROW, holds=ls.Holds(gas={TOMORROW}), issues=issues)
    day_after = TOMORROW + timedelta(days=1)
    assert used(data_dir, day_after) == "safety"
    assert "plan-used" not in morning_record["problems"]


# T-241
def test_a_failed_refit_leaves_the_previous_champion_forecasting(data_dir: Path) -> None:
    evening(data_dir, D - timedelta(days=2))
    morning(data_dir, YESTERDAY)
    first = Registry(data_dir).alias("official", CHAMPION)

    class Broken(Shifted):
        def fit(self, train: pl.DataFrame, tuning: object) -> object:  # type: ignore[override]
            raise RuntimeError("the fit broke")

    broken = {"a": Broken("a"), "b": Broken("b", refit_every=7, retune_every=28)}
    record = evening(data_dir, YESTERDAY, recipes=broken)
    assert outcomes(record)["register-official"] == "failed"
    morning(data_dir, D)
    plan = LiveStore(data_dir).plan("official", TOMORROW)
    assert plan is not None
    assert plan.meta["model_version"] == str(first)
    assert used(data_dir) == "official"


# ---------------------------------------------------------------- T-242


# T-242
def test_no_plan_is_made_after_noon(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    record = run_at(data_dir, (D, 11, 55))
    assert outcomes(record).get("plans") is None
    late = run_at(data_dir, (D, 12, 5))
    assert late["slot"] is None  # 12:05 is in no slot: nothing at all happens
    clock = ls.FakeClock(ls.madrid(D, 12, 5))
    record = daily.run(ls.settings(data_dir, clock), slots.MORNING)
    assert outcomes(record)["plans"] == "skipped"
    assert outcomes(record)["data"] == "done"


# T-242
def test_a_plan_made_after_the_deadline_is_never_used() -> None:
    def stored(kind: str, hour: int) -> state.StoredPlan:
        return state.StoredPlan(kind, TOMORROW, ls.madrid(D, hour), pl.DataFrame(), {})

    deadline = slots.deadline(TOMORROW)
    kind, reason = state.choose({"official": stored("official", 12)}, deadline)
    assert kind == state.IDLE
    assert "after the deadline" in reason
    kind, _ = state.choose(
        {"official": stored("official", 12), "safety": stored("safety", 11)}, deadline
    )
    assert kind == "safety"


# ---------------------------------------------------------------- T-243


# T-243
def test_lost_days_are_recovered_up_to_seven_days_back(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    later = D + timedelta(days=5)
    record = evening(data_dir, later)
    live = LiveStore(data_dir)
    for k in range(1, 7):
        day = D + timedelta(days=k)
        assert live.evaluation(day) is not None, day
    # The data of the days in between came in too.
    table = read_clean(RawStore(data_dir)).table
    assert table.filter(pl.col("delivery_day") == later)["delivery_day"].len() > 0
    assert "evaluation-gap" not in record["problems"]


# T-243
def test_a_day_older_than_the_window_is_reported(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    record = evening(data_dir, D + timedelta(days=8))
    assert "evaluation-gap" in record["problems"]
    assert LiveStore(data_dir).evaluation(TOMORROW) is None


# ---------------------------------------------------------------- T-245


# T-245
def test_a_late_run_makes_the_plans_of_a_punctual_one(data_dir: Path, tmp_path: Path) -> None:
    evening(data_dir, YESTERDAY)
    other = ls.copy_world(data_dir, tmp_path / "late")
    morning(data_dir, D)
    run_at(other, (D, 10, 40))
    for kind in ("fallback", "official"):
        punctual = LiveStore(data_dir).plan(kind, TOMORROW)
        late = LiveStore(other).plan(kind, TOMORROW)
        assert punctual is not None
        assert late is not None
        assert punctual.rows.equals(late.rows), kind


# ---------------------------------------------------------------- T-246


# T-246
@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        ("2026-12-16T07:35:00+00:00", None),  # winter: 08:35 Madrid
        ("2026-12-16T08:35:00+00:00", slots.MORNING),
        ("2026-12-16T09:20:00+00:00", slots.MORNING),
        ("2026-12-16T14:05:00+00:00", None),  # winter: 15:05 Madrid
        ("2026-12-16T15:05:00+00:00", slots.EVENING),
        ("2026-07-15T07:35:00+00:00", slots.MORNING),  # summer: 09:35 Madrid
        ("2026-07-15T08:35:00+00:00", slots.MORNING),  # 10:35: the morning, already done
        ("2026-07-15T14:05:00+00:00", slots.EVENING),
        ("2026-03-29T07:35:00+00:00", slots.MORNING),  # the day the clocks go forward
        ("2026-10-25T08:35:00+00:00", slots.MORNING),  # the day they go back
        ("2026-10-25T07:35:00+00:00", None),
        ("2026-12-16T11:05:00+00:00", None),  # 12:05 Madrid
    ],
)
def test_only_the_right_hour_acts(utc: str, expected: str | None) -> None:
    from datetime import datetime

    assert slots.slot_at(datetime.fromisoformat(utc)) == expected


# T-246
def test_the_hours_of_the_plans_follow_madrid_on_clock_change_days() -> None:
    spring, autumn = date(2026, 3, 29), date(2026, 10, 25)
    assert slots.plan_hour(spring, "official").hour == 9  # 11:00 CEST is 09:00 UTC
    assert slots.plan_hour(date(2026, 3, 28), "official").hour == 10
    assert slots.plan_hour(autumn, "fallback").hour == 9  # 10:00 CET is 09:00 UTC
    assert slots.deadline(autumn).hour == 10  # 12:00 CEST on 24 October


# ---------------------------------------------------------------- T-247


# T-247
def test_a_relief_run_does_nothing_after_a_morning_that_came(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    morning(data_dir, D)
    before = fingerprints(data_dir / "live")
    relief = run_at(data_dir, (D, 10, 20))
    assert fingerprints(data_dir / "live") == before
    steps = outcomes(relief)
    assert steps["fallback"] == steps["official"] == "skipped"


# T-247
def test_a_relief_run_does_the_morning_that_never_came(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    relief = run_at(data_dir, (D, 10, 20))
    assert not relief["problems"]
    assert used(data_dir) == "official"


# ---------------------------------------------------------------- T-248


# T-248
def test_an_issue_is_opened_once_commented_and_closed_when_fixed() -> None:
    issues = ls.FakeIssues()
    alerts.sync(issues, {"plan-official": "no official plan"}, {"plan-official"}, "run 1")
    alerts.sync(issues, {"plan-official": "no official plan"}, {"plan-official"}, "run 2")
    assert len(issues.issues) == 1
    assert len(issues.issues[1]["comments"]) == 1  # type: ignore[arg-type]
    alerts.sync(issues, {}, {"step-data"}, "run 3")  # another check: the issue stays
    assert issues.issues[1]["state"] == "open"
    alerts.sync(issues, {}, {"plan-official"}, "run 4")
    assert str(issues.issues[1]["state"]) == "closed"
    alerts.sync(issues, {"plan-official": "again"}, {"plan-official"}, "run 5")
    assert len(issues.issues) == 2  # a new problem gets a new issue


# T-248
def test_messages_lose_credentials_and_stay_short() -> None:
    text = alerts.clean("failed with token=abc123 and Authorization: Bearer xyz " + "x" * 500)
    assert "abc123" not in text
    assert "Bearer xyz" not in text
    assert len(text) <= alerts.MAX_DETAIL
    assert "\n" not in alerts.clean("two\nlines")


# T-248
def test_github_issues_are_called_as_the_api_expects(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, object]] = []

    class Answer:
        def __init__(self, body: object) -> None:
            self.body = json.dumps(body).encode()

        def read(self) -> bytes:
            return self.body

        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def urlopen(request: object, timeout: float) -> Answer:
        method, url = request.get_method(), request.full_url  # type: ignore[attr-defined]
        data = request.data  # type: ignore[attr-defined]
        calls.append((method, url, json.loads(data) if data else None))
        assert request.headers["Authorization"] == "Bearer secret-token"  # type: ignore[attr-defined]
        if method == "GET":
            return Answer([{"title": "[daily flow] plan-used", "number": 7},
                           {"title": "something else", "number": 8}])  # fmt: skip
        return Answer({"number": 9})

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    issues = alerts.GitHubIssues("owner/repo", "secret-token")
    assert issues.open_issues() == {"plan-used": 7}
    assert issues.create("plan-official", "body") == 9
    issues.close(7, "fixed")
    methods = [(m, u.removeprefix("https://api.github.com/repos/owner/repo")) for m, u, _ in calls]
    assert methods[1:] == [("POST", "/issues"), ("POST", "/issues/7/comments"),
                           ("PATCH", "/issues/7")]  # fmt: skip
    assert calls[1][2] == {"title": "[daily flow] plan-official", "body": "body"}


# ---------------------------------------------------------------- T-251


# T-251
def test_only_the_listed_areas_move_and_nothing_is_deleted(data_dir: Path, tmp_path: Path) -> None:
    copy = tmp_path / "state"
    a_full_day(data_dir, state=copy)
    tops = {p.relative_to(copy).parts[0] for p in copy.rglob("*") if p.is_file()}
    assert tops <= {"landing", "raw", "quality", "mlflow", "live", "snapshot"}
    assert [p.name for p in (copy / "snapshot").iterdir()] == ["state.tar.gz"]  # D-099
    assert not (copy / "clean").exists()
    assert not (copy / "features").exists()
    # A fresh machine starts from the copy alone and carries on.
    fresh = tmp_path / "fresh"
    record = morning(fresh, TOMORROW, state=copy)
    assert not record["problems"], record["problems"]
    assert used(fresh, TOMORROW + timedelta(days=1)) == "official"
    with pytest.raises(remote.RemoteError):
        remote.FolderRemote(copy).delete("landing/")


# T-251
def test_the_bucket_is_reached_with_sync_and_never_with_delete(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    class Done:
        returncode = 0
        stderr = ""

        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def fake_run(arguments: list[str], **kwargs: object) -> Done:
        calls.append(arguments)
        if arguments[2] == "sync" and arguments[3].startswith("s3://"):
            return Done(f"download: {arguments[3]}a.gz to {tmp_path}/landing/a.gz")
        return Done("")

    bucket = remote.S3Remote("my-bucket", run=fake_run)  # type: ignore[arg-type]
    done = bucket.pull("landing/", tmp_path)
    assert done.files == 1
    assert done.keys == ["landing/a.gz"]
    bucket.pull("mlflow/mlflow.db", tmp_path)
    (tmp_path / "live").mkdir()
    bucket.push(tmp_path, "live/")
    bucket.delete("mlflow/artifacts/1/abc/artifacts/forecaster/")
    with pytest.raises(remote.RemoteError):
        bucket.delete("landing/")
    with pytest.raises(remote.RemoteError):
        bucket.pull("../etc/", tmp_path)
    assert all("--delete" not in c for c in calls)
    assert calls[1][-4:] == ["--exclude", "*", "--include", "mlflow.db"] or "mlflow.db" in calls[1]
    assert calls[3][:3] == ["aws", "s3", "rm"]


# T-339
def test_t339_a_run_between_two_slots_changes_nothing_and_leaves_the_same_page(
    data_dir: Path, tmp_path: Path
) -> None:
    copy = tmp_path / "state"
    evening(data_dir, YESTERDAY, state=copy)  # tomorrow's plan is still to make
    build.build(data_dir, tmp_path / "last")
    saved, page = fingerprints(copy), fingerprints(tmp_path / "last")
    # GitHub's crons come hours late: past midnight, or between the morning and the evening.
    for hour, minute in ((0, 19), (15, 25)):
        fresh, site = tmp_path / f"fresh{hour}", tmp_path / f"site{hour}"
        record = run_at(fresh, (D, hour, minute), state=copy)
        assert record["slot"] is None
        assert outcomes(record) == {"pull": "done", "slot": "skipped"}
        assert not record["problems"]
        assert LiveStore(fresh).plan("official", TOMORROW) is None
        assert fingerprints(copy) == saved
        build.build(fresh, site)
        assert fingerprints(site) == page


# T-340
def test_t340_without_the_saved_state_the_run_fails_and_no_page_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Unreachable(remote.FolderRemote):
        def pull(self, key: str, data_dir: Path) -> remote.Transfer:
            raise remote.RemoteError("the bucket did not answer")

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(commands, "remote_from", lambda target: Unreachable(Path(target)))
    now = ls.madrid(D, 15, 25).isoformat()
    state_folder, site = str(tmp_path / "state"), tmp_path / "site"
    assert main(["daily", "run", "--now", now, "--state", state_folder]) == 1
    assert "failed   pull" in capsys.readouterr().out
    assert main(["site", "build", "--out", str(site)]) == 1
    assert "nothing to publish" in capsys.readouterr().err
    assert not site.exists()


# T-251
def test_a_pull_over_the_budget_raises_a_problem(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = tmp_path / "state"
    evening(data_dir, YESTERDAY, state=copy)
    monkeypatch.setattr(remote, "PULL_BUDGET", 1000)
    record = morning(tmp_path / "fresh", D, state=copy)
    assert "pull-size" in record["problems"]


# ---------------------------------------------------------------- T-252


# T-252
def test_every_run_leaves_its_record(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evening(data_dir, YESTERDAY)
    monkeypatch.setattr(daily, "COMPUTE_BUDGET_S", -1)
    record = morning(data_dir, D, trigger="workflow_dispatch")
    for key in ("run_id", "slot", "trigger", "commit", "decision_day", "started_at",
                "ended_at", "steps", "data_version", "model_versions", "plan_used",
                "waited_seconds", "download_seconds", "compute_seconds"):  # fmt: skip
        assert key in record, key
    assert record["trigger"] == "workflow_dispatch"
    assert record["plan_used"]["used"] == "official"
    assert record["model_versions"]["official"]["champion"] == 1
    assert str(record["data_version"]).startswith("data-")
    assert record["waited_seconds"] > 3600  # 09:35 to 11:00
    assert "compute-time" in record["problems"]
    saved = LiveStore(data_dir).runs()
    assert saved[-1]["run_id"] == record["run_id"]


# ---------------------------------------------------------------- T-290 (D-084)


def slow_morning(
    data_dir: Path,
    issues: ls.FakeIssues,
    first_answer_s: float = 0.0,
    entsoe_failures: int = 0,
    retry_wait_s: float = 0.0,
) -> dict[str, Any]:
    """A morning of D whose sources are slow: the first answer takes `first_answer_s`, and
    the first `entsoe_failures` requests to ENTSO-E fail and are retried after
    `retry_wait_s`. Only downloads move the fake clock: the run's own work takes no time."""
    from dataclasses import replace

    clock = ls.FakeClock(ls.madrid(D, 9, 35))
    world = ls.World(clock)
    answer = world.get
    seen = {"requests": 0, "failed": 0}

    def get(url: str, headers: dict[str, str]) -> Response:
        seen["requests"] += 1
        if seen["requests"] == 1:
            clock.sleep(first_answer_s)
        if url.startswith("https://web-api.tp.entsoe.eu/") and seen["failed"] < entsoe_failures:
            seen["failed"] += 1
            return Response(503, b"")
        return answer(url, headers)

    def clients(sources: tuple[str, ...]) -> pipeline.Clients:
        made = world.clients(sources)
        if made.entsoe is not None:
            made.entsoe.sleep = clock.sleep
            made.entsoe.waits_s = (retry_wait_s,) * 3
        return made

    setattr(world, "get", get)  # noqa: B010 - the clients call world.get
    settings = ls.settings(data_dir, clock, world, issues=issues)
    return daily.run(replace(settings, clients=clients))


# T-290
def test_downloads_have_their_own_limit_and_never_count_as_computing(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    issues = ls.FakeIssues()
    # Two failed requests to ENTSO-E, each retried 24 minutes later: 48 minutes downloading.
    retried = slow_morning(data_dir, issues, entsoe_failures=2, retry_wait_s=24 * 60)
    assert retried["download_seconds"] >= 48 * 60
    assert retried["compute_seconds"] < daily.COMPUTE_BUDGET_S  # retries are no computing
    assert "compute-time" not in retried["problems"]
    message = retried["problems"]["download-time"]
    assert "48 min" in message
    assert "over 45" in message
    assert "entsoe" in message
    assert "esios" in message
    assert "download-time" in issues.open_issues()
    # A slow answer of 30 minutes: under the limit, and still no computing.
    slow = slow_morning(data_dir, issues, first_answer_s=30 * 60)
    assert 30 * 60 <= slow["download_seconds"] < 45 * 60
    assert slow["compute_seconds"] < daily.COMPUTE_BUDGET_S
    assert {"compute-time", "download-time"}.isdisjoint(slow["problems"])
    assert "download-time" not in issues.open_issues()  # closed on its own


# ---------------------------------------------------------------- T-363, T-364 (E-105)


def omie_morning(
    data_dir: Path, issues: ls.FakeIssues, fails: Callable[[str, int], bool]
) -> tuple[dict[str, Any], list[str]]:
    """A morning of D where OMIE answers 503 when `fails(file, times asked before)`, with the
    waits of the real clients on the fake clock; returns the record and the files asked for."""
    from dataclasses import replace

    clock = ls.FakeClock(ls.madrid(D, 9, 35))
    world = ls.World(clock)
    answer = world.get
    asked: list[str] = []

    def get(url: str, headers: dict[str, str]) -> Response:
        if url.startswith("https://www.omie.es/"):
            name = url.rsplit("=", 1)[1]
            asked.append(name)
            if fails(name, asked.count(name) - 1):
                return Response(503, b"")
        return answer(url, headers)

    def clients(sources: tuple[str, ...]) -> pipeline.Clients:
        made = world.clients(sources)
        if made.omie is not None:
            made.omie.files.pacer.sleep = clock.sleep
        return made

    setattr(world, "get", get)  # noqa: B010 - the clients call world.get
    settings = ls.settings(data_dir, clock, world, issues=issues)
    return daily.run(replace(settings, clients=clients)), asked


# T-363
def test_t363_one_error_of_omie_on_a_past_day_is_no_problem(data_dir: Path, tmp_path: Path) -> None:
    evening(data_dir, YESTERDAY)
    calm = ls.copy_world(data_dir, tmp_path / "calm")
    morning(calm, D)
    issues = ls.FakeIssues()
    # The case of 30 December 2026: one 503 to version 2 of the prices of three days before.
    file = f"marginalpdbc_{D - timedelta(days=3):%Y%m%d}.2"

    record, asked = omie_morning(data_dir, issues, lambda name, before: name == file and not before)

    assert asked.count(file) == 2
    assert record["problems"] == {}
    assert "failed" not in outcomes(record).values()
    assert not issues.issues
    assert used(data_dir) == "official"
    for kind in ("fallback", "official"):
        ours, theirs = (LiveStore(d).plan(kind, TOMORROW) for d in (data_dir, calm))
        assert ours is not None
        assert theirs is not None
        assert ours.rows.equals(theirs.rows), kind
    # The wait is time downloading, not the run's own work (D-084).
    assert record["download_seconds"] >= 30
    assert record["compute_seconds"] < 30


# T-364
def test_t364_with_omie_down_the_plans_are_on_time_and_it_warns(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    issues = ls.FakeIssues()

    record, asked = omie_morning(data_dir, issues, lambda name, before: True)

    # Two downloads (the start and the fallback plan): in each, the first file is asked for
    # four times and the others once.
    first, again = D - timedelta(days=slots.CATCH_UP_DAYS), YESTERDAY
    files = [
        f"marginalpdbc_{start + timedelta(days=n):%Y%m%d}.1"
        for start in (first, again)
        for n in [0, 0, 0, *range((TOMORROW - start).days + 1)]
    ]
    assert asked == files
    assert record["download_seconds"] < 10 * 60
    # The prices were already there from the evening before: both plans, at their hour.
    assert used(data_dir) == "official"
    for kind, hour in (("fallback", 10), ("official", 11)):
        plan = LiveStore(data_dir).plan(kind, TOMORROW)
        assert plan is not None
        assert ls.madrid(D, hour) <= plan.made_at <= ls.madrid(D, hour, 10), kind
    assert set(record["problems"]) == {"download-omie"}
    assert "every attempt failed" in record["problems"]["download-omie"]
    assert "download-omie" in issues.open_issues()


# ---------------------------------------------------------------- T-253


# T-253
def test_logs_records_and_issues_hold_no_token_nor_tables(
    data_dir: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    issues = ls.FakeIssues()
    records = [*a_full_day(data_dir, issues=issues),
               morning(data_dir, TOMORROW, holds=ls.Holds(ree={TOMORROW + timedelta(days=1)}),
                       issues=issues)]  # fmt: skip
    text = caplog.text + capsys.readouterr().out + json.dumps(records, indent=1, default=str)
    text += json.dumps(issues.issues, indent=1, default=str)
    assert issues.issues  # something was written
    assert "made-up-token" not in text
    numbers = re.compile(r"-?\d+\.\d+")
    for line in text.splitlines():
        assert len(numbers.findall(line)) < 20, line[:200]


# ---------------------------------------------------------------- T-254


# T-254
def test_the_safety_plan_is_the_7_day_mean_of_step_4_2(data_dir: Path) -> None:
    a_full_day(data_dir)
    table = read_clean(RawStore(data_dir)).table
    base = run_baselines(table, TOMORROW, TOMORROW, "fallback")
    expected = base.plans.filter(pl.col("strategy") == "mean7").sort("delivery_start")
    safety = LiveStore(data_dir).plan("safety", TOMORROW)
    assert safety is not None
    got = safety.rows.sort("delivery_start")
    for column in ("charge_mw", "discharge_mw"):
        assert got[column].to_list() == pytest.approx(expected[column].to_list(), abs=1e-9)
    evaluation = LiveStore(data_dir).evaluation(TOMORROW)
    assert evaluation is not None
    euros = dict(zip(evaluation["strategy"], evaluation["euros"], strict=True))
    assert euros["safety"] == pytest.approx(euros["mean7"], abs=0.005)


# ---------------------------------------------------------------- T-256


def fake_week(
    live: LiveStore, first: date, by_hand: date | None = None, by_clock: bool = False
) -> None:
    for k in range(7):
        day = first + timedelta(days=k)
        live.save_choice(day, {"delivery_day": day.isoformat(), "used": "official"})
        live.save_evaluation(
            day,
            pl.DataFrame({"strategy": ["used"], "euros": [100.0], "capture_rate": [0.9]}),
            {},
        )
        decision = day - timedelta(days=1)
        on_time = "clock" if by_clock and k % 2 else "schedule"  # the clock of D-078 too
        trigger = "workflow_dispatch" if day == by_hand else on_time
        live.save_run(f"r{k}", {"run_id": f"r{k}", "decision_day": decision.isoformat(),
                                "trigger": trigger})  # fmt: skip


# T-256
def test_the_week_report_accepts_seven_days_without_intervention(tmp_path: Path) -> None:
    live = LiveStore(tmp_path)
    fake_week(live, date(2026, 12, 20))
    frame, accepted = commands.report(live, date(2026, 12, 26), 7)
    assert accepted
    assert frame.height == 7
    # Runs started by the clock in AWS (D-078) are on schedule too, mixed with the crons.
    clock = LiveStore(tmp_path / "clock")
    fake_week(clock, date(2026, 12, 20), by_clock=True)
    assert commands.report(clock, date(2026, 12, 26), 7)[1]


# T-256
def test_the_week_report_refuses_a_run_by_hand_or_a_missing_day(tmp_path: Path) -> None:
    live = LiveStore(tmp_path)
    fake_week(live, date(2026, 12, 20), by_hand=date(2026, 12, 23))
    assert not commands.report(live, date(2026, 12, 26), 7)[1]
    # A run started by hand from GitHub's page counts by hand even in a week of the clock.
    mixed = LiveStore(tmp_path / "mixed")
    fake_week(mixed, date(2026, 12, 20), by_hand=date(2026, 12, 24), by_clock=True)
    assert not commands.report(mixed, date(2026, 12, 26), 7)[1]
    other = LiveStore(tmp_path / "other")
    fake_week(other, date(2026, 12, 20))
    assert not commands.report(other, date(2026, 12, 27), 7)[1]  # the 27th is missing


# ---------------------------------------------------------------- T-244 (the seeding)


# T-244
def test_the_seed_takes_only_the_champions_own_runs(tmp_path: Path) -> None:
    from electricity_battery.registry.forecaster import FORECASTERS

    runs = tmp_path / "backtests"

    def a_run(name: str, recipes: list[str], day: date, value: float) -> None:
        folder = runs / name
        (folder / "days").mkdir(parents=True)
        (folder / "spec.json").write_text(json.dumps({"params": {"recipes": recipes}}))
        (folder / "summary.json").write_text("{}")
        pl.DataFrame(
            {"delivery_day": [day], "prediction": [value], "actual": [1.0], "price": [2.0]}
        ).write_parquet(folder / "days" / f"{day}.parquet")

    official = FORECASTERS["official"]
    own = list(official.members)
    a_run(f"{official.name}-official-validation-a", own, date(2025, 11, 23), 50.0)
    a_run(f"{official.name}-official-validation-b", ["other", "members"], date(2025, 11, 23), 9.0)
    a_run(f"{official.name}-official-test-c", own, date(2026, 11, 30), 60.0)
    (runs / f"{official.name}-official-validation-unfinished").mkdir()  # no spec yet
    live = LiveStore(tmp_path / "data")
    done = commands.seed(live, runs)
    assert done == {"official": 2, "fallback": 0}
    seeded = live.forecast("official", date(2025, 11, 23))
    assert seeded is not None
    assert seeded["prediction"].to_list() == [50.0]  # not the run of other members
    assert "actual" not in seeded.columns
    assert "price" not in seeded.columns


# ---------------------------------------------------------------- T-266, T-267: France


def french_forecast(data_dir: Path, day: date) -> pl.DataFrame:
    table = read_clean(RawStore(data_dir)).table
    return table.filter(
        (pl.col("series") == "fr_load_forecast") & (pl.col("delivery_day") == day)
    ).sort("revision", "delivery_start")


# T-267
def test_t267_the_morning_downloads_france_and_keeps_the_early_demand_forecast(
    data_dir: Path,
) -> None:
    evening(data_dir, YESTERDAY)
    clock = ls.FakeClock(ls.madrid(D, 9, 35))
    world = ls.World(clock)
    asked: list[tuple[Any, str]] = []
    real_get = world.get

    def get(url: str, headers: dict[str, str]) -> Any:
        asked.append((clock.now(), url))
        return real_get(url, headers)

    world.get = get  # type: ignore[method-assign]
    record = daily.run(ls.settings(data_dir, clock, world))
    assert not record["problems"], record["problems"]
    assert used(data_dir) == "official"
    # The demand forecast for tomorrow as it was in the morning, before RTE's 11:00
    # revision, known from the project's own download (D-077).
    morning_version = french_forecast(data_dir, TOMORROW)
    assert morning_version["revision"].unique().to_list() == [0]
    assert morning_version.height == 24
    assert max(morning_version["known_at"].to_list()) < ls.madrid(D, 10)
    # The official step asked ENTSO-E again for the offered capacity only.
    late = [u for t, u in asked if "entsoe" in u and t >= ls.madrid(D, 11)]
    assert late
    assert all("documentType=A31" in u for u in late)
    early = [u for t, u in asked if "entsoe" in u and t < ls.madrid(D, 10)]
    assert any("documentType=A65" in u and "processType=A01" in u for u in early)
    # The evening downloads the revision; the morning version stays as it was known.
    evening(data_dir, D)
    both = french_forecast(data_dir, TOMORROW)
    assert both["revision"].unique().sort().to_list() == [0, 1]
    revised = both.filter(pl.col("revision") == 1)
    assert min(revised["known_at"].to_list()) >= ls.madrid(D, 16, 5)
    first = both.filter(pl.col("revision") == 0)
    assert (revised["value"] - first["value"]).unique().to_list() == [ls.FR_LOAD_REVISION]


# T-267
def test_t267_without_entsoe_the_plans_of_spain_are_made(next_day: Path) -> None:
    after = TOMORROW + timedelta(days=1)
    issues = ls.FakeIssues()
    record = morning(next_day, TOMORROW, holds=ls.Holds(down={"entsoe"}), issues=issues)
    live = LiveStore(next_day)
    assert live.plan("fallback", after) is not None
    assert live.plan("official", after) is not None
    assert used(next_day, after) == "official"
    # No model uses it: it waits (D-092, T-318).
    assert "download-entsoe" in record["pending"]
    assert not record["problems"]
    assert not issues.issues
    assert "failed" not in outcomes(record).values()


def test_t267_without_the_entsoe_token_the_plans_of_spain_are_made(data_dir: Path) -> None:
    evening(data_dir, YESTERDAY)
    clock = ls.FakeClock(ls.madrid(D, 9, 35))
    world = ls.World(clock)

    def clients(sources: tuple[str, ...]) -> Any:
        if "entsoe" in pipeline.source_names(sources):
            raise SourceError("ENTSOE_API_TOKEN is not set")
        return world.clients(sources)

    settings = ls.settings(data_dir, clock, world)
    settings.clients = clients
    record = daily.run(settings)
    assert used(data_dir) == "official"
    assert "ENTSOE_API_TOKEN is not set" in record["problems"]["download-entsoe"]
    assert "failed" not in outcomes(record).values()


# T-266
def test_t266_a_late_offered_capacity_waits_and_the_plan_goes_on(next_day: Path) -> None:
    after = TOMORROW + timedelta(days=1)
    record = morning(next_day, TOMORROW, holds=ls.Holds(fr_offered={after}))
    assert used(next_day, after) == "official"
    # No model uses it: it is written down, and it is not a problem (D-092).
    assert "the forecast capacity is used" in record["pending"]["fr-capacity"]["detail"]
    step = next(s for s in record["steps"] if s["name"] == "fr-capacity")
    assert step["detail"].startswith("forecast: 24 periods")
    assert not record["problems"]


# ---------------------------------------------------------------- T-288 (step 5.3)


# T-288
def test_each_run_names_its_version_and_a_failed_pull_is_a_problem(
    data_dir: Path, tmp_path: Path
) -> None:
    from dataclasses import replace

    from electricity_battery.public import build as site

    issues = ls.FakeIssues()
    digest = "ghcr.io/juangarridogarcia/electricity-price-battery-mlops@sha256:" + "a" * 64

    def late_morning(minute: int, **software: Any) -> dict[str, Any]:
        clock = ls.FakeClock(ls.madrid(D, 12, minute))  # after 12:00: data only, no plan
        settings = ls.settings(data_dir, clock, ls.World(clock), issues=issues)
        return daily.run(replace(settings, **software), "morning")

    # The workflow could not pull the image: the run goes on with uv and says so.
    fell_back = late_morning(30, version="uv b2b4df2", image_pull="failed")
    assert set(fell_back["problems"]) == {daily.IMAGE_PULL}
    assert fell_back["software"] == {"version": "uv b2b4df2", "image": None}
    assert daily.IMAGE_PULL in issues.open_issues()
    # Back in the image: the issue closes on its own.
    in_image = late_morning(40, version="2026-12-22-b2b4df2", image=digest, image_pull="ok")
    assert not in_image["problems"]
    assert in_image["software"] == {"version": "2026-12-22-b2b4df2", "image": digest}
    assert daily.IMAGE_PULL not in issues.open_issues()
    # A local run (no workflow) neither opens nor closes it.
    issues.create(daily.IMAGE_PULL, "left open on purpose")
    late_morning(50)
    assert daily.IMAGE_PULL in issues.open_issues()
    # The report shows the versions that ran for each day, and the page the last one.
    frame, _ = commands.report(LiveStore(data_dir), D + timedelta(days=1), 1)
    assert frame["versions"].to_list() == ["2026-12-22-b2b4df2, uv b2b4df2"]
    site.build(data_dir, tmp_path / "site", allow_empty=True)
    page = (tmp_path / "site" / "index.html").read_text()
    assert "Made by the version" not in page  # the last run (local) names no version
    late_morning(55, version="2026-12-22-b2b4df2", image=digest, image_pull="ok")
    site.build(data_dir, tmp_path / "site", allow_empty=True)
    page = (tmp_path / "site" / "index.html").read_text()
    assert (
        'Made by the version <a href="https://github.com/JuanGarridoGarcia/'
        'electricity-price-battery-mlops/commit/b2b4df2">2026-12-22-b2b4df2</a>'
    ) in page
    assert "sha256" not in page


# ---------------------------------------------------------------- T-304 (step 6.1)


# T-304
# T-299
# T-305
def test_the_evening_watches_its_days_and_a_failure_there_stops_nothing_else(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    issues = ls.FakeIssues()
    evening(data_dir, YESTERDAY, issues=issues)
    morning(data_dir, D, issues=issues)

    def broken(*args: object) -> str:
        raise RuntimeError("the scores broke")

    with monkeypatch.context() as patch:
        patch.setattr("electricity_battery.monitoring.run.save_metrics", broken)
        steps = outcomes(evening(data_dir, D, issues=issues))
    assert steps.pop("metrics") == "failed"
    assert "failed" not in steps.values()
    for name in ("evaluate", "safety", "register-official", "register-fallback", "drift"):
        assert steps[name] == "done", name
    store, live = MonitoringStore(data_dir), LiveStore(data_dir)
    evaluation = live.evaluation(TOMORROW)
    assert evaluation is not None
    assert not store.has(monitored.METRICS, TOMORROW)
    assert list(issues.open_issues()) == ["step-metrics"]
    assert not commands_report(data_dir, 1)[1]

    # The next evening recovers the day, and the issue closes on its own.
    record = evening(data_dir, D, issues=issues)
    assert outcomes(record)["metrics"] == "done"
    assert not issues.open_issues()
    seconds = {s["name"]: s["seconds"] for s in record["steps"]}
    assert seconds["metrics"] + seconds["drift"] < 120
    evaluated = {p.stem for p in (data_dir / "live" / "evaluations").glob("*.parquet")}
    for kind in monitored.KINDS:
        assert {p.stem for p in (store.root / kind).glob("*.parquet")} == evaluated, kind
    found = store.read(monitored.METRICS, TOMORROW, TOMORROW)
    for name in ("used", "official", "mean7"):
        ours = found.filter(pl.col("strategy") == name)["euros"][0]
        assert ours == evaluation.filter(pl.col("strategy") == name)["euros"][0], name
    # T-299: what is watched is the signature of the champion of each plan.
    drifted = store.read(monitored.DRIFT, TOMORROW, TOMORROW)
    for plan in ls.PAIRS:
        schema = Registry(data_dir).load(plan, alias=CHAMPION).schema
        of_plan = drifted.filter(pl.col("plan") == plan)
        assert set(of_plan["input"]) == set(watched(schema)), plan
    # A made-up champion has no history of its own: nothing is judged with wrong limits.
    means = store.read(monitored.MEANS, TOMORROW, TOMORROW)
    assert means["outside"].null_count() == means.height
    assert means["note"].str.contains("no limits yet").all()
    assert commands_report(data_dir, 1)[1]  # T-305: the report accepts the day


# T-316
def test_a_day_left_unwatched_opens_an_issue_and_closes_when_recovered(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    issues = ls.FakeIssues()
    quiet = evening(data_dir, YESTERDAY, issues=issues)
    assert detail_of(quiet, "watched") == "skipped: no live day evaluated yet"
    morning(data_dir, D, issues=issues)
    with monkeypatch.context() as patch:
        # The step ends well and saves nothing: only the check can tell.
        patch.setattr("electricity_battery.monitoring.run.save_drift", lambda *a: "drift: done")
        record = evening(data_dir, D, issues=issues)
    steps = outcomes(record)
    assert (steps["metrics"], steps["drift"], steps["watched"]) == ("done", "done", "failed")
    assert set(record["problems"]) == {"step-watched"}
    assert f"{TOMORROW}: no drift" in record["problems"]["step-watched"]
    assert list(issues.open_issues()) == ["step-watched"]

    record = evening(data_dir, D, issues=issues)
    assert not issues.open_issues()
    said = detail_of(record, "watched")
    # Which days and nothing else: no value of any series, plan or measure.
    assert said == f"every evaluated day from {TOMORROW} to {TOMORROW} is watched (1)"


def detail_of(record: dict[str, Any], name: str) -> str:
    return next(str(s["detail"]) for s in record["steps"] if s["name"] == name)


# T-310
def test_a_warning_is_not_a_failure_of_the_run_and_changes_no_plan(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calm = ls.copy_world(data_dir, tmp_path / "calm")
    # The seven days before were bad: four in a row outside what is normal.
    before = [YESTERDAY - timedelta(days=k) for k in range(4)]
    save_days(data_dir, table_of(verdict(day, True, "narrow") for day in before))
    issues = ls.FakeIssues()
    records = a_full_day(data_dir, issues=issues)
    a_full_day(calm)
    for record in (records[0], records[2]):
        assert record["warnings"] == sorted([notices.MODEL, notices.MARGIN])
        assert outcomes(record)["warnings"] == "done"
        assert not record["problems"]
        assert "failed" not in outcomes(record).values()
    assert set(issues.open_issues()) == {notices.MODEL, notices.MARGIN}
    assert all(i["comments"] == [] for i in issues.issues.values())
    # The command ends well: a run is marked as failed only by a problem or a failed step.
    monkeypatch.setattr(daily, "run", lambda *a: records[2])
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    assert main(["daily", "run", "--slot", "evening", "--no-download"]) == 0
    live, other = LiveStore(data_dir), LiveStore(calm)
    assert health(live, [TOMORROW])["status"].to_list() == ["ok"]
    assert live.choice(TOMORROW) == other.choice(TOMORROW)
    for kind in state.KINDS:
        ours, theirs = live.plan(kind, TOMORROW), other.plan(kind, TOMORROW)
        assert ours is not None
        assert theirs is not None
        assert ours.rows.equals(theirs.rows), kind


# ---------------------------------------------------------------- T-318 to T-320 (D-092)


@pytest.fixture(scope="module")
def lived(world: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The world after its first whole day: the flow has a champion for each plan, whose
    inputs say which sources are used (before the first one, all of them are)."""
    folder = ls.copy_world(world, tmp_path_factory.mktemp("lived") / "data")
    a_full_day(folder)
    return folder


@pytest.fixture
def next_day(lived: Path, tmp_path: Path) -> Path:
    """A copy of that world, on the evening of D."""
    return ls.copy_world(lived, tmp_path / "data")


# T-318
# T-267
def test_t318_a_source_no_model_uses_waits_a_day_before_it_is_a_problem(
    next_day: Path, tmp_path: Path
) -> None:
    after = TOMORROW + timedelta(days=1)
    calm = ls.copy_world(next_day, tmp_path / "calm")
    morning(calm, TOMORROW)
    issues = ls.FakeIssues()
    down = ls.Holds(down={"entsoe"})
    first = morning(next_day, TOMORROW, holds=down, issues=issues)
    second = evening(next_day, TOMORROW, holds=down, issues=issues)
    for record in (first, second):
        assert not record["problems"]
        assert "failed" not in outcomes(record).values()
        # Written down, with since when: the first of the failures in a row.
        waiting = record["pending"]["download-entsoe"]
        assert waiting["since"] == first["pending"]["download-entsoe"]["since"]
        assert "Download failed" in waiting["detail"]
    # So are the French days that are late because of it.
    assert "fr_" in second["pending"]["data-late-unused"]["detail"]
    assert not issues.issues
    assert "download-entsoe" in detail_of(second, "waiting")
    # The plans are those of a day with France.
    for kind in state.KINDS:
        ours, theirs = (LiveStore(d).plan(kind, after) for d in (next_day, calm))
        assert ours is not None
        assert theirs is not None
        assert ours.rows.equals(theirs.rows), kind
    # The evening after, over a day later, it is a problem; it closes when it comes back.
    late = evening(next_day, after, holds=down, issues=issues)
    assert "failing since 2026-12-17T" in late["problems"]["download-entsoe"]
    assert "download-entsoe" in issues.open_issues()
    fixed = evening(next_day, after, issues=issues)
    assert not fixed["pending"]
    assert not {"download-entsoe", "data-late-unused"} & issues.open_issues().keys()


# T-318
def test_t318_the_clock_of_a_delay_starts_again_after_a_good_download(data_dir: Path) -> None:
    started = ls.madrid(D, 9, 35)
    clock = ls.FakeClock(started)
    run = daily.Run(ls.settings(data_dir, clock, ls.World(clock)), slots.MORNING)
    key = "download-entsoe"

    def before(hours: float, since: float | None, checked: bool = True) -> None:
        moment = started - timedelta(hours=hours)
        waits = {} if since is None else {
            key: {"since": (started - timedelta(hours=since)).isoformat(), "detail": "down"}
        }  # fmt: skip
        run.live.save_run(
            f"made-up-{hours}",
            {"started_at": moment.isoformat(), "pending": waits, "checked": [key] * checked},
        )

    def settled() -> tuple[str, bool]:
        run.pending, run.problems, run.delays = {}, {}, {key: "Download failed: no answer"}
        run.settle()
        return run.pending[key]["since"], key in run.problems

    assert settled() == (started.isoformat(), False)  # the first failure
    before(24, 24)
    assert settled() == ((started - timedelta(hours=24)).isoformat(), False)  # not over a day
    before(23, 24.1)
    assert settled() == ((started - timedelta(hours=24.1)).isoformat(), True)
    before(2, None, checked=False)  # a run that did not ask says nothing
    assert settled()[1] is True
    before(1, None)  # a good download: the count starts again
    assert settled() == (started.isoformat(), False)


# T-318
def test_t318_an_issue_already_open_stays_while_the_source_waits(next_day: Path) -> None:
    issues = ls.FakeIssues()
    issues.create("download-entsoe", "opened before D-092")
    evening(next_day, TOMORROW, holds=ls.Holds(down={"entsoe"}), issues=issues)
    assert issues.issues[1]["state"] == "open"
    assert issues.issues[1]["comments"] == []
    evening(next_day, TOMORROW, issues=issues)
    assert str(issues.issues[1]["state"]) == "closed"


# T-319
@pytest.mark.parametrize("source", ["omie", "esios", "mibgas"])
def test_t319_a_source_the_models_use_warns_at_once(next_day: Path, source: str) -> None:
    issues = ls.FakeIssues()
    record = evening(next_day, TOMORROW, holds=ls.Holds(down={source}), issues=issues)
    assert f"download-{source}" in record["problems"]
    assert f"download-{source}" in issues.open_issues()
    assert f"download-{source}" not in record["pending"]


# T-319
def test_t319_what_is_used_comes_from_the_inputs_of_the_champions() -> None:
    for plan in FORECASTERS:
        used_now = needs.sources_of(signature_columns(plan))
        assert "entsoe" not in used_now  # no French input yet
        assert {"omie", "mibgas"} <= used_now
    assert "esios" in needs.sources_of(signature_columns("official"))
    assert needs.sources_of(["hour"]) == {"omie"}  # it pays the battery, always
    # A French input would make ENTSO-E count (D-097 keeps France off for now).
    assert "entsoe" in needs.sources_of(["hour", "fr_price_lag1"])
    # An input of unknown origin makes every source count.
    assert needs.sources_of(["hour", "made_up_input"]) == set(pipeline.SOURCES)
    # Every group of the catalogue says where it comes from.
    assert {f.group for f in FEATURES} <= set(needs.GROUP_SOURCES)
    assert {s for g in needs.GROUP_SOURCES.values() for s in g} <= set(pipeline.SOURCES)


# T-319
def test_t319_with_a_french_input_in_the_champion_its_failure_warns_at_once(
    next_day: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As if one group of the champion's inputs were made with ENTSO-E.
    monkeypatch.setitem(needs.GROUP_SOURCES, "gas", ("entsoe",))
    record = evening(next_day, TOMORROW, holds=ls.Holds(down={"entsoe"}))
    assert "download-entsoe" in record["problems"]
    assert "download-entsoe" not in record["pending"]


# T-320
def test_t320_a_spare_evening_does_nothing_once_the_work_is_done(next_day: Path) -> None:
    before = fingerprints(next_day)
    # It does not even ask: with every source down it still ends well.
    down = ls.Holds(down={"omie", "esios", "mibgas", "entsoe"})
    issues = ls.FakeIssues()
    issues.create("plan-official", "of the morning")
    spare = run_at(next_day, (D, 16, 57), holds=down, trigger="schedule", issues=issues)
    assert not spare["problems"]
    assert outcomes(spare)["evening"] == "skipped"
    assert {"data", "evaluate", "metrics"}.isdisjoint(outcomes(spare))
    assert fingerprints(next_day) == before
    assert issues.open_issues() == {"plan-official": 1}  # nor does it close or comment
    assert issues.issues[1]["comments"] == []
    # By hand it always works, and the next evening is another day.
    by_hand = run_at(next_day, (D, 17, 30), trigger="manual")
    assert outcomes(by_hand)["data"] == "done"
    assert outcomes(evening(next_day, TOMORROW, trigger="clock"))["data"] == "done"


# T-320
@pytest.mark.parametrize("left", ["a problem", "something waiting", "a failed step"])
def test_t320_a_spare_evening_works_when_something_was_left(
    next_day: Path, monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    down = {"a problem": {"mibgas"}, "something waiting": {"entsoe"}}.get(left, set())
    with monkeypatch.context() as patch:
        if left == "a failed step":
            patch.setattr(daily.Run, "cleanup", lambda self: 1 / 0)
        first = evening(next_day, TOMORROW, holds=ls.Holds(down=down), trigger="clock")
    assert bool(first["pending"]) is (left == "something waiting")
    assert bool(first["problems"]) is (left != "something waiting")
    spare = run_at(next_day, (TOMORROW, 16, 57), trigger="schedule")
    assert outcomes(spare)["data"] == "done"
    assert not spare["pending"]
    assert not {"step-cleanup", "download-mibgas"} & spare["problems"].keys()


# ---------------------------------------------------------------- T-321, T-322, T-324 (step 6.3)


def versions_of(data_dir: Path) -> dict[str, dict[int, dict[str, str]]]:
    """What each version is: its day, its members' fits and tunings, and its data."""
    reg = Registry(data_dir)
    keys = ("decision_day", "parts", "data_version", "recipe_spec")
    return {
        plan: {v: {k: m.tags[k] for k in keys} for v, m in reg.versions(plan).items()}
        for plan in ls.PAIRS
    }


# T-321
def test_t321_a_warning_trains_tunes_and_switches_nothing(data_dir: Path, tmp_path: Path) -> None:
    calm = ls.copy_world(data_dir, tmp_path / "calm")
    before = [YESTERDAY - timedelta(days=k) for k in range(4)]
    save_days(data_dir, table_of(verdict(day, True, "narrow") for day in before))
    warned, quiet = a_full_day(data_dir), a_full_day(calm)
    assert [r["warnings"] for r in (warned[0], warned[2])] == [
        sorted([notices.MODEL, notices.MARGIN])
    ] * 2
    assert not any(r.get("warnings") for r in quiet)
    # The same fits, tunings and versions, the same champion moved at the same time, and the
    # same plans and choice.
    assert versions_of(data_dir) == versions_of(calm)
    assert all(len(v) == 2 for v in versions_of(calm).values())
    ours, theirs = Registry(data_dir), Registry(calm)
    for plan in ls.PAIRS:
        assert ours.alias(plan, CHAMPION) == theirs.alias(plan, CHAMPION)
        moves = [[(m["action"], m.get("from"), m.get("to")) for m in r.moves(plan)]
                 for r in (ours, theirs)]  # fmt: skip
        assert moves[0] == moves[1]
    live, other = LiveStore(data_dir), LiveStore(calm)
    assert live.choice(TOMORROW) == other.choice(TOMORROW)
    for kind in state.KINDS:
        a, b = live.plan(kind, TOMORROW), other.plan(kind, TOMORROW)
        assert a is not None
        assert b is not None
        assert a.rows.equals(b.rows), kind
        assert a.meta.get("model_version") == b.meta.get("model_version"), kind


# T-322
def test_t322_with_years_missing_the_flow_keeps_the_last_version_and_says_so(
    data_dir: Path,
) -> None:
    evening(data_dir, D - timedelta(days=2))
    morning(data_dir, YESTERDAY)
    first = Registry(data_dir).alias("official", CHAMPION)
    # Member `a` now asks for more years than the table of this world holds.
    longer = made_up_recipes(a={"window": Expanding(date(2023, 1, 1))})
    issues = ls.FakeIssues()
    record = evening(data_dir, YESTERDAY, recipes=longer, issues=issues)
    for plan in ls.PAIRS:
        assert outcomes(record)[f"register-{plan}"] == "failed"
        step = next(s for s in record["steps"] if s["name"] == f"register-{plan}")
        assert "from 2023-01-01" in step["detail"]
        assert f"step-register-{plan}" in record["problems"]
        assert f"step-register-{plan}" in issues.open_issues()
    morning(data_dir, D, recipes=longer, issues=issues)
    plan_made = LiveStore(data_dir).plan("official", TOMORROW)
    assert plan_made is not None
    assert plan_made.meta["model_version"] == str(first)
    assert used(data_dir) == "official"


# T-324
def test_t324_a_whole_cycle_and_what_must_not_get_through_it(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_full_day(data_dir)
    reg = Registry(data_dir)
    old = reg.alias("official", CHAMPION)
    assert old is not None
    after = TOMORROW + timedelta(days=1)
    bad, without = (ls.copy_world(data_dir, tmp_path / n) for n in ("bad", "without"))

    # The good cycle: the version fitted in the evening of D passes the gates in the morning
    # of the next day, becomes the champion and forecasts the day after.
    record = morning(data_dir, TOMORROW)
    new = reg.alias("official", CHAMPION)
    assert new == max(reg.versions("official")) != old
    assert reg.tags("official", new)["decision_day"] == TOMORROW.isoformat()
    plan = LiveStore(data_dir).plan("official", after)
    assert plan is not None
    assert plan.meta["model_version"] == str(new)
    assert not record["problems"]

    # A new version far from the champion fails a gate: it is kept out, and the old one works.
    far = {**made_up_recipes(), "a": Shifted("a", shift=100.0)}
    evening(data_dir, TOMORROW, recipes=far)
    broken = max(reg.versions("official"))
    morning(data_dir, after, recipes=far)
    assert broken != new
    assert reg.alias("official", CHAMPION) == new
    last = reg.moves("official")[-1]
    assert last["action"] == "kept"
    assert "distance" in str(last["why"])
    plan = LiveStore(data_dir).plan("official", after + timedelta(days=1))
    assert plan is not None
    assert plan.meta["model_version"] == str(new)

    # Impossible prices go to the quarantine and never reach the training: the model is the
    # one it would have been had they not been downloaded.
    right = omie_file
    wrong_day = after
    monkeypatch.setattr(
        ls,
        "omie_file",
        lambda day: right(day, [(9999.0, 9999.0)] * 96) if day == wrong_day else right(day),
    )
    first = evening(bad, TOMORROW)
    monkeypatch.setattr(ls, "omie_file", right)
    evening(without, TOMORROW, holds=ls.Holds(omie={wrong_day}))
    assert "left out by the quarantine" in first["problems"]["validation"]
    held = [read_quarantine(RawStore(f)).filter(pl.col("rule") == "R-07") for f in (bad, without)]
    assert held[0].height > 0
    assert held[1].is_empty()
    made = []
    for folder in (bad, without):
        its = Registry(folder)
        version = max(its.versions("official"))
        assert its.tags("official", version)["decision_day"] == after.isoformat()
        rows = prediction_rows(load_data(RawStore(data_dir)), TOMORROW, "official")
        made.append(its.load("official", version=version).predict(rows))
    assert made[0].equals(made[1])
    assert made[0]["prediction"].max() < 1000  # type: ignore[operator]
