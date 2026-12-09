"""Forecast errors of a backtest, weighted by the length of each period (test T-94).

A period weighs its minutes, so an hour weighs the same on an hourly day (one row of 60
minutes) as on a quarter-hour day (four rows of 15): validation mixes both (D-038). A
period with no forecast or no actual price is not scored; it is counted, and the coverage
says which share of the time was scored (test T-98). Euros and the share of the ceiling
come in phase 4.

A run with quantile forecasts (D-043) also gets the pinball loss of each level, its mean,
and the share of the time that the 50, 80 and 90 % central intervals held the actual price
(interval_50, interval_80, interval_90: honest ones are near 0.5, 0.8 and 0.9).
"""

import math
import statistics

import polars as pl

from electricity_battery.backtest import probabilistic

COVERAGE_WARNING = 0.99


def _quantile_scores(frame: pl.DataFrame) -> dict[str, float | None]:
    """Pinball loss of each level and its mean, and how often each central interval held
    the actual price (D-043), weighted by minutes like the point errors. Only periods with
    the actual price and every level are scored."""
    levels = probabilistic.QUANTILES
    names = [f"pinball_{probabilistic.column(q)}" for q in levels]
    intervals = probabilistic.INTERVALS
    scored = frame.filter(
        pl.col("target_price").is_not_null(),
        *[pl.col(c).is_not_null() for c in probabilistic.COLUMNS],
    )
    weight = float(scored.get_column("resolution_min").sum() or 0)
    out: dict[str, float | None] = {}
    if weight == 0:
        out.update(dict.fromkeys(names, None))
        out["pinball"] = None
        out.update({f"interval_{size}": None for size in intervals})
        out["quantile_minutes"] = 0.0
        return out
    w = pl.col("resolution_min").cast(pl.Float64)
    actual = pl.col("target_price")
    sums = scored.select(
        *[
            (w * probabilistic.pinball(pl.col(probabilistic.column(q)), actual, q)).sum().alias(n)
            for q, n in zip(levels, names, strict=True)
        ],
        *[
            (
                w
                * (
                    (actual >= pl.col(probabilistic.column(low)))
                    & (actual <= pl.col(probabilistic.column(high)))
                ).cast(pl.Float64)
            )
            .sum()
            .alias(f"interval_{size}")
            for size, (low, high) in intervals.items()
        ],
    ).row(0, named=True)
    for key, value in sums.items():
        out[key] = float(value) / weight
    out["pinball"] = sum(out[n] or 0.0 for n in names) / len(names)
    out["quantile_minutes"] = weight
    if probabilistic.REORDERED in frame.columns:  # test T-119
        out["reordered_periods"] = float(frame.get_column(probabilistic.REORDERED).sum())
    return out


def _weighted(frame: pl.DataFrame) -> dict[str, float | int | None]:
    """Point errors (and quantile scores when the run has quantiles) of `frame`."""
    scored = frame.filter(pl.col("error").is_not_null())
    total = float(frame.get_column("resolution_min").sum() or 0)
    weight = float(scored.get_column("resolution_min").sum() or 0)
    if weight == 0:
        mae = rmse = bias = None
    else:
        w = scored.get_column("resolution_min").cast(pl.Float64)
        e = scored.get_column("error")
        mae = float((w * e.abs()).sum()) / weight
        rmse = math.sqrt(float((w * e * e).sum()) / weight)
        bias = float((w * e).sum()) / weight
    out: dict[str, float | int | None] = {
        "mae": mae,
        "rmse": rmse,
        "bias": bias,
        "minutes": weight,
        "coverage": weight / total if total else None,
        "missing_prediction": frame.filter(pl.col("prediction").is_null()).height,
        "missing_target": frame.filter(pl.col("target_price").is_null()).height,
        "days": frame.get_column("delivery_day").n_unique(),
    }
    if all(c in frame.columns for c in probabilistic.COLUMNS):
        out.update(_quantile_scores(frame))
    return out


def segments(frame: pl.DataFrame) -> pl.DataFrame:
    """`frame` with the segments of D-038: half year, resolution and regime."""
    first_half = pl.col("delivery_day").dt.month() <= 6
    half = pl.when(first_half).then(pl.lit("H1")).otherwise(pl.lit("H2"))
    return frame.with_columns(
        half=pl.col("delivery_day").dt.year().cast(pl.String) + "-" + half,
        resolution=pl.when(pl.col("resolution_min") == 60)
        .then(pl.lit("hourly"))
        .otherwise(pl.lit("quarter-hour")),
        regime=pl.when(pl.col("iberian_exception"))
        .then(pl.lit("iberian exception"))
        .when(pl.col("quarter_hour_market"))
        .then(pl.lit("quarter-hour market"))
        .otherwise(pl.lit("other")),
    )


def summary(frame: pl.DataFrame) -> dict[str, object]:
    """Errors over the whole run and by segment. `frame` has delivery_day, resolution_min,
    prediction, target_price, error and the regime columns."""
    tagged = segments(frame)
    out: dict[str, object] = {"overall": _weighted(tagged)}
    for column in ("half", "resolution", "regime"):
        out[f"by_{column}"] = {
            key: _weighted(part)
            for (key,), part in sorted(tagged.partition_by(column, as_dict=True).items())
        }
    return out


def daily(frame: pl.DataFrame) -> pl.DataFrame:
    """One row per delivery day: weighted MAE and RMSE, and the scored share of the day."""
    return (
        frame.group_by("delivery_day")
        .agg(
            mae=(pl.col("resolution_min") * pl.col("error").abs()).sum()
            / pl.col("resolution_min").filter(pl.col("error").is_not_null()).sum(),
            rmse=(
                (pl.col("resolution_min") * pl.col("error") ** 2).sum()
                / pl.col("resolution_min").filter(pl.col("error").is_not_null()).sum()
            ).sqrt(),
            coverage=pl.col("resolution_min").filter(pl.col("error").is_not_null()).sum()
            / pl.col("resolution_min").sum(),
        )
        .sort("delivery_day")
    )


def members(frame: pl.DataFrame) -> dict[str, object]:
    """MAE of each member of an ensemble (its own point forecast, weighted by minutes like the
    forecast) and their spread: min, max and standard deviation (test T-137). Empty when the
    run has no members."""
    names = sorted(c for c in frame.columns if c.startswith(probabilistic.MEMBER_PREFIX))
    if not names:
        return {}
    maes: dict[str, float | None] = {}
    for name in names:
        errors = frame.with_columns(error=pl.col(name) - pl.col("target_price"))
        value = _weighted(errors.with_columns(prediction=pl.col(name)))["mae"]
        maes[name] = None if value is None else float(value)
    values = [v for v in maes.values() if v is not None]
    spread = {
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "std": statistics.pstdev(values) if len(values) > 1 else None,
    }
    return {"mae": maes, "spread": spread}
