"""From periods to hours and back, and the shape of the quarter-hours inside each hour
(D-044).

The classical models (LEAR, LightGBM) learn and forecast hours: years of history are
hourly, and the quarter-hour market only started on 1 October 2025. On a quarter-hour day
the hourly target is the mean of its four quarters. The forecast then goes back to every
period of the delivery day, and a profile shared by every model adds to each quarter its
usual distance from its hour (test T-112, T-113).

Clock changes: the autumn day has two 02:00 to 03:00 (both are the same Madrid hour, so they
are averaged, as `epftoolbox` does) and the spring day has none (models that need 24 hours
fill it with the mean of 01:00 and 03:00); on the way back, every period takes the forecast
of its Madrid hour.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

import numpy as np
import polars as pl

from electricity_battery.backtest.probabilistic import COLUMNS

TARGET = "target_price"
PROFILE_DAYS = 56  # eight weeks of quarter-hour days (D-044)
PROFILE_MIN_DAYS = 14
HOURS = 24


def _groups(frame: pl.DataFrame, keys: Sequence[str]) -> np.ndarray:
    """Group number of each row of `frame`, sorted by `keys`: 0, 0, 1, 1, 1, 2..."""
    changed = pl.any_horizontal([pl.col(k) != pl.col(k).shift(1) for k in keys]).fill_null(True)
    out: np.ndarray = frame.select(changed.cast(pl.Int64).cum_sum() - 1).to_series().to_numpy()
    return out


def _sums(groups: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Sum of `values` by group, added in the order of the rows (numpy's bincount), so the
    same data always gives the same bits. Polars' parallel group sums may add in another
    order from one call to the next (E-029)."""
    out: np.ndarray = np.bincount(groups, weights=values)
    return out


