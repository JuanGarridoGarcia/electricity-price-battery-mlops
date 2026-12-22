"""The `daily` command: run a slot, report the last days, seed the calibration history."""

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery import release
from electricity_battery.ingest import pipeline
from electricity_battery.live import alerts as alerting
from electricity_battery.live import daily, slots
from electricity_battery.live.clock import Clock, ReplayClock, SystemClock
from electricity_battery.live.remote import remote_from
from electricity_battery.live.state import LiveStore
from electricity_battery.registry.forecaster import FORECASTERS

TRIGGERS = ("schedule", "clock", "workflow_dispatch", "manual", "test")
ON_SCHEDULE = ("schedule", "clock")  # T-256: GitHub's crons and the clock in AWS (D-078)
ON_TIME = ("official", "fallback")  # T-256: a day counts when a forecast plan was used


def add_parser(commands: Any) -> None:
    daily_cmd = commands.add_parser("daily", help="the daily flow (step 5.1, D-070 to D-075)")
    actions = daily_cmd.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="run the slot of the current time (or --slot)")
    run.add_argument("--slot", choices=slots.SLOTS, default=os.environ.get("DAILY_SLOT") or None)
    run.add_argument(
        "--now",
        type=datetime.fromisoformat,
        help="replay at this moment (with its time zone): no real waiting",
    )
    run.add_argument(
        "--state",
        default=os.environ.get("DAILY_STATE", ""),
        help="the copy of the state: s3://bucket or a folder (default $DAILY_STATE)",
    )
    run.add_argument("--no-download", action="store_true", help="use the data already here")
    run.add_argument(
        "--issues",
        action="store_true",
        help="write problems as issues of $GITHUB_REPOSITORY ($GITHUB_TOKEN)",
    )
    run.add_argument(
        "--trigger", choices=TRIGGERS, default=os.environ.get("DAILY_TRIGGER", "manual")
    )
    report = actions.add_parser("report", help="the last days of the flow (T-256)")
    report.add_argument("--days", type=int, default=7)
    report.add_argument("--today", type=date.fromisoformat)
    seed = actions.add_parser("seed", help="the champion's past forecasts as calibration history")
    seed.add_argument(
        "--runs", type=Path, required=True, help="folder of backtest runs (DATA_DIR/backtests)"
    )


def _members(folder: Path) -> list[str] | None:
    try:
        spec = json.loads((folder / "spec.json").read_text())
    except OSError, ValueError:
        return None
    recipes = spec.get("params", {}).get("recipes")
    return list(recipes) if isinstance(recipes, list) else None


def _finished(folder: Path) -> float:
    summary = folder / "summary.json"
    return summary.stat().st_mtime if summary.exists() else 0.0


def _where() -> str:
    server, repository, run_id = (
        os.environ.get(k, "") for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
    )
    return f"{server}/{repository}/actions/runs/{run_id}" if run_id else "a local run"


def _clients(sources: tuple[str, ...]) -> pipeline.Clients:
    from electricity_battery.cli import _clients as real  # the same clients as `ingest`

    return real(sources)


