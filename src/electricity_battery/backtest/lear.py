"""LEAR, the reference model of the literature (D-045), and its quantiles (D-048).

LEAR (Lasso Estimated AutoRegressive) as published by Lago, Marcjasz, De Schutter and Weron,
"Forecasting day-ahead electricity prices: A review of state-of-the-art algorithms, best
practices and an open-access benchmark", Applied Energy 293 (2021), and coded in
`epftoolbox` (https://github.com/jeslago/epftoolbox, `epftoolbox/models/_lear.py`, Apache
License 2.0). Written again here from that code, which is not installable on Python 3.14:

- One LASSO regression per Madrid hour of the delivery day T (24 models), each fed the whole
  day: the 24 prices of T-1, T-2, T-3 and T-7; for each of two REE forecasts (demand, and
  wind plus solar PV) its 24 values for T, T-1 and T-7; and 7 weekday dummies: 247 inputs.
  The fallback plan has no forecast for T (D-031): 199 inputs.
- Every input but the dummies, and the price, are scaled column by column with the
  "invariant" transform: asinh((x - median) / MAD), MAD the median absolute deviation
  divided by 0.6745 (the default of `statsmodels.robust.mad`), fitted on the training days.
- The penalty of each hour is chosen with LARS and Akaike's criterion, with the noise
  variance of the old scikit-learn formula that `epftoolbox` used (the variance of the
  target), and a plain LASSO is refitted with it.
- Windows: rolling 1,092 days by default; the ensemble averages the forecasts of 56, 84,
  1,092 and 1,456 days (D-040). Recalibrated every day.

Quantiles (D-048, "historical simulation"): a second LEAR, trained without the last 56
days of the window, forecasts those 56 days; the empirical quantiles of its errors at each
hour are added to the day's forecast. Then the quarter-hour profile of D-044.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import polars as pl
from joblib import Parallel, delayed  # type: ignore[import-untyped]
from sklearn.linear_model import Lasso, LassoLarsIC  # type: ignore[import-untyped]

from electricity_battery.backtest import quarters
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, column
from electricity_battery.backtest.quarters import HOURS, TARGET, QuarterProfile
from electricity_battery.backtest.recipes import FIRST_FEATURE_DAY, Expanding, Rolling, Window

PRICE_LAGS = {"price_lag1": 1, "price_lag2": 2, "price_lag3": 3, "price_lag7": 7}
# The two REE forecasts, for T, T-1 and T-7. Wind plus solar for T-1 is the sum of its parts
# (REE's wind + PV series is exactly that sum).
EXOGENOUS = {
    "demand": {"T": "demand_fc", "T-1": "demand_fc_lag1", "T-7": "demand_fc_lag7"},
    "wind_solar": {"T": "wind_solar_fc", "T-1": "_wind_solar_fc_lag1", "T-7": "wind_solar_fc_lag7"},
}
MAD_CONSTANT = 0.6745
MAX_ITER = 2500
ERROR_DAYS = 56  # D-048: the last 56 days are forecast out of sample for the errors
MIN_ERROR_DAYS = 28
ENSEMBLE_WINDOWS = (56, 84, 1092, 1456)
N_JOBS = min(4, os.cpu_count() or 1)


def _hourly_inputs(rows: pl.DataFrame) -> pl.DataFrame:
    rows = rows.with_columns(
        _wind_solar_fc_lag1=pl.col("wind_fc_lag1") + pl.col("solar_fc_lag1"),
    )
    wanted = [
        *PRICE_LAGS,
        *(name for spec in EXOGENOUS.values() for name in spec.values()),
        TARGET,
    ]
    present = [c for c in wanted if c in rows.columns]
    hourly = quarters.to_hours(rows, present)
    return quarters.fill_missing_hours(hourly, present)


def input_names(plan_has_forecasts: bool) -> list[str]:
    """The names of LEAR's inputs in order: 96 prices, 72 (or 48) per forecast, 7 days."""
    names = [f"{lag}_h{h:02d}" for lag in PRICE_LAGS for h in range(HOURS)]
    for series, days in EXOGENOUS.items():
        for when in days:
            if when == "T" and not plan_has_forecasts:
                continue
            names += [f"{series}_{when}_h{h:02d}" for h in range(HOURS)]
    return names + [f"weekday_{d}" for d in range(1, 8)]


