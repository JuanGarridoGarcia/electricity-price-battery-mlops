"""The `monitor` command: what the monitoring says of the last days (step 6.1)."""

import argparse
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring.health import health
from electricity_battery.monitoring.run import check
from electricity_battery.monitoring.store import DRIFT, MEANS, METRICS, MonitoringStore


def add_parser(commands: Any) -> None:
    cmd = commands.add_parser("monitor", help="scores, drift and health of the flow (step 6.1)")
    actions = cmd.add_subparsers(dest="action", required=True)
    show = actions.add_parser("report", help="the last evaluated days")
    show.add_argument("--days", type=int, default=7)
    show.add_argument("--last", type=date.fromisoformat, help="last day (default: the last one)")


def report(data_dir: Path, days: int, last: date | None = None) -> tuple[str, bool]:
    """The report as text, and whether every evaluated day in it has been watched. It shows
    scores and signals, never the values of an input (T-253)."""
    live, store = LiveStore(data_dir), MonitoringStore(data_dir)
    folder = live.root / "evaluations"
    evaluated = sorted(date.fromisoformat(p.stem) for p in folder.glob("*.parquet"))
    end = last or (evaluated[-1] if evaluated else None)
    if end is None:
        return "no live day has been evaluated yet", False
    first = end - timedelta(days=days - 1)
    asked = [d for d in evaluated if first <= d <= end]
    found = check(data_dir, asked)
    parts = [f"Days {first} to {end}: {len(asked)} evaluated"]
    scores, judged = store.read(METRICS, first, end), store.read(MEANS, first, end)
    signals = store.read(DRIFT, first, end)
    with pl.Config(
        tbl_rows=-1, tbl_cols=-1, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True,
        float_precision=2, tbl_width_chars=200, fmt_str_lengths=80,
    ):  # fmt: skip
        if scores.height:
            shown = scores.filter(pl.col("strategy") != "perfect_foresight").drop("origin", "used")
            parts.append(f"Scores (EUR/MWh, EUR, shares)\n{shown}")
        if judged.height:
            newest = judged.filter(pl.col("delivery_day") == pl.col("delivery_day").max())
            shown = newest.select(
                "subject", "window", "days", "relative_error", "relative_error_limit", "gain",
                "gain_limit", "outside", "note",
            )  # fmt: skip
            parts.append(f"Means to {newest['delivery_day'][0]}\n{shown}")
        if signals.height:
            newest = signals.filter(pl.col("delivery_day") == pl.col("delivery_day").max())
            shown = newest.filter(pl.col("signal")).select(
                "plan", "window", "input", "distance", "limit", "alike_from", "alike_to"
            )
            unmeasured = newest["signal"].null_count()
            parts.append(
                f"Drift on {newest['delivery_day'][0]}: {shown.height} signals of "
                f"{newest.height - unmeasured} measured, {unmeasured} not measurable"
                + (f"\n{shown}" if shown.height else "")
            )
        parts.append(f"Health\n{health(live, asked)}")
    parts.append(
        "Every evaluated day has been watched"
        if found.accepted
        else "Missing: " + ("; ".join(found.lacking) or "no evaluated day")
    )
    return "\n\n".join(parts), found.accepted


def main(args: argparse.Namespace, data_dir: Path) -> int:
    text, accepted = report(data_dir, args.days, args.last)
    print(text)
    return 0 if accepted else 1
