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


RECIPES: dict[str, Recipe] = {"naive_daily": NaiveDaily()}
