"""A made-up state of the daily flow for the tests of the public page (step 5.2). Never real
data (T-14): prices are a smooth made-up curve, plans come from the real optimiser.

`make_state` writes what the flow would have saved over a few days: a run record before
the first day, the three plans and the official forecast with its band, the plan used and
the euros of the evaluated days. It returns the clean-table rows of OMIE's made-up prices.
"""

import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import polars as pl

from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.daily import day_periods, plan_rows
from electricity_battery.live.state import IDLE, LiveStore

FIRST = date(2026, 12, 20)


def madrid(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=MADRID).astimezone(UTC)


def made_up_prices(day: date) -> pl.DataFrame:
    """A day of prices: cheap at midday, dear in the evening, a negative hour on Sundays."""
    periods = day_periods(day)
    n = periods.height
    shift = day.toordinal() % 7
    sunday = day.weekday() == 6
    values = [
        60
        + 35 * math.sin(2 * math.pi * (i / n - 0.3))
        + shift
        - (70 if sunday and i == n // 2 else 0)
        for i in range(n)
    ]
    return periods.with_columns(price=pl.Series(values))


@dataclass
class Layout:
    """What each day of the made-up state has."""

    first: date = FIRST
    days: int = 5
    evaluated: int = 4  # the first `evaluated` days have real prices and euros
    idle: set[date] = field(default_factory=set)
    safety: set[date] = field(default_factory=set)  # days that use the safety plan
    extra: list[date] = field(default_factory=list)  # more days (e.g. clock changes)

    def all_days(self) -> list[date]:
        return [self.first + timedelta(days=k) for k in range(self.days)] + list(self.extra)


def _euros(day: date, used: str) -> pl.DataFrame:
    base = 100 + day.toordinal() % 9
    values = {
        "official": base,
        "fallback": base - 3,
        "safety": base - 8,
        "mean7": base - 8,
        "fixed_rule": base - 12,
        "naive": base - 15,
        "perfect_foresight": base + 10,
    }
    paid = 0.0 if used == IDLE else values[used]
    rows = [{"strategy": k, "euros": float(v), "used": None} for k, v in values.items()]
    rows.append({"strategy": "used", "euros": paid, "used": used})
    best = values["perfect_foresight"]
    return pl.DataFrame(rows).with_columns(
        delivery_day=pl.lit(day),
        max_euros=pl.lit(float(best)),
        capture_rate=pl.col("euros") / best,
        mae=pl.lit(None, pl.Float64),
    )


_PLANS: dict[tuple[int, int], pl.DataFrame] = {}


def _plan(forecast: pl.DataFrame) -> pl.DataFrame:
    """The optimiser's plan of a made-up day; days of the same curve share it (a year of
    days is then 7 optimisations, not 365)."""
    day = forecast["delivery_day"][0]
    key = (day.toordinal() % 7, forecast.height)
    if key not in _PLANS:
        _PLANS[key] = plan_rows(
            forecast.select(
                "delivery_day", "delivery_start", "resolution_min",
                forecast_price=pl.col("prediction"),
            )
        )  # fmt: skip
    found = _PLANS[key]
    return found.with_columns(delivery_day=pl.lit(day), delivery_start=forecast["delivery_start"])


def make_state(data_dir: Path, layout: Layout | None = None) -> pl.DataFrame:
    """Write the made-up state into `data_dir/live`; returns OMIE's prices as clean rows."""
    lay = layout or Layout()
    live = LiveStore(data_dir)
    days = lay.all_days()
    started = madrid(min(days) - timedelta(days=1), 9, 35)
    live.save_run(
        "r0",
        {
            "run_id": "r0",
            "decision_day": (min(days) - timedelta(days=1)).isoformat(),
            "started_at": started.isoformat(),
            "ended_at": (started + timedelta(minutes=90)).isoformat(),
            "trigger": "clock",
            "where": "https://example.invalid/runs/1",
        },
    )
    evaluated = sorted(days)[: lay.evaluated]
    last_end = started
    clean = []
    for day in sorted(days):
        prices = made_up_prices(day)
        eve = day - timedelta(days=1)
        if day not in lay.idle:
            forecast = prices.with_columns(prediction=pl.col("price") + 4.0)
            plan = _plan(forecast)
            meta = {"plan": "official", "model_version": "3"}
            kinds = ("safety",) if day in lay.safety else ("official", "fallback", "safety")
            hours = {"official": (11, 2), "fallback": (10, 1), "safety": (9, 40)}
            for kind in kinds:
                live.save_plan(kind, day, plan, madrid(eve, *hours[kind]), meta)
            if day not in lay.safety:
                live.save_forecast(
                    "official",
                    day,
                    forecast.drop("price").with_columns(
                        calibrated_q10=pl.col("prediction") - 12.0,
                        calibrated_q90=pl.col("prediction") + 15.0,
                    ),
                    meta,
                )
        used = IDLE if day in lay.idle else ("safety" if day in lay.safety else "official")
        reason = "the official plan" if used == "official" else f"no {used} plan"
        live.save_choice(day, {"delivery_day": day.isoformat(), "used": used, "reason": reason})
        if day in evaluated:
            live.save_evaluation(day, _euros(day, used), {})
            clean.append(
                prices.select(
                    pl.lit(OMIE_ES.name).alias("series"),
                    "delivery_day",
                    "delivery_start",
                    known_at=pl.lit(madrid(eve, 14, 30)),
                    revision=pl.lit(1),
                    value=pl.col("price"),
                )
            )
        last_end = max(last_end, madrid(eve, 16, 30))
    live.save_run(
        "r9",
        {
            "run_id": "r9",
            "decision_day": max(days).isoformat(),
            "started_at": (last_end - timedelta(minutes=20)).isoformat(),
            "ended_at": last_end.isoformat(),
            "trigger": "clock",
        },
    )
    return pl.concat(clean) if clean else pl.DataFrame()
