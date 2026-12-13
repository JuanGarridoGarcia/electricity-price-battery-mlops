"""Made-up clean tables for the feature tests (never real data, T-14).

Every OMIE price says where it comes from, so a lookup can be checked by hand:
`1000 * n + 10 * Madrid hour + quarter`, where n counts the days from the first one, plus
0.5 for the second 02:00 to 03:00 of the autumn clock change. Portugal is Spain minus 1 on
the days listed in `pt_apart`, equal otherwise; ESIOS's price is OMIE's plus 0.25, so the
fallback (D-014) can be told apart. REE's hourly forecasts are coded the same way:
`FORECAST_BASE[series] + 100 * n + Madrid hour`. Gas of delivery day n is `30 + n`.
"""

from datetime import date, timedelta

import polars as pl

from electricity_battery.clean.table import build_table
from electricity_battery.ingest.timeutil import days
from electricity_battery.quality.views import DEMAND, PRICE, SOLAR, WIND, WIND_SOLAR, Data
from tests.unit.quality_samples import esios_rows, gas_rows, omie_rows

MADRID = "Europe/Madrid"
ESIOS_APART = 0.25
FORECAST_BASE = {DEMAND: 20000.0, WIND: 5000.0, SOLAR: 1000.0}


def coded_price(first: date, pt_apart: tuple[date, ...] = ()) -> list[pl.Expr]:
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    n = (pl.col("delivery_day") - pl.lit(first)).dt.total_days()
    # The second 02:00 to 03:00 of an autumn day is already winter time (no DST offset).
    second = (
        (local.dt.hour() == 2)
        & (local.dt.dst_offset() == pl.duration(hours=0))
        & (local.dt.month() == 10)
    )
    es = (
        1000.0 * n
        + 10.0 * local.dt.hour()
        + local.dt.minute() // 15
        + 0.5 * second.cast(pl.Float64)
    )
    apart = pl.col("delivery_day").is_in(list(pt_apart))
    return [
        es.alias("price_es"),
        pl.when(apart).then(es - 1.0).otherwise(es).alias("price_pt"),
    ]


def coded_esios(first: date, esios: pl.DataFrame) -> pl.DataFrame:
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    n = (pl.col("delivery_day") - pl.lit(first)).dt.total_days()
    price = coded_price(first)[0] + ESIOS_APART
    forecast = 100.0 * n + local.dt.hour()
    both = FORECAST_BASE[WIND] + FORECAST_BASE[SOLAR] + 2 * forecast
    coded = {PRICE: price, WIND_SOLAR: both}
    coded |= {indicator: base + forecast for indicator, base in FORECAST_BASE.items()}
    value = pl.col("value")
    for indicator, expr in coded.items():
        value = pl.when(pl.col("indicator") == indicator).then(expr).otherwise(value)
    return esios.with_columns(value.alias("value")).cast(esios.schema)


def coded_data(first: date, last: date, pt_apart: tuple[date, ...] = ()) -> Data:
    day_list = days(first, last)
    omie = pl.concat([omie_rows(d) for d in day_list])
    omie = omie.with_columns(coded_price(first, pt_apart)).cast(omie.schema)
    return Data(
        omie_raw=omie,
        esios_raw=coded_esios(first, pl.concat([esios_rows(d) for d in day_list])),
        gas_raw=pl.concat([gas_rows(d, price=30.0 + (d - first).days) for d in day_list]),
    )


def coded_table(first: date, last: date, pt_apart: tuple[date, ...] = ()) -> pl.DataFrame:
    data = coded_data(first, last, pt_apart)
    return build_table(data.omie_raw, data.esios_raw, data.gas_raw)


def code(first: date, day: date, hour: int, quarter: int = 0, second: bool = False) -> float:
    """The coded price of `day` at Madrid `hour` and `quarter`."""
    return 1000.0 * (day - first).days + 10.0 * hour + quarter + (0.5 if second else 0.0)


def forecast(first: date, indicator: int, day: date, hour: int) -> float:
    """The coded REE forecast of `indicator` for `day` at Madrid `hour`."""
    return FORECAST_BASE[indicator] + 100.0 * (day - first).days + hour


def day_before(day: date, n: int = 1) -> date:
    return day - timedelta(days=n)
