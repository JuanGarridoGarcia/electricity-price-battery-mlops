"""Made-up days for the tests of the monitoring (steps 6.1 and 6.2): a history of the model
with noise from day to day, its limits, and what the evening run saves of it. Never real
data (T-14)."""

import json
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from electricity_battery.monitoring import limits, metrics, notices
from electricity_battery.monitoring.drift import SCHEMA as DRIFT_SCHEMA
from electricity_battery.monitoring.store import DRIFT, MEANS, MonitoringStore
from electricity_battery.registry.forecaster import FORECASTERS

DAY = date(2026, 12, 16)
SPEC = json.dumps(FORECASTERS["official"].as_dict(), sort_keys=True)
INPUTS = ("demand_fc", "price_lag1", "solar_fc", "wind_fc")


def history(
    n: int, *, ratio: float = 0.55, gain: float = 8.0, seed: int = 0, origin: str = "live",
    first: date = DAY, held: float = 0.78,
) -> pl.DataFrame:  # fmt: skip
    """`n` made-up days: the 7-day mean misses by about 25 EUR/MWh and the official plan by
    `ratio` of it, earning `gain` EUR more, both with noise from day to day.
    Its 80 % interval holds the price a share `held` of the time, on average."""
    rng = np.random.default_rng(seed)
    other = rng.gamma(6, 25 / 6, n)
    euros = rng.normal(150, 40, n)
    # Its own draws, so that they do not move the others.
    inside = np.clip(np.random.default_rng(seed + 1000).normal(held, 0.18, n), 0.0, 1.0)
    parts = {
        "mean7": (other, euros),
        "official": (other * ratio * rng.lognormal(0, 0.35, n), euros + rng.normal(gain, 18, n)),
    }
    return pl.concat(
        [
            pl.DataFrame(
                {
                    "delivery_day": [first + timedelta(days=k) for k in range(n)],
                    "strategy": [name] * n,
                    "mae": mae,
                    "euros": earned,
                    "max_euros": euros + 25,
                    "pinball": mae / 3,
                    "held_80": inside,
                    "origin": [origin] * n,
                }
            )
            for name, (mae, earned) in parts.items()
        ]
    )


def limits_of_history(n: int = 730, spec: str = SPEC) -> dict[str, Any]:
    daily = history(n, seed=1, origin="backtest", first=date(2024, 12, 1))
    return limits.limits_of(daily, "official", spec)


def means_of(
    daily: pl.DataFrame, normal: dict[str, Any] | None = None, why: str = ""
) -> pl.DataFrame:
    """The judged means of every day of `daily`, as the evening run saves them."""
    days = daily["delivery_day"].unique().sort().to_list()
    found = [
        metrics.judge(metrics.window(daily, "official", day, size), normal, why)
        for day in days
        for size in metrics.WINDOWS
    ]
    return metrics.as_table(found)


def verdict(day: date, outside: bool | None, interval: str | None = "ok") -> dict[str, Any]:
    """One 7-day mean of the official plan already judged."""
    return {
        **dict.fromkeys(metrics.WINDOW_SCHEMA),
        "delivery_day": day, "subject": notices.PLAN, "window": 7, "days": 7, "missing": "",
        "complete": True, "relative_error": 0.95 if outside else 0.55, "gain": 1.5,
        "held_80": {"narrow": 0.41, "wide": 0.99}.get(interval or "", 0.78),
        "relative_error_limit": 0.873, "gain_limit": -3.25,
        "held_80_low": 0.561, "held_80_high": 0.954,
        "outside": outside, "interval": interval, "note": "",
    }  # fmt: skip


def table_of(rows: Iterable[dict[str, Any]]) -> pl.DataFrame:
    return metrics.as_table(list(rows))


def signals_of(day: date, unusual: Iterable[str] = (), plan: str = "official") -> pl.DataFrame:
    """The drift of a day: `unusual` names the inputs out of the ordinary."""
    odd = set(unusual)
    rows = [
        {
            **dict.fromkeys(DRIFT_SCHEMA),
            "delivery_day": day, "plan": plan, "window": size, "input": name, "group": "made up",
            "distance": 12345.678 if name in odd else 0.1, "limit": 1.0, "signal": name in odd,
            "mean_now": 98765.432, "mean_alike": 87654.321, "note": "",
        }
        for size in metrics.WINDOWS
        for name in INPUTS
    ]  # fmt: skip
    return pl.DataFrame(rows, schema=DRIFT_SCHEMA)


def save_days(data_dir: Path, means: pl.DataFrame, unusual: Iterable[str] = ()) -> None:
    """Write what the evening run keeps of each day of `means`."""
    store = MonitoringStore(data_dir)
    odd = tuple(unusual)
    for (day,), rows in means.group_by("delivery_day", maintain_order=True):
        assert isinstance(day, date)
        store.save(MEANS, day, rows)
        store.save(DRIFT, day, signals_of(day, odd))


def days_from(first: date, count: int) -> list[date]:
    return [first + timedelta(days=k) for k in range(count)]
