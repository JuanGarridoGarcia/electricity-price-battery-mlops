"""Made-up data and recipes for the backtest tests (never real data, T-14).

Every price says where it comes from: the actual price of a period is
`100 * n + Madrid hour + quarter / 4`, where n counts the delivery days from `first`;
`price_lag1` and `price_lag7` of a row are the actual price of the same period one day and
one week earlier, so the naive forecasts can be checked by hand.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

from electricity_battery.backtest.engine import BacktestData
from electricity_battery.backtest.recipes import Expanding, Rolling
from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.clean.query import PLANS, decision_time
from electricity_battery.ingest.timeutil import MADRID, day_end_utc, day_start_utc, days

QUARTER_HOUR_FROM = date(2025, 10, 1)
FROM_2019 = Expanding(date(2019, 1, 2))
IBERIAN = (date(2022, 6, 15), date(2023, 12, 31))


def periods(day: date) -> list[datetime]:
    """Every period start (UTC) of a Madrid day: hours before 1 Oct 2025, quarters after."""
    step = timedelta(minutes=15 if day >= QUARTER_HOUR_FROM else 60)
    out, at = [], day_start_utc(day)
    while at < day_end_utc(day):
        out.append(at)
        at += step
    return out


def actual(first: date, day: date, start: datetime) -> float:
    local = start.astimezone(MADRID)
    return 100.0 * (day - first).days + local.hour + (local.minute // 15) / 4


def synthetic(
    first: date,
    last: date,
    *,
    target: Callable[[date, datetime], float] | None = None,
    missing_target: tuple[datetime, ...] = (),
    plans: tuple[str, ...] = tuple(PLANS),
    version: str = "data-test-00000000",
) -> BacktestData:
    """Feature rows for delivery days `first` to `last` (both plans) and OMIE's price of
    every period, known at its calendar hour (D-032)."""
    value = target or (lambda day, start: actual(first, day, start))
    feature_rows, history_rows = [], []
    for day in days(first, last):
        minutes = 15 if day >= QUARTER_HOUR_FROM else 60
        for start in periods(day):
            local = start.astimezone(MADRID)
            yesterday = start - timedelta(days=1)
            last_week = start - timedelta(days=7)
            if start not in missing_target:
                history_rows.append(
                    {
                        "series": OMIE_ES.name,
                        "delivery_day": day,
                        "delivery_start": start,
                        "value": value(day, start),
                        "known_at": OMIE_ES.known_at(day),
                        "revision": 1,
                    }
                )
            for plan in plans:
                feature_rows.append(
                    {
                        "decision_day": day - timedelta(days=1),
                        "plan": plan,
                        "decision_at": decision_time(day - timedelta(days=1), plan),
                        "delivery_day": day,
                        "delivery_start": start,
                        "resolution_min": minutes,
                        "hour": local.hour,
                        "price_lag1": value(day - timedelta(days=1), yesterday),
                        "price_lag7": value(day - timedelta(days=7), last_week),
                        "x": float((day - first).days % 7),
                        "quarter_hour_market": day >= QUARTER_HOUR_FROM,
                        "iberian_exception": IBERIAN[0] <= day <= IBERIAN[1],
                    }
                )
    utc = pl.Datetime("us", "UTC")
    features = pl.DataFrame(feature_rows).with_columns(
        pl.col("delivery_start").cast(utc),
        pl.col("decision_at").cast(utc),
        pl.col("resolution_min").cast(pl.Int16),
        pl.col("hour").cast(pl.Int8),
    )
    history = pl.DataFrame(history_rows).with_columns(
        pl.col("delivery_start").cast(utc),
        pl.col("known_at").cast(utc),
        pl.col("revision").cast(pl.Int16),
    )
    return BacktestData(features, history, version, begins=first)


# ---------------------------------------------------------------- recipes for the tests


@dataclass
class _Model:
    tuning: Mapping[str, Any]
    predictor: Callable[[pl.DataFrame], pl.Series]

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return self.predictor(rows)


@dataclass
class Spy:
    """A recipe that records what it is given. Its forecast is `price_lag1` plus 1000 times
    the days from 2000-01-01 to the last delivery day it trained with, so a forecast says
    which model made it. Re-tuning stores the number of the fit that tuned."""

    name: str = "spy"
    window: Expanding | Rolling = FROM_2019
    refit_every: int = 1
    retune_every: int = 1
    trains: list[pl.DataFrame] = field(default_factory=list)
    tunings: list[Mapping[str, Any] | None] = field(default_factory=list)
    predicted: list[pl.DataFrame] = field(default_factory=list)
    fail_on: date | None = None

    def params(self) -> dict[str, Any]:
        return {"kind": "spy"}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> _Model:
        number = len(self.trains)
        self.trains.append(train)
        self.tunings.append(tuning)
        chosen = dict(tuning) if tuning is not None else {"tuned_by_fit": number}
        last_day: date = train.get_column("delivery_day").max()  # type: ignore[assignment]

        def predictor(rows: pl.DataFrame) -> pl.Series:
            self.predicted.append(rows)
            day = rows.get_column("delivery_day")[0]
            if self.fail_on is not None and day == self.fail_on:
                self.fail_on = None  # fail once: the stop of a run
                raise RuntimeError(f"stopped on {day}")
            offset = 1000.0 * (last_day - date(2000, 1, 1)).days
            return rows.get_column("price_lag1") + offset

        return _Model(chosen, predictor)


@dataclass(frozen=True)
class Constant:
    value: float = 50.0
    name: str = "constant"
    window: Expanding | Rolling = FROM_2019
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"value": self.value}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> _Model:
        return _Model({}, lambda rows: pl.Series([self.value] * rows.height))


@dataclass(frozen=True)
class FromFunction:
    """A recipe whose model is `predictor(train, rows)`."""

    predictor: Callable[[pl.DataFrame, pl.DataFrame], pl.Series]
    name: str = "function"
    window: Expanding | Rolling = FROM_2019
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"function": self.predictor.__name__}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> _Model:
        return _Model({}, lambda rows: self.predictor(train, rows))
