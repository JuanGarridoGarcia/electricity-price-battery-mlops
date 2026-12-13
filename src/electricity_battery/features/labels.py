"""The target of the forecast: OMIE's price of Spain for each period (test T-81).

Kept apart from the features on purpose. The features never contain the price of the
delivery day (it is published at 15:30 on D, after both plans); this module joins it to a
feature table for training and evaluation only, with the last version of the price, which
is what the battery is paid with.
"""

import polars as pl

from electricity_battery.clean.calendar import OMIE_ES

TARGET = "target_price"


def labels(table: pl.DataFrame) -> pl.DataFrame:
    """The final OMIE price of Spain of every period: delivery_start, target_price."""
    prices = table.filter(pl.col("series") == OMIE_ES.name).sort("delivery_start", "revision")
    final = prices.unique(subset=["delivery_start"], keep="last", maintain_order=True)
    return final.select("delivery_start", pl.col("value").alias(TARGET))


def label_history(table: pl.DataFrame) -> pl.DataFrame:
    """Every version of OMIE's price of Spain, in the shape of the clean table (series,
    delivery_day, delivery_start, value, known_at, revision). A backtest trains with the
    version known at its decision time (asked through `clean.query.as_of`) and scores with
    the final one (test T-93)."""
    prices = table.filter(pl.col("series") == OMIE_ES.name).sort("delivery_start", "revision")
    return prices.select(
        "series", "delivery_day", "delivery_start", "value", "known_at", "revision"
    )


def with_labels(features: pl.DataFrame, table: pl.DataFrame) -> pl.DataFrame:
    """`features` with the target joined by period: for training and evaluation only."""
    return features.join(labels(table), on="delivery_start", how="left")
