"""Readers of OMIE, ESIOS and MIBGAS files (step 2.1), on made-up files (no real data, T-14).

T-44 OMIE reader, T-45 ESIOS reader, T-46 MIBGAS reader, T-47 malformed files, T-05 Spain
only, and the reader parts of T-12 (UTC, clock changes) and T-09 (gas rows without a price).
"""

from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from electricity_battery.ingest.readers import (
    ESIOS_SCHEMA,
    MIBGAS_SCHEMA,
    OMIE_SCHEMA,
    ReaderError,
    keep_spain,
    read_esios,
    read_mibgas_csv,
    read_mibgas_excel,
    read_omie,
)
from tests.unit.ingest_samples import (
    IMPERVA_PAGE,
    esios_json,
    gas_rows,
    hourly_starts,
    mibgas_csv,
    mibgas_excel,
    omie_file,
    quarter_starts,
)


def _utc(
    year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


# T-44
@pytest.mark.parametrize(
    ("day", "periods", "resolution", "first_start", "last_start"),
    [
        # Quarter-hours since 1 Oct 2025.
        (date(2026, 12, 5), 96, 15, _utc(2026, 12, 4, 23, 0), _utc(2026, 12, 5, 22, 45)),
        # Spring clock change: 23 hours, 92 quarter-hours.
        (date(2026, 3, 29), 92, 15, _utc(2026, 3, 28, 23, 0), _utc(2026, 3, 29, 21, 45)),
        # Hours before 1 Oct 2025, including both clock changes of 2024.
        (date(2024, 6, 1), 24, 60, _utc(2024, 5, 31, 22, 0), _utc(2024, 6, 1, 21, 0)),
        (date(2024, 3, 31), 23, 60, _utc(2024, 3, 30, 23, 0), _utc(2024, 3, 31, 21, 0)),
        (date(2024, 10, 27), 25, 60, _utc(2024, 10, 26, 22, 0), _utc(2024, 10, 27, 22, 0)),
        # Last hourly day and first quarter-hourly day.
        (date(2025, 9, 30), 24, 60, _utc(2025, 9, 29, 22, 0), _utc(2025, 9, 30, 21, 0)),
        (date(2025, 10, 1), 96, 15, _utc(2025, 9, 30, 22, 0), _utc(2025, 10, 1, 21, 45)),
    ],
)
def test_omie_reader_days_and_clock_changes(
    day: date, periods: int, resolution: int, first_start: datetime, last_start: datetime
) -> None:
    table = read_omie(omie_file(day), f"marginalpdbc_{day:%Y%m%d}.1")

    assert table.schema == OMIE_SCHEMA
    assert table.height == periods
    assert table["period"].to_list() == list(range(1, periods + 1))
    assert set(table["resolution_min"]) == {resolution}
    assert table["delivery_start"][0] == first_start
    assert table["delivery_start"][-1] == last_start
    assert table["delivery_start"].is_unique().all()
    assert set(table["delivery_day"]) == {day}


def test_omie_reader_columns_and_version() -> None:
    day = date(2026, 12, 5)
    prices = [(10.0 + p, 50.5 + p) for p in range(96)]  # Portugal first, then Spain
    table = read_omie(omie_file(day, prices), "marginalpdbc_20261205.3")

    assert table["price_pt"][0] == pytest.approx(10.0, abs=0.005)
    assert table["price_es"][0] == pytest.approx(50.5, abs=0.005)
    assert set(table["file_version"]) == {3}


# T-12
def test_clock_change_of_26_october_2025_in_utc() -> None:
    """The example of T-12: 100 quarter-hours, the first at 22:00 UTC on 25 Oct, and the
    repeated local hour appears as two distinct UTC hours."""
    day = date(2025, 10, 26)
    table = read_omie(omie_file(day), "marginalpdbc_20251026.1")

    assert table.height == 100
    assert table["delivery_start"][0] == _utc(2025, 10, 25, 22, 0)
    assert table["delivery_start"].dtype == pl.Datetime("us", "UTC")
    steps = table["delivery_start"].diff().drop_nulls().unique().to_list()
    assert steps == [timedelta(minutes=15)]

    esios = read_esios(esios_json(600, [(s, 1.0, 3) for s in quarter_starts(day)]), "600")
    assert esios["delivery_start"].to_list() == table["delivery_start"].to_list()


# T-45
def test_esios_reader_uses_utc_and_native_resolution() -> None:
    day = date(2026, 12, 5)
    quarters = read_esios(
        esios_json(600, [(s, float(n), 3) for n, s in enumerate(quarter_starts(day))]), "600"
    )
    hours = read_esios(
        esios_json(1775, [(s, 25000.0 + n, 8741) for n, s in enumerate(hourly_starts(day))]),
        "1775",
    )

    assert quarters.schema == ESIOS_SCHEMA
    assert (quarters.height, set(quarters["resolution_min"])) == (96, {15})
    assert (hours.height, set(hours["resolution_min"])) == (24, {60})
    assert quarters["delivery_start"][0] == _utc(2026, 12, 4, 23, 0)
    assert quarters["values_updated_at"][0] == _utc(2026, 12, 4, 13, 47, 17)
    assert set(quarters["delivery_day"]) == {day}


def test_esios_repeated_quarter_hours_before_october_2025_become_hours() -> None:
    day = date(2025, 6, 1)
    values = [(s, float(n // 4), 3) for n, s in enumerate(quarter_starts(day))]
    table = read_esios(esios_json(600, values), "600")

    assert table.height == 24
    assert set(table["resolution_min"]) == {60}
    assert table["value"].to_list() == [float(h) for h in range(24)]
    assert table["delivery_start"].to_list() == hourly_starts(day)


def test_esios_quarter_hours_that_differ_before_october_2025_are_rejected() -> None:
    day = date(2025, 6, 1)
    values = [(s, float(n // 4), 3) for n, s in enumerate(quarter_starts(day))]
    values[5] = (values[5][0], 99.0, 3)  # one quarter-hour of the second hour differs
    with pytest.raises(ReaderError, match="not one hourly value repeated four times"):
        read_esios(esios_json(600, values), "600_2025")


def test_esios_delivery_day_is_the_madrid_day() -> None:
    table = read_esios(esios_json(1775, [(_utc(2025, 12, 31, 23, 0), 1.0, 8741)]), "1775")
    assert table["delivery_day"][0] == date(2026, 1, 1)


# T-05
def test_price_from_esios_is_for_spain_only() -> None:
    day = date(2026, 12, 5)
    spain = read_esios(esios_json(600, [(s, 1.0, 3) for s in quarter_starts(day)]), "600")
    assert keep_spain(spain, "600").height == 96

    mixed = read_esios(
        esios_json(
            600, [(s, 1.0, 3) for s in quarter_starts(day)] + [(quarter_starts(day)[0], 2.0, 1)]
        ),
        "600_mixed",
    )
    with pytest.raises(ReaderError, match=r"600_mixed: values for geographies other than Spain"):
        keep_spain(mixed, "600_mixed")
    with pytest.raises(ReaderError, match="no values for Spain"):
        keep_spain(spain.clear(), "600_empty")


# T-46
def test_mibgas_csv_and_excel_give_the_same_table() -> None:
    rows = gas_rows(2021)
    from_csv = read_mibgas_csv(mibgas_csv(rows), "MIBGAS_Data_2021.csv")
    from_excel = read_mibgas_excel(mibgas_excel(rows), "MIBGAS_Data_2021.xlsx")
    same = ["trading_day", "product", "delivery_day", "last_price"]

    assert from_csv.schema == MIBGAS_SCHEMA
    assert from_excel.schema == MIBGAS_SCHEMA
    assert from_csv.select(same).equals(from_excel.select(same))
    assert set(from_csv["product"]) == {"GDAES_D+1"}  # only the day-ahead product
    assert from_csv.height == 10
    assert from_excel["reference_price"].drop_nulls().len() == 9  # only Excel has it
    assert from_csv["reference_price"].null_count() == 10
    assert from_csv["trading_day"][0] == date(2021, 1, 1)
    assert from_csv["delivery_day"][0] == date(2021, 1, 2)


def test_mibgas_issue_time_and_old_sheet_name() -> None:
    from_csv = read_mibgas_csv(mibgas_csv(gas_rows(2026), issued="06/12/2026 - 09:33"), "csv")
    assert set(from_csv["issued_at"]) == {_utc(2026, 12, 6, 8, 33)}  # Madrid 09:33 = 08:33 UTC

    # 2015 to 2017: the sheet is called just "Trading Data".
    old = read_mibgas_excel(mibgas_excel(gas_rows(2016), sheet="Trading Data"), "xlsx")
    assert old.height == 10
    assert old["issued_at"].null_count() == 10


# T-09
def test_gas_rows_without_a_price_are_kept_empty() -> None:
    table = read_mibgas_csv(mibgas_csv(gas_rows(2026)), "csv")
    unpriced = table.filter(pl.col("last_price").is_null())
    assert unpriced["trading_day"].to_list() == [date(2026, 1, 10)]


# T-47
OMIE_NAME = "marginalpdbc_20261205.1"
GOOD_OMIE = omie_file(date(2026, 12, 5)).decode("latin-1")


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (b"", "the file is empty"),
        (IMPERVA_PAGE, "an HTML page arrived instead of data"),
        (
            GOOD_OMIE.replace("MARGINALPDBC;", "SOMETHING;").encode(),
            "first line is not MARGINALPDBC",
        ),
        (GOOD_OMIE.replace("\r\n*\r\n", "\r\n").encode(), "last line is not"),
        (GOOD_OMIE.replace(";1;", ";1;4;", 1).encode(), "line 2 has 7 fields"),
        (GOOD_OMIE.replace(";1;", ";x;", 1).encode(), "line 2 is not numeric"),
        (GOOD_OMIE.replace("2026;12;05;1;", "2026;12;06;1;").encode(), "line 2 is for"),
    ],
)
def test_malformed_omie_files_fail_naming_the_file(body: bytes, problem: str) -> None:
    with pytest.raises(ReaderError, match=rf"^{OMIE_NAME}: .*{problem}"):
        read_omie(body, OMIE_NAME)


def test_malformed_esios_and_mibgas_files_fail_naming_the_file() -> None:
    with pytest.raises(ReaderError, match=r"^600_x: an HTML page"):
        read_esios(IMPERVA_PAGE, "600_x")
    with pytest.raises(ReaderError, match=r"^600_x: not an ESIOS indicator response"):
        read_esios(b'{"indicator": {"id": 600}}', "600_x")
    with pytest.raises(ReaderError, match=r"^600_x: not an ESIOS indicator response"):
        read_esios(b"not json", "600_x")
    good = mibgas_csv(gas_rows(2026)).decode("utf-8")
    with pytest.raises(ReaderError, match=r"^gas.csv: missing columns"):
        read_mibgas_csv(good.replace("First Day Delivery", "Delivery").encode(), "gas.csv")
    with pytest.raises(ReaderError, match=r"^gas.csv: a date or a price cannot be read"):
        read_mibgas_csv(good.replace("02/01/2026", "2026-01-02", 1).encode(), "gas.csv")
    with pytest.raises(ReaderError, match=r"^gas.csv: the first line"):
        read_mibgas_csv(good.split("\n", 1)[1].encode(), "gas.csv")
    with pytest.raises(ReaderError, match=r"^gas.xlsx: not an Excel workbook"):
        read_mibgas_excel(b"PK not really a workbook", "gas.xlsx")