def daily_matrix(rows: pl.DataFrame, plan_has_forecasts: bool) -> pl.DataFrame:
    """One row per delivery day: delivery_day, LEAR's inputs (`input_names`) and, when the
    rows have it, the 24 hourly prices `target_h00` to `target_h23`."""
    hourly = _hourly_inputs(rows)
    wide = hourly.select("delivery_day").unique().sort("delivery_day")
    for lag in PRICE_LAGS:
        wide = wide.join(_pivot(hourly, lag, lag), on="delivery_day", how="left")
    for series, days in EXOGENOUS.items():
        for when, source in days.items():
            if when == "T" and not plan_has_forecasts:
                continue
            wide = wide.join(_pivot(hourly, source, f"{series}_{when}"), on="delivery_day",
                             how="left")  # fmt: skip
    weekday = pl.col("delivery_day").dt.weekday()
    wide = wide.with_columns(
        [(weekday == d).cast(pl.Float64).alias(f"weekday_{d}") for d in range(1, 8)]
    )
    if TARGET in hourly.columns:
        wide = wide.join(_pivot(hourly, TARGET, "target"), on="delivery_day", how="left")
    return wide


def _pivot(hourly: pl.DataFrame, source: str, prefix: str) -> pl.DataFrame:
    if source not in hourly.columns:
        frame = hourly.select("delivery_day").unique()
        return frame.with_columns(
            [pl.lit(None, pl.Float64).alias(f"{prefix}_h{h:02d}") for h in range(HOURS)]
        )
    wide = hourly.select(
        "delivery_day",
        pl.format("{}_h{}", pl.lit(prefix), pl.col("hour").cast(pl.String).str.zfill(2)).alias(
            "_name"
        ),
        pl.col(source).cast(pl.Float64),
    ).pivot(on="_name", index="delivery_day", values=source)
    for h in range(HOURS):
        if f"{prefix}_h{h:02d}" not in wide.columns:
            wide = wide.with_columns(pl.lit(None, pl.Float64).alias(f"{prefix}_h{h:02d}"))
    return wide.select("delivery_day", *[f"{prefix}_h{h:02d}" for h in range(HOURS)])


# ---------------------------------------------------------------- the invariant scaler


@dataclass(frozen=True)
class InvariantScaler:
    """asinh((x - median) / MAD), column by column (`epftoolbox`'s "Invariant")."""

    median: np.ndarray
    mad: np.ndarray

    @classmethod
    def fit(cls, data: np.ndarray) -> InvariantScaler:
        median = np.median(data, axis=0)
        mad = np.median(np.abs(data - median), axis=0) / MAD_CONSTANT
        mad = np.where(mad > 0, mad, 1.0)  # a constant column stays centred, not divided by 0
        return cls(median, mad)

    def transform(self, data: np.ndarray) -> np.ndarray:
        out: np.ndarray = np.arcsinh((data - self.median) / self.mad)
        return out

    def inverse(self, data: np.ndarray) -> np.ndarray:
        out: np.ndarray = np.sinh(data) * self.mad + self.median
        return out


# ---------------------------------------------------------------- one LEAR fit


@dataclass(frozen=True)
class LearFit:
    """24 hourly LASSO models fitted on some days, ready to forecast."""

    inputs: list[str]
    x_scaler: InvariantScaler
    y_scalers: list[InvariantScaler]
    coefficients: np.ndarray  # 24 x inputs
    intercepts: np.ndarray  # 24
    alphas: np.ndarray  # 24

    def predict(self, matrix: pl.DataFrame) -> np.ndarray:
        """Forecasts (days x 24, EUR/MWh) for the days of `matrix`; NaN where an input is
        missing."""
        x = matrix.select(self.inputs).to_numpy().astype(float)
        scaled = _scale_inputs(self.x_scaler, x)
        out = np.full((x.shape[0], HOURS), np.nan)
        for h in range(HOURS):
            y = scaled @ self.coefficients[h] + self.intercepts[h]
            out[:, h] = self.y_scalers[h].inverse(y.reshape(-1, 1)).ravel()
        missing = np.isnan(x).any(axis=1)
        out[missing] = np.nan
        return out


