"""What the data says now, one value per period: the views the rules check.

The raw tables keep every download (D-025); here each series keeps one row per period:
- OMIE: the highest file version of each day (test T-02);
- ESIOS: the latest download of each value;
- MIBGAS: the Excel workbook of a closed year over the CSV (D-030, E-015), then the latest
  download;
- ENTSO-E: the latest download of each value, named ``entsoe_<series>`` (`entsoe.SERIES`).

Every view has the columns `series`, `delivery_day` and, for the hourly ones,
`delivery_start` and `resolution_min`. A series is the unit of quarantine (D-029): a bad
gas day does not set aside the electricity of that day.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

import polars as pl

from electricity_battery.ingest import entsoe
from electricity_battery.ingest.tables import (
    ENTSOE_VALUES,
    ESIOS_VALUES,
    MIBGAS_GAS,
    OMIE_PRICES,
    RawStore,
    RawTable,
    latest_omie_prices,
)

OMIE_SERIES = "omie_price"
GAS_SERIES = "mibgas_gas"
PRICE = 600
DEMAND, WIND, SOLAR, WIND_SOLAR = 1775, 1777, 1779, 10358
FORECASTS = (DEMAND, WIND, SOLAR, WIND_SOLAR)


def esios_series(indicator: int) -> str:
    return f"esios_{indicator}"


# First delivery day of each series (data audit). MIBGAS opened in December 2015.
FIRST_DAY = {
    OMIE_SERIES: date(2018, 1, 1),
    esios_series(PRICE): date(2014, 1, 1),
    **{esios_series(i): date(2019, 1, 1) for i in FORECASTS},
    GAS_SERIES: date(2015, 12, 17),
    **{s.checked_as: s.first_day for s in entsoe.SERIES},
}
SERIES_TABLE = {
    OMIE_SERIES: OMIE_PRICES.name,
    GAS_SERIES: MIBGAS_GAS.name,
    **{esios_series(i): ESIOS_VALUES.name for i in (PRICE, *FORECASTS)},
    **{s.checked_as: ENTSOE_VALUES.name for s in entsoe.SERIES},
}


@dataclass(frozen=True)
class Data:
    """The raw tables of a range of days (plus the day before, for day-to-day changes),
    and the views built from them."""

    omie_raw: pl.DataFrame
    esios_raw: pl.DataFrame
    gas_raw: pl.DataFrame
    entsoe_raw: pl.DataFrame = field(
        default_factory=lambda: pl.DataFrame(schema=ENTSOE_VALUES.schema)
    )

    @property
    def omie(self) -> pl.DataFrame:
        return latest_omie_prices(self.omie_raw).with_columns(series=pl.lit(OMIE_SERIES))

    @property
    def esios(self) -> pl.DataFrame:
        latest = self.esios_raw.sort("downloaded_at", descending=True).unique(
            subset=["indicator", "delivery_start"], keep="first"
        )
        return latest.sort("indicator", "delivery_start").with_columns(
            series=pl.format("esios_{}", pl.col("indicator"))
        )

    @property
    def gas(self) -> pl.DataFrame:
        ranked = self.gas_raw.with_columns(
            from_excel=pl.col("landing_file").str.ends_with(".xlsx.gz")
        ).sort(["delivery_day", "from_excel", "downloaded_at"], descending=[False, True, True])
        current = ranked.unique(subset=["delivery_day"], keep="first", maintain_order=True)
        return current.drop("from_excel").with_columns(series=pl.lit(GAS_SERIES))

    @property
    def entsoe(self) -> pl.DataFrame:
        """The French series: the latest download of each value, with its series name
        (``series`` as the validation names it, ``name`` as the clean table does)."""
        keys = ["query", "psr_type", "direction"]
        latest = self.entsoe_raw.sort("downloaded_at", descending=True).unique(
            subset=[*keys, "delivery_start"], keep="first"
        )
        named = latest.join(entsoe.series_frame(), on=keys, how="inner")
        return named.rename({"checked_as": "series"}).sort("series", "delivery_start")


def load_data(store: RawStore, first: date, last: date) -> Data:
    """Read the raw tables of `first - 1` to `last`."""
    since = first - timedelta(days=1)

    def part(table: RawTable) -> pl.DataFrame:
        frame = store.read(table)
        return frame.filter(pl.col("delivery_day").is_between(since, last))

    return Data(part(OMIE_PRICES), part(ESIOS_VALUES), part(MIBGAS_GAS), part(ENTSOE_VALUES))
