"""The acceptance of phase F7 on the real account: the snapshot in the live runs (T-343), the
closed list of services (T-346), a copy of the state that reads as the real one (T-350) and
the cost of a month (T-352).

    python -m electricity_battery.live.acceptance snapshot --state s3://<bucket>
    python -m electricity_battery.live.acceptance fence --state s3://<bucket> --since <moment>
    python -m electricity_battery.live.acceptance state --state s3://<copy> --real s3://<bucket>
    python -m electricity_battery.live.acceptance cost --since <day>

Each one says what it saw and ends with 0 only if it is accepted. Nothing is written in the
account. It runs in AWS CloudShell (`infra/bootstrap/accept.sh`), which has no room for the
libraries of the models, so this module uses only Python's own library (T-350 checks it).
"""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from electricity_battery.live import snapshot
from electricity_battery.live.remote import AREAS, Remote, area_files, remote_from

RUNS = "live/runs/"
REGISTRY = "mlflow/mlflow.db"

# T-343
SNAPSHOT_DAYS = 3
MAX_FILES = 500
MAX_SECONDS = 60.0
RUNS_OUTSIDE = 1

# T-352, in dollars a month before credits: accepted, and accepted only with a reason.
COST_GOAL = 0.10
COST_LIMIT = 0.25
COST_DAYS = 7
BILLING_LAG = 1  # days: AWS adds the spending to the budget up to a day late
DAYS_A_MONTH = 365.25 / 12

REGION = "eu-north-1"
BUDGET = "electricity-battery-monthly"
# Asking for the smallest server as a dry run: it creates nothing whatever the answer.
IMAGE = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
DRY_RUN = (
    "ec2", "run-instances", "--dry-run", "--region", REGION, "--instance-type", "t3.nano",
    "--image-id", f"resolve:ssm:{IMAGE}",
)  # fmt: skip


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    lines: tuple[str, ...]


def read_runs(data_dir: Path) -> list[dict[str, Any]]:
    """The records of the runs, oldest first."""
    found = [json.loads(path.read_text()) for path in (data_dir / RUNS).glob("*.json")]
    return sorted(found, key=lambda run: str(run["started_at"]))


# ---------------------------------------------------------------- T-343


def _pull_seconds(run: dict[str, Any]) -> float | None:
    """How long the run took to bring the state; None if it brought none."""
    for step in run["steps"]:
        if step["name"] == "pull" and step["outcome"] != "skipped":
            return float(step["seconds"])
    return None


def check_snapshot(runs: list[dict[str, Any]], today: date, days: int = SNAPSHOT_DAYS) -> Verdict:
    """The last `days` days, each with runs that started from the snapshot, with under 500
    files copied and a pull under a minute; one run may be outside."""
    lines, outside, missing = [], 0, 0
    for k in range(days):
        day = (today - timedelta(days=days - 1 - k)).isoformat()
        of_day = [
            (run, seconds)
            for run in runs
            if run["decision_day"] == day and (seconds := _pull_seconds(run)) is not None
        ]
        if not of_day:
            missing += 1
            lines.append(f"{day}: no run")
        for run, seconds in of_day:
            files = int(run["pulled"]["files"])
            opened = bool(run.get("snapshot", {}).get("opened"))
            good = opened and files < MAX_FILES and seconds < MAX_SECONDS
            outside += not good
            lines.append(
                f"{day} {run['run_id']}: {files} files, {seconds:.0f} s, "
                f"{'with' if opened else 'without'} the snapshot{'' if good else '  <- outside'}"
            )
    return Verdict(not missing and outside <= RUNS_OUTSIDE, tuple(lines))


# ---------------------------------------------------------------- T-346


def check_fence(answer: str, runs: list[dict[str, Any]], since: datetime) -> Verdict:
    """`answer` is what AWS said to a server as a dry run; `since`, when the list was set."""
    denied = "UnauthorizedOperation" in answer
    first = next((r for r in runs if datetime.fromisoformat(r["started_at"]) >= since), None)
    lines = [f"a server as a dry run: {'refused' if denied else 'NOT refused'}"]
    if not denied:
        lines.append(answer.strip()[:300])
    if first is None:
        return Verdict(False, (*lines, "no run of the flow since the list was set: wait for it"))
    wrong = [step["name"] for step in first["steps"] if step["outcome"] == "failed"]
    wrong += [name for name in first["problems"] if name not in wrong]
    lines.append(f"the next run, {first['run_id']}: {', '.join(wrong) or 'no problem'}")
    return Verdict(denied and not wrong, tuple(lines))


# ---------------------------------------------------------------- T-350


def open_state(remote: Remote, data_dir: Path) -> int:
    """Bring the state as a run of the flow does, the snapshot and then what differs; returns
    how many files the snapshot gave."""
    remote.pull(snapshot.SNAPSHOT, data_dir)
    opened = snapshot.restore(data_dir) if (data_dir / snapshot.SNAPSHOT).exists() else 0
    for area in AREAS:
        remote.pull(area, data_dir)
    return opened


def _digests(data_dir: Path) -> dict[str, str]:
    return {
        key: hashlib.sha256(path.read_bytes()).hexdigest()
        for area in AREAS
        for key, path in area_files(data_dir, area)
    }


def _versions(data_dir: Path) -> int:
    """How many versions the registry of models holds, read from its database."""
    with closing(sqlite3.connect(data_dir / REGISTRY)) as database:
        return int(database.execute("select count(*) from model_versions").fetchone()[0])


