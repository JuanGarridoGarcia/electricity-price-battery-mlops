"""Made-up data for the model tests of step 3.3 (never real data, T-14).

`model_data` is the backtest data of `backtest_samples.synthetic` with every base feature
of step 2.4 added: the ones that sample lacks are random numbers drawn with a seed, the
same in both plans, and the forecasts for the delivery day are empty in the fallback plan
(D-031). `period_rows` gives the periods of some days with their Madrid hour and quarter,
for the tests of hours and quarters.
"""

import random
from collections.abc import Callable
from datetime import date, datetime, timedelta

import polars as pl

from electricity_battery.backtest.engine import BacktestData
from electricity_battery.features.catalogue import FEATURES
from electricity_battery.features.catalogue import columns as feature_columns
from electricity_battery.ingest.timeutil import MADRID, days
from tests.unit.backtest_samples import periods, synthetic

OFFICIAL_ONLY = [f.name for f in FEATURES if f.plans == ("official",)]


def period_rows(
    first: date, last: date, value: Callable[[date, datetime], float] | None = None
) -> pl.DataFrame:
    """Every period of the days `first` to `last`: delivery_day, delivery_start (UTC),
    resolution_min, Madrid hour and quarter, and `value` as target_price."""
    out = []
    for day in days(first, last):
        starts = periods(day)
        minutes = 60 if len(starts) <= 25 else 15
        for start in starts:
            local = start.astimezone(MADRID)
            out.append(
                {
                    "decision_day": day - timedelta(days=1),
                    "delivery_day": day,
                    "delivery_start": start,
                    "resolution_min": minutes,
                    "hour": local.hour,
                    "quarter": local.minute // 15,
                    "target_price": value(day, start) if value is not None else 0.0,
                }
            )
    return pl.DataFrame(out).with_columns(
        pl.col("delivery_start").cast(pl.Datetime("us", "UTC")),
        pl.col("resolution_min").cast(pl.Int16),
        pl.col("hour").cast(pl.Int8),
        pl.col("quarter").cast(pl.Int8),
    )


def model_data(
    first: date,
    last: date,
    *,
    seed: int = 0,
    target: Callable[[date, datetime], float] | None = None,
) -> BacktestData:
    """Backtest data with every base feature (see the module's docstring)."""
    data = synthetic(first, last, target=target)
    features = data.features
    missing = [c for c in feature_columns("official") if c not in features.columns]
    starts = features.select("delivery_start").unique().sort("delivery_start")
    rng = random.Random(seed)  # noqa: S311 (made-up data, not a secret)
    noise = starts.with_columns(
        [pl.Series(c, [rng.gauss(0.0, 1.0) for _ in range(starts.height)]) for c in missing]
    )
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid")
    official = pl.col("plan") == "official"
    features = (
        features.drop([c for c in missing if c in features.columns])
        .join(noise, on="delivery_start", how="left")
        .with_columns(
            [
                pl.when(official).then(pl.col(c)).otherwise(None).alias(c)
                for c in missing
                if c in OFFICIAL_ONLY
            ]
        )
        .with_columns(quarter=(local.dt.minute() // 15).cast(pl.Int8))
        .sort("plan", "delivery_start")
    )
    return BacktestData(features, data.history, data.version, data.begins)