def to_hours(rows: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    """One row per delivery day and Madrid hour: `columns` averaged over the periods of
    the hour, weighted by their minutes (an hourly day keeps its value; the two autumn
    02:00 periods are averaged). Keeps decision_day, delivery_day and hour; the
    calendar of the day (weekday and so on) is the same in every period of the hour."""
    keys = [k for k in ("decision_day", "delivery_day", "hour") if k in rows.columns]
    present = [c for c in columns if c in rows.columns and c not in keys]
    order = [*keys, "delivery_start"] if "delivery_start" in rows.columns else keys
    rows = rows.sort(order)
    groups = _groups(rows, keys)
    starts = np.flatnonzero(np.diff(groups, prepend=-1))
    out = rows.select(keys)[starts]
    weight = rows.get_column("resolution_min").cast(pl.Float64).to_numpy()
    averaged = []
    for name in present:
        if rows.schema[name].is_float() or name == TARGET:
            values = rows.get_column(name).cast(pl.Float64).to_numpy()
            valid = ~np.isnan(values)
            total = _sums(groups, np.where(valid, values * weight, 0.0))
            minutes = _sums(groups, np.where(valid, weight, 0.0))
            mean = np.full(minutes.shape, np.nan)
            np.divide(total, minutes, out=mean, where=minutes > 0)
            averaged.append(pl.Series(name, mean).fill_nan(None))
        else:
            averaged.append(rows.get_column(name)[starts])
    return out.with_columns(averaged)


def fill_missing_hours(hourly: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    """`hourly` with every delivery day holding its 24 Madrid hours: a missing hour (02:00
    on the spring clock-change day) is filled with the mean of the hours around it."""
    days = hourly.select("delivery_day").unique()
    grid = days.join(pl.DataFrame({"hour": list(range(HOURS))}, schema={"hour": pl.Int8}),
                     how="cross")  # fmt: skip
    full = grid.join(
        hourly.with_columns(pl.col("hour").cast(pl.Int8)), on=["delivery_day", "hour"], how="left"
    ).sort("delivery_day", "hour")
    filled = [
        pl.col(c).fill_null((pl.col(c).shift(1) + pl.col(c).shift(-1)) / 2).over("delivery_day")
        for c in columns
        if c in full.columns and full.schema[c].is_float()
    ]
    others = [
        pl.col(c).fill_null(strategy="forward").fill_null(strategy="backward").over("delivery_day")
        for c in full.columns
        if c not in ("delivery_day", "hour") and not (c in columns and full.schema[c].is_float())
    ]
    return full.with_columns(*filled, *others)


def to_periods(rows: pl.DataFrame, hourly: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    """The hourly `columns` of `hourly` (delivery_day, hour) given to every period of
    `rows`, in the order of `rows`."""
    joined = (
        rows.select("delivery_day", pl.col("hour").cast(pl.Int8))
        .with_row_index("_row")
        .join(
            hourly.select("delivery_day", pl.col("hour").cast(pl.Int8), *columns),
            on=["delivery_day", "hour"],
            how="left",
        )
        .sort("_row")
    )
    return joined.select(columns)


@dataclass(frozen=True)
class QuarterProfile:
    """The usual distance of each quarter from the mean of its hour, by Madrid hour and
    quarter, over the last 56 quarter-hour delivery days known (D-044). Zero with fewer
    than 14 such days, and on hourly days."""

    offsets: pl.DataFrame | None  # hour, quarter, offset; the four quarters sum to zero
    days: int

    @classmethod
    def fit(cls, train: pl.DataFrame) -> QuarterProfile:
        quarters = train.filter(
            (pl.col("resolution_min") == 15) & pl.col(TARGET).is_not_null()
        ).select("delivery_day", "hour", "quarter", TARGET)
        if quarters.is_empty():
            return cls(None, 0)
        last = quarters.get_column("delivery_day").max()
        recent = quarters.filter(
            pl.col("delivery_day") > last - timedelta(days=PROFILE_DAYS)  # type: ignore[operator]
        )
        n_days = recent.get_column("delivery_day").n_unique()
        if n_days < PROFILE_MIN_DAYS:
            return cls(None, n_days)
        # Sums in a fixed order (numpy), so two fits on the same data agree to the bit
        # (E-029); polars' parallel means did not.
        recent = recent.sort("delivery_day", "hour", "quarter")
        price = recent.get_column(TARGET).cast(pl.Float64).to_numpy()
        day_hour = _groups(recent, ["delivery_day", "hour"])
        ones = np.ones(price.shape)
        deviation = price - (_sums(day_hour, price) / _sums(day_hour, ones))[day_hour]
        hour = recent.get_column("hour").cast(pl.Int64).to_numpy()
        quarter = recent.get_column("quarter").cast(pl.Int64).to_numpy()
        cell = hour * 4 + quarter
        counts = np.bincount(cell, minlength=HOURS * 4)
        sums = np.bincount(cell, weights=deviation, minlength=HOURS * 4)
        seen = counts > 0
        mean = np.zeros(HOURS * 4)
        np.divide(sums, counts, out=mean, where=seen)
        by_hour = mean.reshape(HOURS, 4)
        present = seen.reshape(HOURS, 4)
        centre = np.array(
            [by_hour[h][present[h]].mean() if present[h].any() else 0.0 for h in range(HOURS)]
        )
        cells = np.flatnonzero(seen)
        offsets = pl.DataFrame(
            {
                "hour": (cells // 4).astype(np.int8),
                "quarter": (cells % 4).astype(np.int8),
                "offset": mean[cells] - centre[cells // 4],
            }
        )
        return cls(offsets, n_days)

    def shift(self, rows: pl.DataFrame) -> pl.Series:
        """The offset of each row of `rows` (0 on hourly days or without a profile)."""
        if self.offsets is None:
            return pl.Series("offset", [0.0] * rows.height, pl.Float64)
        joined = (
            rows.select(
                "resolution_min", pl.col("hour").cast(pl.Int8), pl.col("quarter").cast(pl.Int8)
            )
            .with_row_index("_row")
            .join(self.offsets, on=["hour", "quarter"], how="left")
            .sort("_row")
        )
        return joined.select(
            pl.when(pl.col("resolution_min") == 15)
            .then(pl.col("offset").fill_null(0.0))
            .otherwise(0.0)
            .alias("offset")
        ).to_series()

    def describe(self) -> dict[str, object]:
        return {"profile_days": self.days, "profile_active": self.offsets is not None}


def back_to_periods(
    rows: pl.DataFrame,
    hourly: pl.DataFrame,
    profile: QuarterProfile,
    point: str = "prediction",
) -> tuple[pl.Series, pl.DataFrame | None]:
    """The point forecast (and the quantiles, when `hourly` has them) of every period of
    `rows`: the forecast of its hour plus the profile's offset, the same for every level so
    the order of the levels is kept."""
    has_quantiles = all(c in hourly.columns for c in COLUMNS)
    wanted = [point, *COLUMNS] if has_quantiles else [point]
    periods = to_periods(rows, hourly, wanted)
    offset = profile.shift(rows)
    prediction = (periods.get_column(point) + offset).alias("prediction")
    if not has_quantiles:
        return prediction, None
    quantiles = periods.select([(pl.col(c) + offset).alias(c) for c in COLUMNS])
    return prediction, quantiles
