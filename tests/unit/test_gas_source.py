"""T-63: the gas of a closed year comes from MIBGAS's Excel workbook and the current year's
from the CSV (D-030), so January 2021, empty in the CSV, is complete (E-015)."""

from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.readers import ReaderError, read_mibgas_excel
from electricity_battery.ingest.sources import MibgasClient, Pacer
from electricity_battery.ingest.tables import RawStore
from electricity_battery.quality.validate import check_rules
from electricity_battery.quality.views import Data
from tests.unit.ingest_samples import FakeHttp, FakeTime, fake_mibgas, gas_rows, mibgas_excel
from tests.unit.quality_samples import clean_data, context
from tests.unit.quality_samples import gas_rows as clean_gas_rows


def _gas_files_asked(today: datetime, first: date, last: date, tmp_path: Path) -> list[str]:
    http = FakeHttp(routes={"https://www.mibgas.es/": fake_mibgas()})
    time = FakeTime()
    clients = pipeline.Clients(mibgas=MibgasClient(http, Pacer(0.5, time.sleep, time.clock)))
    pipeline.load(RawStore(tmp_path), clients, first, last, ("mibgas",), now=lambda: today)
    return [url.split("/file-access/")[1].split("?")[0] for url, _ in http.calls]


# T-63
@pytest.mark.parametrize(
    ("today", "first", "last", "files"),
    [
        # A day of a closed year: its workbook.
        (
            datetime(2026, 12, 6, 12, tzinfo=UTC),
            date(2021, 1, 15),
            date(2021, 1, 15),
            ["MIBGAS_Data_2021.xlsx"],
        ),
        # The daily load in December: the current year's CSV only.
        (
            datetime(2026, 12, 6, 12, tzinfo=UTC),
            date(2026, 12, 7),
            date(2026, 12, 7),
            ["MIBGAS_Data_2026.csv"],
        ),
        # The first week of January also reads the year just closed (traded in December).
        (
            datetime(2027, 1, 2, 12, tzinfo=UTC),
            date(2027, 1, 3),
            date(2027, 1, 3),
            ["MIBGAS_Data_2026.xlsx", "MIBGAS_Data_2027.csv"],
        ),
        # New Year's Eve at 23:30 UTC is already 1 January in Madrid.
        (
            datetime(2026, 12, 31, 23, 30, tzinfo=UTC),
            date(2027, 1, 1),
            date(2027, 1, 1),
            ["MIBGAS_Data_2026.xlsx", "MIBGAS_Data_2027.csv"],
        ),
    ],
)
def test_closed_years_come_from_excel_and_the_current_year_from_csv(
    today: datetime, first: date, last: date, files: list[str], tmp_path: Path
) -> None:
    assert _gas_files_asked(today, first, last, tmp_path) == files


def test_workbooks_from_2023_and_their_other_hubs_are_read(tmp_path: Path) -> None:
    rows = gas_rows(2024)
    book = mibgas_excel(
        rows,
        names_from_2023=True,
        other_hubs=("Trading Data PVB-TTF", "Trading Data PVB-LPI", "Trading Data TVB"),
    )
    table = read_mibgas_excel(book, "MIBGAS_Data_2024.xlsx")
    assert table["last_price"].drop_nulls().to_list()[:2] == [20.5, 21.0]
    assert 999.0 not in table["last_price"].to_list()  # no price from another hub
    assert table["reference_price"].drop_nulls().to_list()[0] == 21.5


def test_a_workbook_without_the_spanish_sheet_fails_naming_it() -> None:
    book = mibgas_excel(gas_rows(2024), sheet="Trading Data TVB", other_hubs=())
    with pytest.raises(ReaderError, match=r"MIBGAS_Data_2024\.xlsx: no sheet named"):
        read_mibgas_excel(book, "MIBGAS_Data_2024.xlsx")


def test_january_2021_takes_the_workbook_price_over_the_empty_csv(tmp_path: Path) -> None:
    day = date(2021, 1, 15)
    data = clean_data(day, day)
    csv_empty = clean_gas_rows(day, price=None, excel=False).with_columns(
        downloaded_at=pl.lit(datetime(2026, 12, 7, tzinfo=UTC))  # even if downloaded later
    )
    data = Data(data.omie_raw, data.esios_raw, pl.concat([data.gas_raw, csv_empty]))
    assert data.gas.filter(pl.col("delivery_day") == day)["last_price"].to_list() == [30.0]
    assert check_rules(context(data, day, day, tmp_path)) == []