def _scale_inputs(scaler: InvariantScaler, x: np.ndarray) -> np.ndarray:
    scaled = x.copy()
    scaled[:, :-7] = scaler.transform(x[:, :-7])  # weekday dummies stay 0 and 1
    return scaled


def _fit_hour(
    scaled: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, float, float, InvariantScaler]:
    """One hour: scale the price, choose the penalty with LARS and AIC, refit a LASSO."""
    y_scaler = InvariantScaler.fit(y)
    y_scaled = y_scaler.transform(y).ravel()
    variance = float(np.var(y_scaled))
    lars = LassoLarsIC(
        criterion="aic", max_iter=MAX_ITER, noise_variance=variance if variance > 0 else 1.0
    )
    lars.fit(scaled, y_scaled)
    alpha = float(lars.alpha_)
    if alpha > 0:
        lasso = Lasso(alpha=alpha, max_iter=MAX_ITER)
        lasso.fit(scaled, y_scaled)
        return lasso.coef_, float(lasso.intercept_), alpha, y_scaler
    # LARS chose no penalty: the end of its own path
    return lars.coef_, float(lars.intercept_), alpha, y_scaler


def fit_lear(matrix: pl.DataFrame, inputs: list[str]) -> LearFit | None:
    """LEAR on the complete days of `matrix` (inputs and 24 prices). None without enough
    days to fit (fewer than 8)."""
    targets = [f"target_h{h:02d}" for h in range(HOURS)]
    complete = matrix.drop_nulls([*inputs, *targets])
    if complete.height < 8:
        return None
    x = complete.select(inputs).to_numpy().astype(float)
    x_scaler = InvariantScaler.fit(x[:, :-7])
    scaled = _scale_inputs(x_scaler, x)
    hours = [
        complete.get_column(targets[h]).to_numpy().astype(float).reshape(-1, 1)
        for h in range(HOURS)
    ]
    # The 24 hours are independent: fitted on the cores of the machine (same results).
    results = Parallel(n_jobs=N_JOBS)(delayed(_fit_hour)(scaled, y) for y in hours)
    coefficients = np.array([r[0] for r in results])
    intercepts = np.array([r[1] for r in results])
    alphas = np.array([r[2] for r in results])
    y_scalers = [r[3] for r in results]
    return LearFit(inputs, x_scaler, y_scalers, coefficients, intercepts, alphas)


# ---------------------------------------------------------------- the recipe


def _window_days(train: pl.DataFrame, last: date, days: int | None) -> pl.DataFrame:
    if days is None:
        return train.filter(pl.col("delivery_day") <= last)
    return train.filter(pl.col("delivery_day").is_between(last - timedelta(days=days - 1), last))


@dataclass(frozen=True)
class LearModel:
    tuning: Mapping[str, Any]
    fits: tuple[LearFit, ...]
    error_offsets: pl.DataFrame | None  # hour and one column per level
    profile: QuarterProfile
    plan_has_forecasts: bool

    def _hourly(self, rows: pl.DataFrame) -> pl.DataFrame:
        matrix = daily_matrix(rows, self.plan_has_forecasts)
        if self.fits:
            forecasts = np.mean([fit.predict(matrix) for fit in self.fits], axis=0)
        else:  # too few complete days to fit: no forecast
            forecasts = np.full((matrix.height, HOURS), np.nan)
        days = matrix.get_column("delivery_day").to_list()
        out = pl.DataFrame(
            {
                "delivery_day": [d for d in days for _ in range(HOURS)],
                "hour": [h for _ in days for h in range(HOURS)],
                "prediction": forecasts.ravel().tolist(),
            },
            schema={"delivery_day": pl.Date, "hour": pl.Int8, "prediction": pl.Float64},
        ).with_columns(pl.col("prediction").fill_nan(None))
        if self.error_offsets is not None:
            out = out.join(self.error_offsets, on="hour", how="left").with_columns(
                [(pl.col("prediction") + pl.col(c)).alias(c) for c in COLUMNS]
            )
        else:
            out = out.with_columns([pl.lit(None, pl.Float64).alias(c) for c in COLUMNS])
        return out

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        point, _ = quarters.back_to_periods(rows, self._hourly(rows), self.profile)
        return point

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        _, levels = quarters.back_to_periods(rows, self._hourly(rows), self.profile)
        if levels is None:  # pragma: no cover (the hourly table always has the levels)
            raise ValueError("LEAR lost its quantile columns")
        return levels


