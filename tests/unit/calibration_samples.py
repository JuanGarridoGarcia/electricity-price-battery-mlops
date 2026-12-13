"""Made-up runs for the tests of step 3.5 (never real data, T-14).

`gaussian` gives prices of known distribution: each period is a level `mu` (a daily shape)
plus `sigma_true` times a standard normal noise, correlated between consecutive periods
with `rho`. `fake_run` writes a finished run folder whose quantiles are those of a normal
distribution with `sigma_forecast` around the same level: too narrow when `sigma_forecast`
is below `sigma_true`, too wide above it, honest when equal.
"""

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
from scipy import stats  # type: ignore[import-untyped]

from electricity_battery.backtest import engine
from electricity_battery.backtest.engine import DAY_COLUMNS, BacktestData
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, REORDERED
from electricity_battery.ingest.timeutil import MADRID, days
from tests.unit.backtest_samples import QUARTER_HOUR_FROM, periods, synthetic

Z = np.array([stats.norm.ppf(q) for q in QUANTILES])


def level(start: datetime) -> float:
    """A daily shape: 60 EUR/MWh with a dip at 14:00 and a peak at 21:00."""
    hour = start.astimezone(MADRID).hour + start.astimezone(MADRID).minute / 60
    return float(
        60.0 - 20.0 * np.exp(-((hour - 14) ** 2) / 8) + 25.0 * np.exp(-((hour - 21) ** 2) / 4)
    )


def gaussian(
    first: date,
    last: date,
    sigma_true: Callable[[date], float] | float,
    rho: float = 0.0,
    seed: int = 1,
) -> tuple[BacktestData, dict[datetime, float]]:
    """Synthetic backtest data whose price is `level + sigma_true * noise`; the noise of
    each day is an AR(1) series over its periods with correlation `rho`."""
    rng = np.random.default_rng(seed)
    noise: dict[datetime, float] = {}
    for day in days(first, last):
        previous = rng.normal()
        for start in periods(day):
            previous = rho * previous + np.sqrt(1 - rho**2) * rng.normal()
            noise[start] = previous

    def sigma(day: date) -> float:
        return sigma_true(day) if callable(sigma_true) else sigma_true

    def target(day: date, start: datetime) -> float:
        return level(start) + sigma(day) * noise.get(start, 0.0)

    return synthetic(first, last, target=target, plans=("official",)), noise


def day_frame(day: date, sigma_forecast: float, plan: str = "official") -> pl.DataFrame:
    """A day file of a run: normal quantiles with `sigma_forecast` around the level."""
    starts = periods(day)
    centre = np.array([level(s) for s in starts])
    quantiles = centre[:, None] + sigma_forecast * Z[None, :]
    minutes = 15 if day >= QUARTER_HOUR_FROM else 60
    frame = pl.DataFrame(
        {
            "decision_day": [day - timedelta(days=1)] * len(starts),
            "plan": [plan] * len(starts),
            "delivery_day": [day] * len(starts),
            "delivery_start": starts,
            "resolution_min": [minutes] * len(starts),
            "quarter_hour_market": [day >= QUARTER_HOUR_FROM] * len(starts),
            "iberian_exception": [False] * len(starts),
            "prediction": centre,
            "note": [None] * len(starts),
            **{c: quantiles[:, i] for i, c in enumerate(COLUMNS)},
            REORDERED: [False] * len(starts),
        },
        schema_overrides={"delivery_start": pl.Datetime("us", "UTC"), "note": pl.String},
    )
    return frame.select(*DAY_COLUMNS, "prediction", "note", *COLUMNS, REORDERED)


def fake_run(
    root: Path,
    data: BacktestData,
    first: date,
    last: date,
    sigma_forecast: float | Callable[[date], float] = 1.0,
    *,
    recipe: str = "fake",
    plan: str = "official",
    audit: str = "passed",
    quantiles: bool = True,
    frames: dict[date, pl.DataFrame] | None = None,
) -> Path:
    """A finished run folder of `recipe` over `first` to `last` (day files, spec, audit,
    predictions, summary), as the engine writes them."""
    spec = {
        "recipe": recipe,
        "params": {"made_up": True, "sigma": str(sigma_forecast)},
        "window": "none",
        "refit_every": 1,
        "retune_every": 1,
        "plan": plan,
        "period": engine.period_of(first, last),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "data_version": data.version,
        "commit": "t143",
    }
    folder = root / f"{recipe}-{plan}-{spec['period']}-{abs(hash(json.dumps(spec))) % 10**12:012d}"
    all_days = list(days(first, last))
    for day in all_days:
        if frames is not None and day in frames:
            frame = frames[day]
        else:
            s = sigma_forecast(day) if callable(sigma_forecast) else sigma_forecast
            frame = day_frame(day, s, plan)
        if not quantiles:
            frame = frame.drop(*COLUMNS, REORDERED)
        (folder / "days").mkdir(parents=True, exist_ok=True)
        frame.write_parquet(folder / "days" / f"{day.isoformat()}.parquet")
    (folder / "spec.json").write_text(json.dumps(spec))
    (folder / "audit.json").write_text(json.dumps({"result": audit}))
    engine.scored(folder, all_days, data).write_parquet(folder / "predictions.parquet")
    (folder / "summary.json").write_text("{}")
    return folder
