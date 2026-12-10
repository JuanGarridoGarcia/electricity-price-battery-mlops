"""Made-up forecasters for the registry tests of step 3.7 (never real data, T-14).

The registry pickles its forecasters, so these recipes and models live at module level
(closures cannot be pickled). `Shifted` is the probabilistic naive of step 3.2 (`price_lag1`
plus the quantiles of its own errors) moved by `shift` EUR/MWh; its tuning says which fit
tuned it, so the tests can follow the calendar of refits and tunings.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import polars as pl

from electricity_battery.backtest import engine
from electricity_battery.backtest.probabilistic import COLUMNS
from electricity_battery.backtest.recipes import Expanding, Model, NaiveQuantiles, Rolling
from electricity_battery.registry.forecaster import ForecasterRecipe
from tests.unit.model_samples import model_data

FIRST, LAST = date(2025, 1, 1), date(2025, 4, 30)
PLAN = "official"


@dataclass(frozen=True)
class ShiftedModel:
    tuning: Mapping[str, Any]
    inner: Model
    shift: float
    fitted_on: date

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return self.inner.predict(rows) + self.shift

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        levels: pl.DataFrame = self.inner.predict_quantiles(rows)  # type: ignore[attr-defined]
        return levels.select([pl.col(c) + self.shift for c in COLUMNS])


@dataclass
class Shifted:
    """The probabilistic naive moved by `shift`; counts its fits."""

    name: str
    shift: float = 0.0
    window: Expanding | Rolling = field(default_factory=lambda: Rolling(56))
    refit_every: int = 1
    retune_every: int = 1
    fits: int = 0

    def params(self) -> dict[str, Any]:
        return {"shift": self.shift}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> Model:
        self.fits += 1
        last: date = train.get_column("delivery_day").max()  # type: ignore[assignment]
        chosen = dict(tuning) if tuning is not None else {"tuned_on": last.isoformat()}
        inner = NaiveQuantiles().fit(train, None)
        return ShiftedModel(chosen, inner, self.shift, last)


def recipes(**changes: Any) -> dict[str, Shifted]:
    """Two members, `a` (daily) and `b` (weekly, tuned every 28 days)."""
    return {
        "a": Shifted("a", **changes.get("a", {})),
        "b": Shifted("b", refit_every=7, retune_every=28, **changes.get("b", {})),
    }


RECIPE = ForecasterRecipe("pair", PLAN, ("a", "b"))


def data() -> engine.BacktestData:
    return model_data(FIRST, LAST)


@dataclass(frozen=True)
class NullModel:
    """Forecasts nothing: every point and level is null (the forecast gate must fail)."""

    tuning: Mapping[str, Any] = field(default_factory=dict)

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return pl.Series("prediction", [None] * rows.height, dtype=pl.Float64)

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        return pl.DataFrame({c: pl.Series([None] * rows.height, dtype=pl.Float64) for c in COLUMNS})


@dataclass(frozen=True)
class CrossedModel:
    """Levels in the wrong order: the 5 % level above the 95 % one."""

    tuning: Mapping[str, Any] = field(default_factory=dict)

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        return pl.Series("prediction", [50.0] * rows.height, dtype=pl.Float64)

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        values = {c: [100.0 - 10.0 * i] * rows.height for i, c in enumerate(COLUMNS)}
        return pl.DataFrame(values, schema=dict.fromkeys(COLUMNS, pl.Float64))