def check_state(copy: Path, real: Path) -> Verdict:
    """The state opened from the copy is the real one, file by file, and its registry opens."""
    here, there = _digests(copy), _digests(real)
    differ = sorted(k for k in here.keys() | there.keys() if here.get(k) != there.get(k))
    lines = [f"{len(here)} files in the copy, {len(there)} in the real one, {len(differ)} differ"]
    lines += [f"  {key}" for key in differ[:10]]
    versions = 0
    try:
        versions = _versions(copy)
        lines.append(f"{versions} versions in the registry of the copy")
    except sqlite3.Error as error:
        lines.append(f"the registry of the copy does not open: {error}")
    return Verdict(bool(here) and not differ and versions > 0, tuple(lines))


# ---------------------------------------------------------------- T-352


def check_cost(spent: float, since: date, today: date, reason: str = "") -> Verdict:
    """`spent` is what AWS counts since the first of the month, before credits. The month must
    begin with everything applied (`since`), so that nothing older is mixed in; the last day is
    left out of the count, since it may not be billed yet, which can only make it look dearer."""
    first = today.replace(day=1)
    if since > first:
        return Verdict(
            False, (f"applied on {since}: measure it in the next month, a week after it begins",)
        )
    days = (today - first).days - BILLING_LAG
    if days < COST_DAYS:
        ready = first + timedelta(days=COST_DAYS + BILLING_LAG)
        return Verdict(False, (f"only {max(days, 0)} whole days of this month: wait for {ready}",))
    if spent <= 0:  # the bucket alone costs cents: nothing counted is a count that is missing
        return Verdict(False, ("AWS counts no spending this month: look at the budget",))
    month = spent / days * DAYS_A_MONTH
    lines = [f"{spent:.3f} $ in {days} days: {month:.3f} $ a month before credits"]
    if month < COST_GOAL:
        return Verdict(True, tuple(lines))
    if month <= COST_LIMIT:
        lines.append(f"over {COST_GOAL:.2f} $: {reason or 'it needs a reason (--reason)'}")
        return Verdict(bool(reason), tuple(lines))
    return Verdict(False, (*lines, f"over the limit of {COST_LIMIT:.2f} $: F7 does not close"))


# ---------------------------------------------------------------- the account

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _aws(run: Runner, *arguments: str) -> subprocess.CompletedProcess[str]:
    return run(["aws", *arguments], capture_output=True, text=True, check=False)


def _spent(run: Runner) -> float:
    account = _aws(run, "sts", "get-caller-identity", "--query", "Account", "--output", "text")
    budget = _aws(
        run, "budgets", "describe-budget", "--region", "us-east-1", "--budget-name", BUDGET,
        "--account-id", account.stdout.strip(), "--output", "json",
    )  # fmt: skip
    if budget.returncode != 0:
        raise SystemExit(f"the budget could not be read: {budget.stderr.strip()[:300]}")
    spend = json.loads(budget.stdout)["Budget"]["CalculatedSpend"]["ActualSpend"]
    if spend["Unit"] != "USD":
        raise SystemExit(f"the budget is in {spend['Unit']}, not in dollars")
    return float(spend["Amount"])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="acceptance", description="Acceptance of phase F7")
    actions = parser.add_subparsers(dest="action", required=True)
    for name, text in (
        ("snapshot", "the snapshot in the last three days of runs (T-343)"),
        ("fence", "the closed list of services (T-346)"),
        ("state", "a copy of the state reads as the real one (T-350)"),
        ("cost", "the cost of a month (T-352)"),
    ):
        action = actions.add_parser(name, help=text)
        if name != "cost":
            action.add_argument("--state", required=True, help="s3://bucket or a folder")
        if name == "state":
            action.add_argument("--real", required=True, help="s3://bucket or a folder")
        if name == "fence":
            action.add_argument("--since", required=True, type=datetime.fromisoformat)
        if name == "cost":
            action.add_argument("--since", required=True, type=date.fromisoformat)
            action.add_argument("--reason", default="")
    return parser


def main(
    arguments: Sequence[str] | None = None,
    run: Runner = subprocess.run,
    today: date | None = None,
) -> int:
    args = _parser().parse_args(arguments)
    today = today or datetime.now(UTC).date()
    if args.action == "fence" and args.since.tzinfo is None:
        print("--since needs its time zone, as in 2026-12-29T18:00+01:00", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="acceptance-") as folder:
        here = Path(folder) / "state"
        if args.action == "cost":
            verdict = check_cost(_spent(run), args.since, today, args.reason)
        elif args.action == "state":
            real = Path(folder) / "real"
            for target, place in ((args.state, here), (args.real, real)):
                place.mkdir()
                print(f"{target}: {open_state(remote_from(target), place)} files in its snapshot")
            verdict = check_state(here, real)
        else:
            remote_from(args.state).pull(RUNS, here)
            runs = read_runs(here)
            if args.action == "snapshot":
                verdict = check_snapshot(runs, today)
            else:
                asked = _aws(run, *DRY_RUN)
                verdict = check_fence(asked.stdout + asked.stderr, runs, args.since)
    print("\n".join(verdict.lines))
    print("accepted" if verdict.accepted else "not accepted")
    return 0 if verdict.accepted else 1


if __name__ == "__main__":  # pragma: no cover (what it calls is tested)
    raise SystemExit(main())
