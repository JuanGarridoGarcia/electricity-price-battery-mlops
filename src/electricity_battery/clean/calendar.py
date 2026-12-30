"""The series of the clean table and the hour each one becomes known (D-032).

A value counts as known at a fixed hour of the publication calendar, measured on 4 to 7
December 2026 and given a margin (data audit, section 4):

| Series | Known at (Madrid time) |
|---|---|
| REE forecasts for delivery day X | 11:00 on X - 1 (stamped 10:50, readable by 11:04) |
| ESIOS day-ahead price of X | 14:30 on X - 1 (published 13:00 to 14:00) |
| OMIE day-ahead price of X | 15:30 on X - 1 (published 14:00 to 15:00) |
| MIBGAS gas for delivery on X | 09:45 on X (in the file since the evening of X - 1) |

French series from ENTSO-E (D-076, measured 7 to 14 December 2026, data audit section 6):

| Series | Known at (Madrid time) |
|---|---|
| Forecast capacity of the border (A61) | 08:00 on X - 1 (published overnight) |
| Offered capacity of the border (A31) | 11:00 on X - 1 (published 10:20 to 10:55) |
| French day-ahead price | 18:00 on X - 1 (published 12:30 to 16:45) |
| Wind, solar and generation forecasts | 18:30 on X - 1 (published 13:15 to 18:00) |
| Realised demand and generation | 2 h after the start of each quarter-hour (~1 h late) |
| Demand forecast for X (D-077) | only from the project's own download |

ENTSO-E keeps only the last version of the French demand forecast, which RTE revises at
11:00 and in the afternoon of X - 1, so its history was not known at 11:00 (D-077).

Only series that the daily run can download take part: MIBGAS's reference price (the
weighted average) is only in the Excel workbook of a closed year, not in the CSV of the
current year, so a model trained on it could not get it live; it stays in the raw table.

A revision (a value that changes after the first one seen) is known from the project's own download
of it, never earlier than the calendar hour. Hours are converted to UTC through the Madrid
time zone, so clock-change days get the right UTC hour.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

import polars as pl

from electricity_battery.ingest import entsoe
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


class Known(StrEnum):
    """How a series' first value gets its knowledge time."""

    CALENDAR = "calendar"  # a fixed hour of the eve or the day (D-032)
    AFTER_PERIOD = "after_period"  # realised values: a lag after each period (D-076)
    DOWNLOAD = "download"  # only from the project's own download (D-077)


# Realised French values: two hours after the start of a quarter-hour (published about an
# hour late). An hourly period is known two hours after the start of its last quarter.
AFTER_PERIOD_LAG = timedelta(hours=2)
LAST_QUARTER = timedelta(minutes=15)


@dataclass(frozen=True)
class Series:
    """A series of the clean table."""

    name: str
    source: str  # omie, esios, mibgas or entsoe: where it is downloaded from
    checked_as: str  # its name in the validation rules and the quarantine (step 2.2)
    days_before: int  # known on the delivery day minus this many days
    # At this Madrid time. For AFTER_PERIOD and DOWNLOAD series it is only the hour after
    # which a missing day is late (`calendar_gaps`): their values get their own times.
    known_time: time
    known: Known = Known.CALENDAR

    def known_at(self, day: date) -> datetime:
        """The calendar hour at which the value for delivery day `day` is known, in UTC
        (for realised values: the first period of the day)."""
        if self.known is Known.AFTER_PERIOD:
            start = datetime(day.year, day.month, day.day, tzinfo=MADRID).astimezone(UTC)
            return start + AFTER_PERIOD_LAG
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

# French series (D-076, D-077).
FR_CAPACITY_FORECAST_HOUR = time(8, 0)
FR_CAPACITY_OFFERED_HOUR = time(11, 0)
FR_PRICE_HOUR = time(18, 0)
FR_GENERATION_HOUR = time(18, 30)
# The morning run downloads from about 09:35 (D-073): the demand forecast is late after 10:00.
FR_LOAD_FORECAST_LATE = time(10, 0)


def _french(series: entsoe.Series) -> Series:
    if series.name.endswith("_actual"):
        return Series(series.name, "entsoe", series.checked_as, 0, time(0, 0), Known.AFTER_PERIOD)
    if series.name == "fr_load_forecast":
        return Series(
            series.name, "entsoe", series.checked_as, 1, FR_LOAD_FORECAST_LATE, Known.DOWNLOAD
        )
    hour = {
        "price": FR_PRICE_HOUR,
        "capacity_offered": FR_CAPACITY_OFFERED_HOUR,
        "capacity_forecast": FR_CAPACITY_FORECAST_HOUR,
        "wind_solar_forecast": FR_GENERATION_HOUR,
        "generation_forecast": FR_GENERATION_HOUR,
    }[series.query]
    return Series(series.name, "entsoe", series.checked_as, 1, hour)


FRENCH = tuple(_french(s) for s in entsoe.SERIES)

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
        *FRENCH,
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
# only enter from the project's own snapshots, which do not exist yet (test T-08).
ROLLING_INDICATORS = (460, 541, 542)
REE_FORECASTS = (REE_DEMAND, REE_WIND, REE_SOLAR, REE_WIND_SOLAR)


def calendar_frame(days: pl.Series) -> pl.DataFrame:
    """The calendar hour of every series known at a calendar hour, for each of `days`:
    columns series, delivery_day, calendar_at (UTC)."""
    calendar = [s for s in SERIES.values() if s.known is Known.CALENDAR]
    series = pl.DataFrame(
        {
            "series": [s.name for s in calendar],
            "days_before": [s.days_before for s in calendar],
            "minutes": [s.known_time.hour * 60 + s.known_time.minute for s in calendar],
        }
    )
    unique = pl.DataFrame({"delivery_day": days.unique().sort()}, schema={"delivery_day": pl.Date})
    local = (pl.col("delivery_day") - pl.duration(days=pl.col("days_before"))).cast(
        pl.Datetime("us")
    ) + pl.duration(minutes=pl.col("minutes"))
    return (
        series.join(unique, how="cross")
        .select(
            "series",
            "delivery_day",
            calendar_at=local.dt.replace_time_zone(str(MADRID)).dt.convert_time_zone("UTC"),
        )
        .sort("series", "delivery_day")
    )
