"""Made-up raw data for the clean-table tests (never real data, T-14), built from the
validation samples: every series, clean, around both clock changes of 2026."""

from dataclasses import replace
from datetime import date, timedelta

import polars as pl

from electricity_battery.clean.table import build_table
from electricity_battery.ingest.timeutil import days
from electricity_battery.quality.views import Data
from tests.unit.quality_samples import entsoe_rows, esios_rows, gas_rows, omie_rows

SPRING = days(date(2026, 3, 27), date(2026, 3, 31))  # 29 Mar: 92 quarter-hours
AUTUMN = days(date(2026, 10, 23), date(2026, 10, 27))  # 25 Oct: 100 quarter-hours
ALL_DAYS = SPRING + AUTUMN


def raw(day_list: list[date] = ALL_DAYS) -> Data:
    return Data(
        omie_raw=pl.concat([omie_rows(d) for d in day_list]),
        esios_raw=pl.concat([esios_rows(d) for d in day_list]),
        gas_raw=pl.concat([gas_rows(d, price=30.0 + i) for i, d in enumerate(day_list)]),
        entsoe_raw=pl.concat([entsoe_rows(d) for d in day_list]),
    )


def table(data: Data | None = None) -> pl.DataFrame:
    data = data or raw()
    return build_table(data.omie_raw, data.esios_raw, data.gas_raw, data.entsoe_raw)


def without(
    data: Data,
    *,
    indicator: int | None = None,
    omie_day: date | None = None,
    esios_day: date | None = None,
) -> Data:
    """`data` without an ESIOS indicator on `esios_day`, or without OMIE on `omie_day`."""
    esios, omie = data.esios_raw, data.omie_raw
    if indicator is not None:
        esios = esios.filter(
            ~((pl.col("indicator") == indicator) & (pl.col("delivery_day") == esios_day))
        )
    if omie_day is not None:
        omie = omie.filter(pl.col("delivery_day") != omie_day)
    return replace(data, omie_raw=omie, esios_raw=esios)


def day_after(day: date) -> date:
    return day + timedelta(days=1)
