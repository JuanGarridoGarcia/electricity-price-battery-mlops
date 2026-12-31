"""Load days into the store: download, land, read, merge. The daily load and the backfill
are the same function on a range of days (test T-53)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import polars as pl

from electricity_battery.clean.calendar import ESIOS_PRICE as PRICE_SERIES
from electricity_battery.clean.calendar import GAS_PRICE
from electricity_battery.ingest import entsoe
from electricity_battery.ingest.landing import LandingRecord, sha256
from electricity_battery.ingest.readers import (
    SPAIN_GEO_ID,
    ReaderError,
    keep_spain,
    read_entsoe,
    read_esios,
    read_mibgas_csv,
    read_mibgas_excel,
    read_omie,
    read_omie_zip,
)
from electricity_battery.ingest.sources import (
    Download,
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    NetworkError,
    NoFileError,
    OmieClient,
    SourceError,
)
from electricity_battery.ingest.tables import (
    ENTSOE_VALUES,
    ESIOS_VALUES,
    MIBGAS_GAS,
    OMIE_PRICES,
    TABLES,
    RawStore,
    RawTable,
)
from electricity_battery.ingest.timeutil import MADRID, days

log = logging.getLogger(__name__)

SOURCES = ("omie", "esios", "mibgas", "entsoe")
# A source can name some ENTSO-E queries only, as "entsoe:<query>". The official plan's
# retries ask again only for the capacity offered on the French border (D-076), published
# between 10:20 and 10:55 on the eve.
ENTSOE_OFFICIAL = "entsoe:capacity_offered"


def source_names(sources: tuple[str, ...]) -> tuple[str, ...]:
    """The sources without their query part: ("esios", "entsoe:x") -> ("esios", "entsoe")."""
    return tuple(dict.fromkeys(s.split(":")[0] for s in sources))


def entsoe_queries(sources: tuple[str, ...]) -> tuple[str, ...] | None:
    """The ENTSO-E queries `sources` asks for: None for all of them."""
    if "entsoe" in sources:
        return None
    named = tuple(s.split(":", 1)[1] for s in sources if s.startswith("entsoe:"))
    unknown = [q for q in named if q not in entsoe.QUERIES]
    if unknown:
        raise ValueError(f"unknown ENTSO-E queries {unknown}")
    return named or None


# Day-ahead price (Spain) and REE's fixed D+1 forecasts of demand, wind, PV and wind + PV
# (D-012). REE's rolling forecasts are not loaded here (they need hourly snapshots).
ESIOS_PRICE = 600
ESIOS_INDICATORS = (ESIOS_PRICE, 1775, 1777, 1779, 10358)
# First day each series exists (data audit): requests before it are skipped.
# OMIE: yearly zips for 2018 to 2022, daily files from 2023 (E-012); nothing earlier.
OMIE_ZIP_YEARS = range(2018, 2023)
FIRST_DAY = {
    "omie": date(2018, 1, 1),
    "mibgas": date(2015, 1, 1),
    ESIOS_PRICE: date(2014, 1, 1),
    1775: date(2019, 1, 1),
    1777: date(2019, 1, 1),
    1779: date(2019, 1, 1),
    10358: date(2019, 1, 1),
}
# The gas for the first days of January is traded at the end of December, in the previous
# year's file: a load also reads the file of the week before its first day, so the daily
# load fetches the closed year's workbook during the first week of January (D-030).
GAS_LOOKBACK = timedelta(days=7)


def read_landing(record: LandingRecord, body: bytes) -> tuple[RawTable, pl.DataFrame]:
    """The raw table and rows of one landing file."""
    name = record.request_key
    if record.source == "omie":
        reader = read_omie_zip if record.file.endswith(".zip.gz") else read_omie
        return OMIE_PRICES, reader(body, name)
    if record.source == "esios":
        rows = read_esios(body, name)
        # An answer without values is refused before it is kept (`load`); the ones kept before
        # E-108 hold nothing and must not stop a rebuild.
        if record.request_key.startswith(f"{ESIOS_PRICE}_") and not rows.is_empty():
            rows = keep_spain(rows, name)
        return ESIOS_VALUES, rows
    if record.source == "mibgas":
        reader = read_mibgas_csv if record.file.endswith(".csv.gz") else read_mibgas_excel
        return MIBGAS_GAS, reader(body, name)
    if record.source == "entsoe":
        try:
            request = entsoe.request_of_key(name)
        except KeyError as error:
            raise ReaderError(name, str(error)) from error
        return ENTSOE_VALUES, read_entsoe(body, name, request)
    raise ReaderError(name, f"unknown source {record.source!r}")


@dataclass
class Clients:
    omie: OmieClient | None = None
    esios: EsiosClient | None = None
    mibgas: MibgasClient | None = None
    entsoe: EntsoeClient | None = None


@dataclass
class LoadReport:
    """What a load did. Any problem makes the command fail (non-zero exit)."""

    downloads: int = 0
    new_rows: int = 0
    unchanged: int = 0  # downloads equal to the last landed one, not landed again
    missing: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and not self.failures


def _year_chunks(first: date, last: date) -> list[tuple[date, date]]:
    """[first, last] cut at each new year: ESIOS and ENTSO-E are asked a year at most."""
    chunks = []
    start = first
    while start <= last:
        end = min(last, date(start.year, 12, 31))
        chunks.append((start, end))
        start = date(start.year + 1, 1, 1)
    return chunks


def load(
    store: RawStore,
    clients: Clients,
    first: date,
    last: date,
    sources: tuple[str, ...] = SOURCES,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    *,
    skip_unchanged: bool = False,
) -> LoadReport:
    """Load the Madrid days `first` to `last` from each source.

    One day is `load(day, day)`; a backfill is a longer range. ESIOS is asked a year at a
    time, OMIE a day at a time, MIBGAS a yearly file at a time, ENTSO-E a year of each
    request at a time (a request with no data yet is "missing", not a failure). A failing
    request is reported and the rest go on. With `skip_unchanged` (the daily flow, which
    asks for the same days several times a day) a download equal to the last one of its
    request is not landed again: it would add no row and one more file to keep.
    """
    if first > last:
        raise ValueError(f"the range starts ({first}) after it ends ({last})")
    report = LoadReport()

    pending: list[tuple[pl.DataFrame, LandingRecord]] = []

    def land_and_add(source: str, year: int, download: Download, *, later: bool = False) -> None:
        fingerprint = download.fingerprint or sha256(download.body)
        if (
            skip_unchanged
            and store.landing.last_fingerprint(source, year, download.request_key) == fingerprint
        ):
            report.unchanged += 1
            return
        record = store.landing.save(
            source=source,
            request_key=download.request_key,
            year=year,
            url=download.url,
            body=download.body,
            file_format=download.file_format,
            downloaded_at=now(),
            content_sha256=download.fingerprint,
        )
        report.downloads += 1
        table, rows = read_landing(record, download.body)
        if later:  # added with the rest of its source, in one write per year
            pending.append((rows, record))
        else:
            report.new_rows += store.add(table, rows, record)

    def attempt(what: str, action: Callable[[], None]) -> None:
        try:
            action()
        except (SourceError, NetworkError, ReaderError) as error:
            log.error("%s failed: %s", what, error)
            report.failures.append(f"{what}: {error}")

    with store.lock():
        if "omie" in sources and clients.omie is not None:
            omie = clients.omie
            start = max(first, FIRST_DAY["omie"])
            zip_years = [y for y in OMIE_ZIP_YEARS if start.year <= y <= last.year]
            for year in zip_years:

                def omie_year(year: int = year) -> None:
                    archive = omie.year_archive(year)
                    if archive is None:
                        report.missing.append(f"OMIE {year} archive")
                    else:
                        land_and_add("omie", year, archive)

                attempt(f"OMIE {year} archive", omie_year)
            for day in days(start, last):
                if day.year in OMIE_ZIP_YEARS:
                    continue

                def omie_day(day: date = day) -> None:
                    found = omie.day(day)
                    if not found:
                        report.missing.append(f"OMIE {day}")
                    for download in found:
                        land_and_add("omie", day.year, download)

                attempt(f"OMIE {day}", omie_day)
        if "esios" in sources and clients.esios is not None:
            esios = clients.esios
            for indicator in ESIOS_INDICATORS:
                start = max(first, FIRST_DAY[indicator])
                if start > last:
                    continue
                for chunk_first, chunk_last in _year_chunks(start, last):
                    geo = SPAIN_GEO_ID if indicator == ESIOS_PRICE else None

                    def esios_chunk(
                        indicator: int = indicator,
                        a: date = chunk_first,
                        b: date = chunk_last,
                        geo: int | None = geo,
                    ) -> None:
                        download = esios.indicator(indicator, a, b, geo)
                        if indicator == ESIOS_PRICE:
                            rows = read_esios(download.body, download.request_key)
                            # On 31 December the days asked for are cut at the new year, and
                            # tomorrow's price is asked for alone, hours before it is out.
                            if rows.is_empty() and now() < PRICE_SERIES.known_at(a):
                                report.missing.append(f"ESIOS {indicator} {a} to {b}")
                                return
                            keep_spain(rows, download.request_key)
                        land_and_add("esios", a.year, download)

                    attempt(f"ESIOS {indicator} {chunk_first} to {chunk_last}", esios_chunk)
        if "mibgas" in sources and clients.mibgas is not None:
            mibgas = clients.mibgas
            this_year = now().astimezone(MADRID).year
            gas_first = max(first - GAS_LOOKBACK, FIRST_DAY["mibgas"])
            for year in range(gas_first.year, last.year + 1):

                def mibgas_year(year: int = year) -> None:
                    try:
                        download = mibgas.year(year, closed=year < this_year)
                    except NoFileError:
                        # The file of a new year comes with its first trades. The first price
                        # that only it has is the gas of 2 January, traded on the 1st.
                        if now() >= GAS_PRICE.known_at(date(year, 1, 2)):
                            raise
                        report.missing.append(f"MIBGAS {year}")
                        return
                    land_and_add("mibgas", year, download)

                attempt(f"MIBGAS {year}", mibgas_year)
        if "entsoe" in source_names(sources) and clients.entsoe is not None:
            client = clients.entsoe
            for request in entsoe.requests(entsoe_queries(sources)):
                start = max(first, request.first_day)
                if start > last:
                    continue
                for chunk_first, chunk_last in _year_chunks(start, last):

                    def entsoe_chunk(
                        request: entsoe.Request = request,
                        a: date = chunk_first,
                        b: date = chunk_last,
                    ) -> None:
                        download = client.fetch(request, a, b)
                        if download is None:
                            report.missing.append(f"ENTSOE {request.stem} {a} to {b}")
                        else:
                            land_and_add("entsoe", a.year, download, later=True)

                    attempt(f"ENTSOE {request.stem} {chunk_first} to {chunk_last}", entsoe_chunk)
            report.new_rows += store.add_many(ENTSOE_VALUES, pending)
    return report


def rebuild(store: RawStore) -> dict[str, int]:
    """Regenerate every raw table from the landing files alone (test T-49). Returns the rows
    of each table."""
    parts: dict[str, list[pl.DataFrame]] = {name: [] for name in TABLES}
    with store.lock():
        for record in store.landing.records():
            table, rows = read_landing(record, store.landing.read(record))
            parts[table.name].append(
                rows.with_columns(
                    landing_file=pl.lit(record.file),
                    landing_sha256=pl.lit(record.sha256),
                    downloaded_at=pl.lit(record.downloaded).dt.convert_time_zone("UTC"),
                )
            )
        frames = {
            name: pl.concat([f.cast(TABLES[name].schema) for f in frames])
            if frames
            else pl.DataFrame(schema=TABLES[name].schema)
            for name, frames in parts.items()
        }
        store.replace_all(frames)
    return {name: store.read(TABLES[name]).height for name in TABLES}
