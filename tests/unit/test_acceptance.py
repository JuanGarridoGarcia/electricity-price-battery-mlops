"""T-343, T-346, T-350 and T-352: the acceptance of phase F7, on made-up runs, answers of AWS
and states. The same code reads the real account (`infra/bootstrap/accept.sh`)."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from electricity_battery.live import acceptance, snapshot
from electricity_battery.live.state import LiveStore

TODAY = date(2027, 1, 3)
SINCE = datetime.fromisoformat("2027-01-02T18:00+01:00")


def run_of(day: date, hour: int = 16, **change: Any) -> dict[str, Any]:
    """The record of a run that started from the snapshot and ended well."""
    record: dict[str, Any] = {
        "run_id": f"{day}-{hour}",
        "decision_day": day.isoformat(),
        "started_at": f"{day}T{hour:02d}:05:00+01:00",
        "steps": [
            {"name": "pull", "outcome": "done", "seconds": change.pop("seconds", 5.0)},
            {"name": "push", "outcome": change.pop("push", "done"), "seconds": 3.0},
        ],
        "problems": change.pop("problems", {}),
        "pulled": {"files": change.pop("files", 170), "bytes": 24_000_000},
        "snapshot": {"opened": change.pop("opened", True), "saved": True},
    }
    assert not change
    return record


def three_days(**last: Any) -> list[dict[str, Any]]:
    """Two runs a day; `last` changes the last one."""
    runs = [run_of(TODAY - timedelta(days=k), hour) for k in (2, 1, 0) for hour in (9, 16)]
    return [*runs[:-1], run_of(TODAY, **last)]


def aws(answers: dict[str, tuple[int, str]], calls: list[list[str]]) -> acceptance.Runner:
    """An `aws` that answers by operation and writes its calls down."""

    def run(arguments: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(arguments)
        code, text = answers[arguments[2]]
        return subprocess.CompletedProcess(
            arguments, code, "" if code else text, text if code else ""
        )

    return run


# T-343
def test_t343_three_days_from_the_snapshot_are_accepted_with_one_run_outside() -> None:
    assert acceptance.check_snapshot(three_days(), TODAY).accepted
    for outside in ({"files": 500}, {"seconds": 60.0}, {"opened": False}):
        verdict = acceptance.check_snapshot(three_days(**outside), TODAY)
        assert verdict.accepted  # one run is allowed
        assert sum("outside" in line for line in verdict.lines) == 1
        two = [run_of(TODAY, 9, **outside), *three_days(**outside)[:4], run_of(TODAY, **outside)]
        assert not acceptance.check_snapshot(two, TODAY).accepted
    # Just under both limits is inside.
    edge = acceptance.check_snapshot(three_days(files=499, seconds=59.9), TODAY)
    assert not any("outside" in line for line in edge.lines)


# T-343
def test_t343_a_day_without_runs_is_not_accepted() -> None:
    runs = [run for run in three_days() if run["decision_day"] != "2027-01-02"]
    verdict = acceptance.check_snapshot(runs, TODAY)
    assert not verdict.accepted
    assert "2027-01-02: no run" in verdict.lines
    # A run that brought no state (a slot with nothing to do) says nothing about the snapshot.
    idle = run_of(date(2027, 1, 2))
    idle["steps"][0]["outcome"] = "skipped"
    assert not acceptance.check_snapshot([*runs, idle], TODAY).accepted


DENIED = "An error occurred (UnauthorizedOperation) when calling the RunInstances operation"
ALLOWED = "An error occurred (DryRunOperation) when calling the RunInstances operation"


# T-346
def test_t346_the_list_is_accepted_when_a_server_is_refused_and_the_flow_goes_on() -> None:
    runs = three_days()
    verdict = acceptance.check_fence(DENIED, runs, SINCE)
    assert verdict.accepted
    assert "2027-01-03-9" in verdict.lines[1]  # the first run after the list was set
    assert not acceptance.check_fence(ALLOWED, runs, SINCE).accepted
    # No network or no permission to ask is not a refusal of the list.
    assert not acceptance.check_fence("Could not connect to the endpoint", runs, SINCE).accepted


# T-346
def test_t346_a_next_run_that_fails_or_has_not_come_is_not_accepted() -> None:
    before = [run for run in three_days() if run["decision_day"] < "2027-01-03"]
    assert not acceptance.check_fence(DENIED, before, SINCE).accepted
    for wrong in ({"problems": {"pull-size": "..."}}, {"push": "failed"}):
        bad = run_of(TODAY, 9, **wrong)
        good = run_of(TODAY, 16)
        verdict = acceptance.check_fence(DENIED, [*before, bad, good], SINCE)
        assert not verdict.accepted  # the next run counts, not a later one


def real_state(root: Path) -> None:
    """A small state in a folder, as in the bucket, with its snapshot."""
    for key, text in (("live/plan.json", "{}"), ("raw/prices.csv", "hour,price\n")):
        (root / key).parent.mkdir(parents=True, exist_ok=True)
        (root / key).write_text(text)
    (root / "mlflow").mkdir()
    with closing(sqlite3.connect(root / acceptance.REGISTRY)) as database:
        database.execute("create table model_versions (version integer)")
        database.execute("insert into model_versions values (1)")
        database.commit()
    snapshot.save(root)


# T-350
def test_t350_a_copy_that_reads_as_the_real_state_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real, copy = tmp_path / "real", tmp_path / "copy"
    real_state(real)
    real_state(copy)
    # The database is not the same byte for byte in two folders: the copy is a copy.
    (copy / acceptance.REGISTRY).write_bytes((real / acceptance.REGISTRY).read_bytes())
    snapshot.save(copy)
    arguments = ["state", "--state", str(copy), "--real", str(real)]
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert acceptance.main(arguments) == 0
    said = capsys.readouterr().out
    assert "3 files in its snapshot" in said
    assert "1 versions in the registry of the copy" in said
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


# T-350
@pytest.mark.parametrize("wrong", ["changed", "missing", "extra", "registry", "empty"])
def test_t350_a_copy_that_differs_is_not_accepted(wrong: str, tmp_path: Path) -> None:
    real, copy = tmp_path / "real", tmp_path / "copy"
    real_state(real)
    (copy / "mlflow").mkdir(parents=True)
    if wrong != "empty":
        for key in ("live/plan.json", "raw/prices.csv", acceptance.REGISTRY):
            (copy / key).parent.mkdir(parents=True, exist_ok=True)
            (copy / key).write_bytes((real / key).read_bytes())
    if wrong == "changed":
        (copy / "live/plan.json").write_text("[]")
    elif wrong == "missing":
        (copy / "raw/prices.csv").unlink()
    elif wrong == "extra":
        (copy / "live/other.json").write_text("{}")
    elif wrong == "registry":  # the same broken registry in both: it still does not open
        for root in (copy, real):
            (root / acceptance.REGISTRY).write_text("not a database")
    assert not acceptance.check_state(copy, real).accepted


# T-350
def test_t350_the_acceptance_needs_no_library_outside_python() -> None:
    """AWS CloudShell has no room for the libraries of the models."""
    code = (
        "import sys; before = set(sys.modules); import electricity_battery.live.acceptance; "
        "new = {m.split('.')[0] for m in set(sys.modules) - before}; "
        "print(sorted(new - set(sys.stdlib_module_names) - {'electricity_battery'}))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    assert done.stdout.strip() == "[]"


APPLIED = date(2026, 12, 30)


# T-352
@pytest.mark.parametrize(
    ("spent", "reason", "accepted"),
    [
        (0.018, "", True),  # 7 days: 0.078 $ a month
        (0.0229, "", True),  # 0.0996
        (0.0231, "", False),  # 0.1004: it has to be explained
        (0.0231, "the listings", True),
        (0.0574, "the listings", True),  # 0.2496
        (0.0577, "the listings", False),  # 0.2509: no reason is enough
    ],
)
def test_t352_a_month_under_ten_cents_or_with_a_reason_under_twenty_five(
    spent: float, reason: str, accepted: bool
) -> None:
    verdict = acceptance.check_cost(spent, APPLIED, date(2027, 1, 9), reason)
    assert verdict.accepted is accepted, verdict.lines


# T-352
def test_t352_a_week_with_everything_applied_is_needed() -> None:
    early = acceptance.check_cost(0.001, APPLIED, date(2027, 1, 8))
    assert not early.accepted
    assert "2027-01-09" in early.lines[0]
    assert not acceptance.check_cost(0.0, APPLIED, date(2027, 1, 20)).accepted
    mixed = acceptance.check_cost(0.001, date(2027, 1, 2), date(2027, 1, 20))
    assert not mixed.accepted
    assert "next month" in mixed.lines[0]


# T-343, T-346, T-352
def test_t352_the_commands_read_the_account_and_change_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    live = LiveStore(tmp_path)
    for record in three_days():
        live.save_run(record["run_id"], record)
    spend = {"Budget": {"CalculatedSpend": {"ActualSpend": {"Amount": "0.018", "Unit": "USD"}}}}
    calls: list[list[str]] = []
    account = aws(
        {
            "run-instances": (254, DENIED),
            "get-caller-identity": (0, "123456789012\n"),
            "describe-budget": (0, json.dumps(spend)),
        },
        calls,
    )
    state = ["--state", str(tmp_path)]
    assert acceptance.main(["snapshot", *state], account, TODAY) == 0
    assert acceptance.main(["fence", *state, "--since", SINCE.isoformat()], account, TODAY) == 0
    assert acceptance.main(["cost", "--since", "2026-12-30"], account, date(2027, 1, 9)) == 0
    assert capsys.readouterr().out.count("accepted") == 3
    assert "--dry-run" in next(call for call in calls if call[2] == "run-instances")
    assert acceptance.main(["snapshot", *state], account, TODAY + timedelta(days=1)) == 1
    assert acceptance.main(["fence", *state, "--since", "2027-01-02T18:00"], account, TODAY) == 2


# T-352
def test_t352_a_budget_that_cannot_be_read_is_not_a_cost_of_zero() -> None:
    who = {"get-caller-identity": (0, "123456789012\n")}
    refused = aws({**who, "describe-budget": (254, "AccessDenied")}, [])
    with pytest.raises(SystemExit, match="could not be read"):
        acceptance.main(["cost", "--since", "2026-12-30"], refused, date(2027, 1, 9))
    euros = {"Budget": {"CalculatedSpend": {"ActualSpend": {"Amount": "0.01", "Unit": "EUR"}}}}
    other = aws({**who, "describe-budget": (0, json.dumps(euros))}, [])
    with pytest.raises(SystemExit, match="not in dollars"):
        acceptance.main(["cost", "--since", "2026-12-30"], other, date(2027, 1, 9))
