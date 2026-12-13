"""Conformal recalibration of the quantile forecasts of a finished run (step 3.5, D-054).

For each delivery day, each central interval (5-95, 10-90, 25-75) is widened or narrowed by
the same amount in every period of the day. The amount comes from the days before it: for
every past period, its conformal score is how far the actual price fell outside the interval
(negative when inside):

    score = max(low - price, price - high)

and the amount is the score that the interval's share of the past time (80 % for 10-90) does
not exceed, with the finite-sample correction of split conformal prediction: the smallest
score whose cumulative weight reaches level * (W + 1), W the total weight of the window in
hours (a quarter weighs 1/4, so every day weighs the same whatever its periods; test T-146).
With only hourly periods that is the classic ceil((n + 1) * level) / n quantile; when the
window is too short for it, the largest score (test T-144). The median is never touched.

The window is `window` calendar days before the delivery day; days without a forecast are
skipped. A day is calibrated only when the window holds at least `MIN_DAYS` days with
scores; the first days of a run are kept as they were and marked (test T-145). Each past
price is the version known at the decision time of the day being calibrated (D-032), so the
day's calibration uses nothing that was unknown when its forecast was made.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from electricity_battery.backtest import probabilistic

PAIRS: tuple[tuple[float, float], ...] = ((0.05, 0.95), (0.10, 0.90), (0.25, 0.75))
WINDOWS = (56, 182)  # D-054 and D-055, with Juan's reservation: both are measured
MIN_DAYS = 28
METHOD = (
    "split conformal recalibration of each central interval (5-95, 10-90, 25-75), one "
    "amount per day and interval for every period, from the scores of the days in the "
    "window; median unchanged"
)
CALIBRATED = "calibrated"


class CalibrationError(ValueError):
    """A run that cannot be calibrated."""


def pair_columns(pair: tuple[float, float]) -> tuple[str, str]:
    return probabilistic.column(pair[0]), probabilistic.column(pair[1])


def scores(frame: pl.DataFrame, pair: tuple[float, float], actual: str) -> pl.Expr:
    """The conformal score of each period of `frame` for one interval."""
    low, high = pair_columns(pair)
    return pl.max_horizontal(pl.col(low) - pl.col(actual), pl.col(actual) - pl.col(high))


def adjustment(values: np.ndarray, weights: np.ndarray, level: float) -> float:
    """The amount that widens an interval of nominal `level` (test T-144): the smallest
    score whose cumulative weight reaches level * (W + 1), or the largest score."""
    if values.size == 0:
        raise CalibrationError("no scores to calibrate with")
    order = np.argsort(values, kind="stable")
    sorted_values = values[order]
    cumulative = np.cumsum(weights[order])
    target = level * (float(cumulative[-1]) + 1.0)
    index = int(np.searchsorted(cumulative, target - 1e-9, side="left"))
    if index >= sorted_values.size:
        return float(sorted_values[-1])
    return float(sorted_values[index])


def apply(day: pl.DataFrame, amounts: dict[tuple[float, float], float]) -> pl.DataFrame:
    """The day's quantiles with each interval moved out (or in) by its amount; levels that
    cross afterwards are put back in order and the period is marked (test T-146)."""
    moved = day.with_columns(
        expr
        for pair, amount in amounts.items()
        for expr in (
            (pl.col(pair_columns(pair)[0]) - amount).alias(pair_columns(pair)[0]),
            (pl.col(pair_columns(pair)[1]) + amount).alias(pair_columns(pair)[1]),
        )
    )
    columns = list(probabilistic.COLUMNS)
    values = moved.select(columns).to_numpy()
    ordered = np.sort(values, axis=1)
    crossed = ~np.all(np.isclose(values, ordered, equal_nan=True) | np.isnan(values), axis=1)
    before = (
        day.get_column(probabilistic.REORDERED).fill_null(False).to_numpy()
        if probabilistic.REORDERED in day.columns
        else np.zeros(day.height, dtype=bool)
    )
    out = moved.with_columns(pl.Series(c, ordered[:, i]) for i, c in enumerate(columns))
    return out.with_columns(pl.Series(probabilistic.REORDERED, before | crossed))


def window_days(day: date, window: int) -> tuple[date, date]:
    """The first and last delivery day of the window of `day`."""
    return day - timedelta(days=window), day - timedelta(days=1)


def calibrate_day(
    day: date,
    forecast: pl.DataFrame,
    past: pl.DataFrame,
    window: int,
    min_days: int = MIN_DAYS,
) -> tuple[pl.DataFrame, dict[str, object]]:
    """Calibrate one day's forecast (`forecast`, its day file) with `past`: the forecasts of
    earlier days with the column `known_price` (the price known at the day's decision
    time). Returns the day file with the `calibrated` column and a record of the amounts."""
    first, last = window_days(day, window)
    usable = past.filter(
        pl.col("delivery_day").is_between(first, last),
        pl.col("known_price").is_not_null(),
        *[pl.col(c).is_not_null() for c in probabilistic.COLUMNS],
    )
    n_days = usable.get_column("delivery_day").n_unique()
    record: dict[str, object] = {"delivery_day": day, "days_in_window": n_days}
    if n_days < min_days or forecast.get_column(probabilistic.COLUMNS[0]).is_null().all():
        record[CALIBRATED] = False
        for pair in PAIRS:
            record[_amount_name(pair)] = None
        return forecast.with_columns(pl.lit(False).alias(CALIBRATED)), record
    weights = (usable.get_column("resolution_min").cast(pl.Float64) / 60.0).to_numpy()
    amounts = {}
    for pair in PAIRS:
        values = usable.select(scores(usable, pair, "known_price")).to_series().to_numpy()
        amounts[pair] = adjustment(values, weights, pair[1] - pair[0])
        record[_amount_name(pair)] = amounts[pair]
    record[CALIBRATED] = True
    return apply(forecast, amounts).with_columns(pl.lit(True).alias(CALIBRATED)), record


def _amount_name(pair: tuple[float, float]) -> str:
    low, high = pair_columns(pair)
    return f"amount_{low}_{high}"


def nominal(pair: tuple[float, float]) -> int:
    return round(100 * (pair[1] - pair[0]))


def check_window(window: int, min_days: int = MIN_DAYS) -> None:
    if window < min_days:
        raise CalibrationError(f"a window of {window} days is shorter than {min_days} days")
