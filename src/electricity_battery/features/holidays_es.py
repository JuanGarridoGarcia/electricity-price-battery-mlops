"""Holidays of the delivery day (D-036): a national holiday flag and the share of peninsular
electricity demand that is on holiday.

The day-ahead price is set for the peninsular system (Canarias, Baleares, Ceuta and Melilla
are separate electrical systems), so the share counts the 15 peninsular regions, each
weighted by its electricity demand in 2025 as published by REE (REData API, `demanda/
evolucion`, yearly, `geo_limit=ccaa`; the 15 regions add up to 240.53 TWh against
240.60 TWh for the peninsular system). The weights are fixed for the whole history: the
shares barely move from year to year (Cataluña 19.2 % in 2023, 18.8 % in 2025).

Holidays come from the `holidays` package (MIT licence, offline), which follows the
official calendars. They are published in the official gazettes in the autumn of the year
before, so they are known long before any decision: no leakage.
"""

from datetime import date
from functools import cache

import polars as pl
from holidays.countries.spain import Spain

# REE demand in 2025, MWh (retrieved 7 Dec 2026). Codes are ISO 3166-2:ES subdivisions.
DEMAND_2025_MWH = {
    "AN": 41_424_845.841,  # Andalucía
    "AR": 10_835_974.247,  # Aragón
    "AS": 8_232_480.551,  # Asturias
    "CB": 3_754_885.132,  # Cantabria
    "CL": 13_256_243.328,  # Castilla y León
    "CM": 12_195_382.903,  # Castilla-La Mancha
    "CT": 45_250_577.314,  # Cataluña
    "EX": 5_033_145.474,  # Extremadura
    "GA": 13_735_387.829,  # Galicia
    "MC": 9_408_537.991,  # Región de Murcia
    "MD": 28_946_417.602,  # Comunidad de Madrid
    "NC": 4_646_479.457,  # Navarra
    "PV": 14_452_783.551,  # País Vasco
    "RI": 1_540_926.581,  # La Rioja
    "VC": 27_806_134.662,  # Comunitat Valenciana
}
_TOTAL = sum(DEMAND_2025_MWH.values())
WEIGHTS = {region: mwh / _TOTAL for region, mwh in DEMAND_2025_MWH.items()}


@cache
def _calendars(year: int) -> tuple[frozenset[date], dict[str, frozenset[date]]]:
    national = frozenset(Spain(years=year))
    regional = {region: frozenset(Spain(subdiv=region, years=year)) for region in WEIGHTS}
    return national, regional


def holiday(day: date) -> tuple[bool, float]:
    """(national holiday, share of peninsular demand on holiday) for `day`. A national
    holiday has share 1. Sundays are not holidays here: the weekday says it."""
    national, regional = _calendars(day.year)
    if day in national:
        return True, 1.0
    share = sum(WEIGHTS[r] for r, days in regional.items() if day in days)
    return False, round(float(share), 6)


def holiday_frame(days: list[date]) -> pl.DataFrame:
    """Columns day, holiday_national, holiday_share for each of `days`."""
    rows = [(d, *holiday(d)) for d in sorted(set(days))]
    return pl.DataFrame(
        rows,
        schema={"day": pl.Date(), "holiday_national": pl.Boolean(), "holiday_share": pl.Float64()},
        orient="row",
    )