def main(args: argparse.Namespace, data_dir: Path, commit: str) -> int:
    if args.action == "run":
        clock: Clock = ReplayClock(args.now) if args.now else SystemClock()
        issues = None
        if args.issues:
            token, repository = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
            if not token or not repository:
                print("--issues needs GITHUB_TOKEN and GITHUB_REPOSITORY", file=sys.stderr)
                return 2
            issues = alerting.GitHubIssues(repository, token)
        settings = daily.Settings(
            data_dir=data_dir,
            clock=clock,
            clients=None if args.no_download else _clients,
            remote=remote_from(args.state) if args.state else None,
            issues=issues,
            trigger=args.trigger,
            commit=commit,
            where=_where(),
            version=release.running_version(commit),
            image=os.environ.get("DAILY_IMAGE_DIGEST") or None,
            image_pull=os.environ.get("DAILY_IMAGE_PULL") or None,
        )
        record = daily.run(settings, args.slot)
        for step in record["steps"]:
            print(
                f"{step['outcome']:8} {step['name']:18} {step['seconds']:8.1f} s  {step['detail']}"
            )
        print(
            f"run {record['run_id']}: {len(record['problems'])} problems; plan used "
            f"{(record['plan_used'] or {}).get('used', 'none yet')}"
        )
        failed = any(s["outcome"] == "failed" for s in record["steps"])
        return 1 if failed or record["problems"] else 0
    if args.action == "report":
        rows, accepted = report(
            LiveStore(data_dir), args.today or slots.today(SystemClock().now()), args.days
        )
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=160):
            print(rows)
        print("accepted: a week without intervention" if accepted else "not accepted yet")
        return 0 if accepted else 1
    if args.action == "seed":
        for plan, count in seed(LiveStore(data_dir), args.runs).items():
            print(f"{plan}: {count} past forecasts as calibration history")
        return 0
    raise AssertionError(args.action)  # pragma: no cover (argparse allows only these actions)


def report(live: LiveStore, today: date, days: int) -> tuple[pl.DataFrame, bool]:
    """One row per delivery day of the last `days` (today's included when evaluated): the
    plan used, whether it was evaluated, its euros and capture, and the runs that were not
    started by the schedule (T-256), and the versions that ran (T-288)."""
    runs = live.runs()
    rows = []
    for k in range(days):
        day = today - timedelta(days=days - 1 - k)
        choice = live.choice(day) or {}
        evaluation = live.evaluation(day)
        used = evaluation.filter(pl.col("strategy") == "used") if evaluation is not None else None
        decision = (day - timedelta(days=1)).isoformat()
        of_day = [r for r in runs if r["decision_day"] in (decision, day.isoformat())]
        by_hand = [r["run_id"] for r in of_day if r.get("trigger") not in ON_SCHEDULE]
        # T-288: the versions that ran for this day (older records have none).
        versions: list[str] = sorted(
            {str(v) for r in of_day if (v := (r.get("software") or {}).get("version"))}
            - {"unknown"}
        )
        rows.append(
            {
                "delivery_day": day,
                "plan_used": choice.get("used", "none"),
                "evaluated": evaluation is not None,
                "euros": float(used["euros"][0]) if used is not None and used.height else None,
                "capture": float(used["capture_rate"][0])
                if used is not None and used.height
                else None,
                "runs_by_hand": len(by_hand),
                "versions": ", ".join(versions) or None,
            }
        )
    frame = pl.DataFrame(rows)
    accepted = bool(
        frame.height == days
        and frame["plan_used"].is_in(ON_TIME).all()
        and frame["evaluated"].all()
        and (frame["runs_by_hand"] == 0).all()
    )
    return frame, accepted


def seed(live: LiveStore, runs: Path) -> dict[str, int]:
    """Copy the day files of the champion's backtest runs (the raw mean of its members,
    D-069) as the calibration history of the first live days (D-054). Only runs of the
    champion's own members count (an older run of the same name may mean other members),
    and their actual prices are dropped: the calibration reads them from the clean table,
    as known at each day."""
    done = {}
    for plan, recipe in FORECASTERS.items():
        found = [
            folder
            for folder in runs.glob(f"{recipe.name}-{plan}-*")
            if _members(folder) == list(recipe.members)
        ]
        # If two runs hold a day, the one that finished last wins.
        found.sort(key=_finished, reverse=True)
        count = 0
        for folder in found:
            for path in sorted((folder / "days").glob("*.parquet")):
                day = date.fromisoformat(path.stem)
                target = live.forecast_path(plan, day)
                if target.exists():
                    continue
                frame = pl.read_parquet(path)
                keep = [c for c in frame.columns if c not in ("actual", "target", "price")]
                live.save_forecast(plan, day, frame.select(keep), {"seeded_from": folder.name})
                count += 1
        done[plan] = count
    return done
