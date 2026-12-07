"""The series of the clean table and the hour each one becomes known (D-032).

A value counts as known at a fixed hour of the publication calendar, measured on 4 to 7
December 2026 and given a margin (data audit, section 4):

| Series | Known at (Madrid time) |
|---|---|
| REE forecasts for delivery day X | 11:00 on X - 1 (stamped 10:50, readable by 11:04) |
| ESIOS day-ahead price of X | 14:30 on X - 1 (published 13:00 to 14:00) |
| OMIE day-ahead price of X | 15:30 on X - 1 (published 14:00 to 15:00) |
| MIBGAS gas for delivery on X | 09:45 on X (in the file since the evening of X - 1) |

Only series that the daily run can download take part: MIBGAS's reference price (the
weighted average) is only in the Excel workbook of a closed year, not in the CSV of the
current year, so a model trained on it could not get it live; it stays in the raw table.

A revision (a value that changes after the first one we saw) is known from our own download
of it, never earlier than the calendar hour. Hours are converted to UTC through the Madrid
time zone, so clock-change days get the right UTC hour.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import polars as pl

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.quality.views import (
    DEMAND,
    GAS_SERIES,
    OMIE_SERIES,
    PRICE,
    SOLAR,
    WIND,
    WIND_SOLAR,
    esios_series,
)


@dataclass(frozen=True)
class Series:
    """A series of the clean table."""

    name: str
    source: str  # omie, esios or mibgas: where it is downloaded from
    checked_as: str  # its name in the validation rules and the quarantine (step 2.2)
    days_before: int  # known on the delivery day minus this many days
    known_time: time  # at this Madrid time

    def known_at(self, day: date) -> datetime:
        """The calendar hour at which the value for delivery day `day` is known, in UTC."""
        known_day = day - timedelta(days=self.days_before)
        return datetime.combine(known_day, self.known_time, tzinfo=MADRID).astimezone(UTC)


OMIE_HOUR = time(15, 30)
ESIOS_PRICE_HOUR = time(14, 30)
REE_FORECAST_HOUR = time(11, 0)
GAS_HOUR = time(9, 45)

OMIE_ES = Series("omie_price_es", "omie", OMIE_SERIES, 1, OMIE_HOUR)
OMIE_PT = Series("omie_price_pt", "omie", OMIE_SERIES, 1, OMIE_HOUR)
ESIOS_PRICE = Series("esios_price_es", "esios", esios_series(PRICE), 1, ESIOS_PRICE_HOUR)
REE_DEMAND = Series("ree_demand", "esios", esios_series(DEMAND), 1, REE_FORECAST_HOUR)
REE_WIND = Series("ree_wind", "esios", esios_series(WIND), 1, REE_FORECAST_HOUR)
REE_SOLAR = Series("ree_solar", "esios", esios_series(SOLAR), 1, REE_FORECAST_HOUR)
REE_WIND_SOLAR = Series("ree_wind_solar", "esios", esios_series(WIND_SOLAR), 1, REE_FORECAST_HOUR)
GAS_PRICE = Series("gas_price", "mibgas", GAS_SERIES, 0, GAS_HOUR)

SERIES = {
    s.name: s
    for s in (
        OMIE_ES,
        OMIE_PT,
        ESIOS_PRICE,
        REE_DEMAND,
        REE_WIND,
        REE_SOLAR,
        REE_WIND_SOLAR,
        GAS_PRICE,
    )
}
# The ESIOS indicators the clean table takes, and their series.
ESIOS_INDICATORS = {
    PRICE: ESIOS_PRICE.name,
    DEMAND: REE_DEMAND.name,
    WIND: REE_WIND.name,
    SOLAR: REE_SOLAR.name,
    WIND_SOLAR: REE_WIND_SOLAR.name,
}
# REE's rolling forecasts are rewritten every hour and ESIOS keeps only the last version:
# their history would show values that were not known at the time (data audit). They may
# only enter from snapshots we took ourselves, which do not exist yet (test T-08).
ROLLING_INDICATORS = (460, 541, 542)
REE_FORECASTS = (REE_DEMAND, REE_WIND, REE_SOLAR, REE_WIND_SOLAR)


def calendar_frame(days: pl.Series) -> pl.DataFrame:
    """The calendar hour of every series for each of `days`: columns series, delivery_day,
    calendar_at (UTC)."""
    unique = sorted(set(days.to_list()))
    rows = [(s.name, d, s.known_at(d)) for s in SERIES.values() for d in unique]
    return pl.DataFrame(
        rows,
        schema={
            "series": pl.String(),
            "delivery_day": pl.Date(),
            "calendar_at": pl.Datetime("us", "UTC"),
        },
        orient="row",
    )
