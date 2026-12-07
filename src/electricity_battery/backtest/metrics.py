"""Forecast errors of a backtest, weighted by the length of each period (test T-94).

A period weighs its minutes, so an hour weighs the same on an hourly day (one row of 60
minutes) as on a quarter-hour day (four rows of 15): validation mixes both (D-038). A
period with no forecast or no actual price is not scored; it is counted, and the coverage
says which share of the time was scored (test T-98). Euros and the share of the ceiling
come in phase 4.
"""

import math

import polars as pl

COVERAGE_WARNING = 0.99


def _weighted(frame: pl.DataFrame) -> dict[str, float | int | None]:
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
    return {
        "mae": mae,
        "rmse": rmse,
        "bias": bias,
        "minutes": weight,
        "coverage": weight / total if total else None,
        "missing_prediction": frame.filter(pl.col("prediction").is_null()).height,
        "missing_target": frame.filter(pl.col("target_price").is_null()).height,
        "days": frame.get_column("delivery_day").n_unique(),
    }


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
