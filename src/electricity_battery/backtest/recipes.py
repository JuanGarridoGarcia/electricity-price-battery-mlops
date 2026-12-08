"""Recipes: what the backtest evaluates (D-039 to D-041).

A recipe is the whole way of producing a forecast: features, algorithm, how it tunes, its
training window and how often it retrains. A model is what a recipe produces from the data
up to one day. The backtest scores the recipe; live, the same recipe makes a new model
every k days.

A recipe receives data only through `fit` (its training rows) and `Model.predict` (the rows
of the day to forecast, without the target). It must not read data on its own: recipe
modules import nothing that reads the store (test T-101). With the same inputs it must give
the same output, so it fixes its random seeds (the leak audit checks it, test T-92).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol

import polars as pl

from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, column

FIRST_FEATURE_DAY = date(2019, 1, 2)  # first delivery day of the feature table


@dataclass(frozen=True)
class Expanding:
    """A fixed first delivery day; the window grows every day (D-040)."""

    start: date

    def first_day(self, last: date) -> date:
        return self.start

    def describe(self) -> str:
        return f"expanding from {self.start}"


@dataclass(frozen=True)
class Rolling:
    """The last `days` delivery days up to the decision day (D-040)."""

    days: int

    def __post_init__(self) -> None:
        if self.days < 1:
            raise ValueError("a rolling window needs at least one day")

    def first_day(self, last: date) -> date:
        return last - timedelta(days=self.days - 1)

    def describe(self) -> str:
        return f"rolling, last {self.days} days"


Window = Expanding | Rolling


class Model(Protocol):
    """What a recipe produces from the data up to one day."""

    @property
    def tuning(self) -> Mapping[str, Any]:
        """The settings it chose (on a re-tuning day) or was given."""
        ...  # pragma: no cover

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        """One forecast per row of `rows` (EUR/MWh), in the same order; null when the
        model cannot forecast a row."""
        ...  # pragma: no cover


class Recipe(Protocol):
    @property
    def name(self) -> str: ...  # pragma: no cover

    @property
    def window(self) -> Window: ...  # pragma: no cover

    @property
    def refit_every(self) -> int:
        """Retrain every k days of the period (D-041)."""
        ...  # pragma: no cover

    @property
    def retune_every(self) -> int:
        """Re-tune every m days; a multiple of refit_every (D-041)."""
        ...  # pragma: no cover

    def params(self) -> dict[str, Any]:
        """Everything that defines the recipe beyond the fields above (for the run id)."""
        ...  # pragma: no cover

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        """A model from `train` (features plus `target_price`). `tuning` is None on a
        re-tuning day (the recipe chooses its settings with its own past and returns them
        in `Model.tuning`); otherwise it is the last tuning, to be reused as it is."""
        ...  # pragma: no cover


# ---------------------------------------------------------------- the naive baseline


@dataclass(frozen=True)
class _SameAsToday:
    tuning: Mapping[str, Any]

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return rows.get_column("price_lag1").alias("prediction")


@dataclass(frozen=True)
class NaiveDaily:
    """Tomorrow's price of each period is today's price of the same period (`price_lag1`).
    The minimum every forecast must beat (guide 4.6); it learns nothing, so its window
    and retraining do not matter."""

    name: str = "naive_daily"
    window: Window = Expanding(FIRST_FEATURE_DAY)
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"column": "price_lag1"}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        return _SameAsToday(tuning={})


@dataclass(frozen=True)
class _Column:
    tuning: Mapping[str, Any]
    expression: pl.Expr

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return rows.select(self.expression.alias("prediction")).to_series()


@dataclass(frozen=True)
class NaiveWeekly:
    """The same period one week earlier (`price_lag7`, the same weekday as the delivery
    day): it keeps the weekly pattern that the daily naive breaks on Mondays and weekends."""

    name: str = "naive_weekly"
    window: Window = Expanding(FIRST_FEATURE_DAY)
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"column": "price_lag7"}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        return _Column({}, pl.col("price_lag7"))


WEEKLY_DAYS = (1, 6, 7)  # Monday, Saturday, Sunday (polars: Monday is 1)


@dataclass(frozen=True)
class NaiveMixed:
    """The classic naive of the literature: last week's price for Mondays, Saturdays and
    Sundays, whose yesterday is a different kind of day, and yesterday's for the rest."""

    name: str = "naive_mixed"
    window: Window = Expanding(FIRST_FEATURE_DAY)
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {"weekly_on": list(WEEKLY_DAYS), "otherwise": "price_lag1"}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        weekly = pl.col("delivery_day").dt.weekday().is_in(list(WEEKLY_DAYS))
        return _Column(
            {}, pl.when(weekly).then(pl.col("price_lag7")).otherwise(pl.col("price_lag1"))
        )


ERROR_DAYS = 56  # eight weeks of past errors
MIN_ERROR_DAYS = 28


@dataclass(frozen=True)
class _ErrorQuantiles:
    tuning: Mapping[str, Any]
    offsets: pl.DataFrame | None  # hour and one column per level

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return rows.get_column("price_lag1").alias("prediction")

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        if self.offsets is None:
            return pl.DataFrame(
                {c: [None] * rows.height for c in COLUMNS},
                schema=dict.fromkeys(COLUMNS, pl.Float64),
            )
        joined = (
            rows.select("hour", "price_lag1")
            .with_row_index("_row")
            .join(self.offsets, on="hour", how="left")
            .sort("_row")
        )
        return joined.select([(pl.col("price_lag1") + pl.col(c)).alias(c) for c in COLUMNS])


@dataclass(frozen=True)
class NaiveQuantiles:
    """The probabilistic naive (guide 4.6, D-043): the daily naive plus the empirical
    quantiles of its own errors (actual minus `price_lag1`) over the last 56 delivery days,
    at the same Madrid hour. With fewer than 28 days of errors it gives no quantiles."""

    name: str = "naive_quantiles"
    window: Window = Rolling(ERROR_DAYS)
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {
            "point": "price_lag1",
            "errors_days": ERROR_DAYS,
            "min_days": MIN_ERROR_DAYS,
            "by": "hour",
            "interpolation": "linear",
            "quantiles": list(QUANTILES),
        }

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        errors = train.select(
            "hour", "delivery_day", error=pl.col("target_price") - pl.col("price_lag1")
        ).drop_nulls("error")
        if errors.get_column("delivery_day").n_unique() < MIN_ERROR_DAYS:
            return _ErrorQuantiles({}, None)
        offsets = errors.group_by("hour").agg(
            [
                pl.col("error").quantile(q, interpolation="linear").alias(column(q))
                for q in QUANTILES
            ]
        )
        return _ErrorQuantiles({}, offsets)


RECIPES: dict[str, Recipe] = {
    r.name: r for r in (NaiveDaily(), NaiveWeekly(), NaiveMixed(), NaiveQuantiles())
}
