"""What deserves an e-mail (step 6.2): the model is worse than it was (D-089), or its margin
is no longer reliable (D-090).

Both follow the same rule on the official plan's 7-day mean: three judged days in a row
outside what is normal raise the warning, and the first judged day back inside ends it. A
day that cannot be judged neither counts nor ends anything (test T-306). The state is read
from every mean saved since the first live day, never kept apart, so a second run or a
recovered day gives the same answer.

A warning is not a problem of the flow (test T-310): the run is not marked as failed, and no
plan changes. Its issue is opened once and closed when it ends, with nothing in between
(test T-309). Drift warns of nothing on its own (D-088); its signals are in the text, to
look for the cause.
"""

from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery.monitoring.metrics import IN_PLACE, NARROW, needed
from electricity_battery.monitoring.store import DRIFT, MEANS, MonitoringStore

IN_A_ROW = 3
WINDOW = 7
DAYS_NEEDED = needed(WINDOW)  # with fewer live days in the window nothing is judged
PLAN = "official"
MODEL = "the model does worse than usual"
MARGIN = "the margin of the forecast is not reliable"
OUT = " <- outside"
PAGE = "https://juangarridogarcia.github.io/electricity-price-battery-mlops/monitoring.html"


@dataclass(frozen=True)
class State:
    """A warning after the last mean saved."""

    key: str
    active: bool
    streak: int  # judged days in a row outside, up to the last one
    since: date | None  # the first of them
    judged: int  # days judged so far: with none, nothing can be said
    last: dict[str, Any] | None  # the last judged day's mean


def replay(key: str, days: Iterable[tuple[dict[str, Any], bool | None]]) -> Iterator[State]:
    """The warning after each day: `days` holds each day's mean, the oldest first, and
    whether it is outside (None: it could not be judged)."""
    state = State(key, active=False, streak=0, since=None, judged=0, last=None)
    for row, outside in days:
        if outside is not None:
            streak = state.streak + 1 if outside else 0
            state = State(
                key,
                active=streak >= IN_A_ROW,
                streak=streak,
                since=(state.since or row["delivery_day"]) if outside else None,
                judged=state.judged + 1,
                last=row,
            )
        yield state


def verdicts(means: pl.DataFrame) -> dict[str, list[tuple[dict[str, Any], bool | None]]]:
    """Warning -> the official plan's 7-day means, the oldest first, and whether each is
    outside what is normal, from the rows of `means` of every live day."""
    rows: list[dict[str, Any]] = []
    if means.height:
        ours = means.filter(pl.col("subject") == PLAN, pl.col("window") == WINDOW)
        rows = ours.sort("delivery_day").to_dicts()
    # The days saved in step 6.1 have no judgement of the margin.
    margins = [None if r.get("interval") is None else r["interval"] != IN_PLACE for r in rows]
    return {
        MODEL: [(r, r["outside"]) for r in rows],
        MARGIN: list(zip(rows, margins, strict=True)),
    }


def states(means: pl.DataFrame) -> list[State]:
    """Both warnings after the last of the days."""
    nothing = State("", active=False, streak=0, since=None, judged=0, last=None)
    return [
        deque(replay(key, days), maxlen=1).pop() if days else replace(nothing, key=key)
        for key, days in verdicts(means).items()
    ]


def read(data_dir: Path) -> list[State]:
    return states(MonitoringStore(data_dir).read(MEANS, date.min, date.max))


def unusual(signals: pl.DataFrame) -> list[str]:
    """The inputs of the official plan unlike anything seen, by their 7-day window, on the
    last day of `signals`: only their names."""
    if not signals.height:
        return []
    of_plan = signals.filter(
        pl.col("plan") == PLAN,
        pl.col("window") == WINDOW,
        pl.col("delivery_day") == pl.col("delivery_day").max(),
    )
    return sorted(of_plan.filter(pl.col("signal"))["input"].to_list())


def text(state: State, inputs: Sequence[str]) -> str:
    """The body of a warning's issue: what is out, by how much and since when, in words."""
    row = state.last
    if not state.active or row is None:
        raise ValueError(f"{state.key!r} is not active: it has nothing to say")
    since = (
        f"since the delivery day {state.since}, {state.streak} judged days in a row "
        f"(last one: {row['delivery_day']})"
    )
    if state.key == MODEL:
        error_out = row["relative_error"] > row["relative_error_limit"]
        gain_out = row["gain"] < row["gain_limit"]
        lines = [
            f"The 7-day means of the official forecast have been outside what is normal {since}.",
            f"- Error, as a share of the error of the simple 7-day average: "
            f"{row['relative_error']:.1%} (normal: up to {row['relative_error_limit']:.1%})"
            f"{OUT if error_out else ''}.",
            f"- Euros a day over that same simple strategy: {row['gain']:+.2f} "
            f"(normal: {row['gain_limit']:+.2f} or more){OUT if gain_out else ''}.",
        ]
    else:
        how = "too narrow" if row["interval"] == NARROW else "too wide"
        lines = [
            f"The 80 % margin of the official forecast has been outside what is normal {since}.",
            f"- It is {how}: in the last 7 days it held the real price "
            f"{row['held_80']:.1%} of the time "
            f"(normal: {row['held_80_low']:.1%} to {row['held_80_high']:.1%}).",
        ]
    lines += [
        f"- Inputs of the last 7 days unlike any week seen before: {', '.join(inputs) or 'none'}.",
        "",
        "The battery's plan does not change because of this warning, and no model is replaced.",
        f"See {PAGE}",
    ]
    return "\n".join(lines)


def active(data_dir: Path) -> tuple[dict[str, str], set[str]]:
    """The active warnings (key -> text) and the ones that could be judged at least once."""
    found = read(data_dir)
    signals = MonitoringStore(data_dir).read(DRIFT, date.min, date.max)
    inputs = unusual(signals)
    return (
        {s.key: text(s, inputs) for s in found if s.active},
        {s.key for s in found if s.judged},
    )