@dataclass(frozen=True)
class Lear:
    """LEAR as published (D-045) with its out-of-sample error quantiles (D-048).
    `windows` are the training days of each model averaged (None: the whole recipe
    window); the recipe's window holds them plus the 56 days of errors."""

    name: str
    windows: tuple[int | None, ...]
    window: Window
    refit_every: int = 1
    retune_every: int = 1

    def params(self) -> dict[str, Any]:
        return {
            "model": "LEAR (Lago et al. 2021)",
            "windows": [w if w is not None else "whole window" for w in self.windows],
            "inputs": "prices T-1, T-2, T-3, T-7; demand and wind+solar forecasts T, T-1, T-7; "
            "weekday",
            "scaler": "invariant (asinh-median)",
            "penalty": "LARS with AIC, then LASSO",
            "quantiles": f"out-of-sample errors of the last {ERROR_DAYS} days, by hour",
            "error_quantiles": list(QUANTILES),
            "quarter_profile": f"{quarters.PROFILE_DAYS} days, at least "
            f"{quarters.PROFILE_MIN_DAYS} (D-044)",
        }

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> LearModel:
        has_forecasts = (
            "demand_fc" in train.columns and train.get_column("demand_fc").drop_nulls().len() > 0
        )
        inputs = input_names(has_forecasts)
        last: date = train.get_column("delivery_day").max()  # type: ignore[assignment]
        matrix = daily_matrix(train, has_forecasts)
        fits = tuple(
            f
            for f in (fit_lear(_rows_of(matrix, last, w), inputs) for w in self.windows)
            if f is not None
        )
        offsets = self._error_offsets(matrix, last, inputs)
        profile = QuarterProfile.fit(train)
        chosen = {
            "alphas": [[round(float(a), 8) for a in f.alphas] for f in fits],
            "error_days": None if offsets is None else ERROR_DAYS,
            **profile.describe(),
        }
        return LearModel(chosen, fits, offsets, profile, has_forecasts)

    def _error_offsets(
        self, matrix: pl.DataFrame, last: date, inputs: list[str]
    ) -> pl.DataFrame | None:
        """Errors of LEAR trained up to `last - 56` days on the 56 days after it, out of
        sample; their quantiles by hour."""
        cut = last - timedelta(days=ERROR_DAYS)
        held_out = tuple(
            f
            for f in (fit_lear(_rows_of(matrix, cut, w), inputs) for w in self.windows)
            if f is not None
        )
        if not held_out:
            return None
        later = matrix.filter(pl.col("delivery_day") > cut)
        if later.is_empty():
            return None
        forecasts = np.mean([fit.predict(later) for fit in held_out], axis=0)
        actual = later.select([f"target_h{h:02d}" for h in range(HOURS)]).to_numpy().astype(float)
        errors = actual - forecasts
        rows = []
        for h in range(HOURS):
            column_errors = errors[:, h][~np.isnan(errors[:, h])]
            if column_errors.size < MIN_ERROR_DAYS:
                return None
            rows.append(
                {"hour": h, **{column(q): float(np.quantile(column_errors, q)) for q in QUANTILES}}
            )
        return pl.DataFrame(rows).with_columns(pl.col("hour").cast(pl.Int8))


def _rows_of(matrix: pl.DataFrame, last: date, days: int | None) -> pl.DataFrame:
    return _window_days(matrix, last, days)


def lear_recipes() -> list[Lear]:
    """The LEAR recipes compared on validation: the published default window and ensemble
    (D-040), and D-013's expanding candidates."""
    span = ERROR_DAYS + max(ENSEMBLE_WINDOWS)
    return [
        Lear("lear_1092", (1092,), Rolling(1092 + ERROR_DAYS)),
        Lear("lear_ensemble", ENSEMBLE_WINDOWS, Rolling(span)),
        Lear("lear_from_2019", (None,), Expanding(FIRST_FEATURE_DAY)),
        Lear("lear_from_2023", (None,), Expanding(date(2023, 1, 1))),
    ]
