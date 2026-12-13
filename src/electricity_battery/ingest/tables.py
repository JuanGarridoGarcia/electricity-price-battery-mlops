"""Raw tables: what each download contained, read into fixed columns (D-025, D-027).

One Parquet file per table and year of the delivery day (Madrid calendar), so a daily load
rewrites only the current year (D-027). Every row carries where it came from: the landing
file, its fingerprint and when it was downloaded.

A raw table keeps what was received, not "the truth": if a later download brings the same
values, nothing changes (the row keeps its first download time, so loading twice is a no-op,
test T-13); if it brings different values (a revision), both versions stay, each with its own
download time. Choosing which one counts at a given hour is step 2.3.

Writes are safe (test T-50): a new file is written beside the old one and swapped in with a
single rename, and a lock lets only one load write at a time.
"""

import contextlib
import fcntl
import os
import shutil
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl

from electricity_battery.ingest.landing import Landing, LandingRecord
from electricity_battery.ingest.readers import (
    ENTSOE_SCHEMA,
    ESIOS_SCHEMA,
    MIBGAS_SCHEMA,
    OMIE_SCHEMA,
    UTC_TIME,
)

PROVENANCE = pl.Schema(
    {"landing_file": pl.String(), "landing_sha256": pl.String(), "downloaded_at": UTC_TIME}
)


@dataclass(frozen=True)
class RawTable:
    """A raw table: its columns, and which of them say what the value is."""

    name: str
    data: pl.Schema
    # Columns that describe the download rather than the value: two rows that differ only
    # in these are the same fact, and the first download is kept.
    ignored: tuple[str, ...] = ()

    @property
    def schema(self) -> pl.Schema:
        return pl.Schema({**dict(self.data), **dict(PROVENANCE)})

    @property
    def identity(self) -> list[str]:
        return [c for c in self.data.names() if c not in self.ignored]


OMIE_PRICES = RawTable("omie_prices", OMIE_SCHEMA)
ESIOS_VALUES = RawTable("esios_values", ESIOS_SCHEMA, ignored=("values_updated_at",))
MIBGAS_GAS = RawTable("mibgas_gas", MIBGAS_SCHEMA, ignored=("issued_at",))
ENTSOE_VALUES = RawTable("entsoe_values", ENTSOE_SCHEMA)
TABLES = {t.name: t for t in (OMIE_PRICES, ESIOS_VALUES, MIBGAS_GAS, ENTSOE_VALUES)}


class StoreBusyError(RuntimeError):
    """Another load is writing to the same data store."""


def _canonical(table: RawTable, frame: pl.DataFrame) -> pl.DataFrame:
    """One row per fact (first download wins), in a fixed order and with fixed types."""
    frame = frame.select(table.schema.names()).cast(table.schema)
    order = [*table.identity, "downloaded_at", "landing_file"]
    frame = frame.sort(order, nulls_last=True)
    frame = frame.unique(subset=table.identity, keep="first", maintain_order=True)
    return frame


class RawStore:
    """The raw tables of a data folder, plus its landing layer."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.landing = Landing(data_dir / "landing")
        self.raw = data_dir / "raw"

    # ---------------------------------------------------------------- locking and files

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """Only one writer at a time; a second one fails at once with a clear message.

        flock is released by the system if the process dies, so a crash never leaves the
        store locked.
        """
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with (self.data_dir / ".write.lock").open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise StoreBusyError(
                    f"another load is writing to {self.data_dir}; try again when it ends"
                ) from error
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def partition(self, table: RawTable, year: int) -> Path:
        return self.raw / table.name / f"year={year}" / "part.parquet"

    def _years(self, table: RawTable) -> list[int]:
        folder = self.raw / table.name
        if not folder.exists():
            return []
        return sorted(int(p.name.split("=")[1]) for p in folder.glob("year=*") if p.is_dir())

    @staticmethod
    def write_safely(
        frame: pl.DataFrame, target: Path, metadata: dict[str, str] | None = None
    ) -> None:
        """Write `frame` to `target` so that a reader sees the old file or the new one, never
        half of one: write beside it, flush to disk, then rename over it. `metadata` goes
        into the Parquet footer."""
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            frame.write_parquet(temporary, statistics=True, metadata=metadata)
            with temporary.open("rb") as handle:
                os.fsync(handle.fileno())
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    # ---------------------------------------------------------------- reading

    def read(self, table: RawTable, year: int | None = None) -> pl.DataFrame:
        years = [year] if year is not None else self._years(table)
        parts = [
            pl.read_parquet(self.partition(table, y))
            for y in years
            if self.partition(table, y).exists()
        ]
        if not parts:
            return pl.DataFrame(schema=table.schema)
        return pl.concat(parts)

    # ---------------------------------------------------------------- writing

    def add(self, table: RawTable, rows: pl.DataFrame, record: LandingRecord) -> int:
        """Merge the rows of one download into the table. Returns the rows that were new.

        Must be called inside `lock()`. Only the years present in `rows` are rewritten.
        """
        return self.add_many(table, [(rows, record)])

    def add_many(self, table: RawTable, downloads: list[tuple[pl.DataFrame, LandingRecord]]) -> int:
        """`add` for several downloads at once: each year is rewritten once, not once per
        download (ENTSO-E brings a dozen downloads for the same year). The result is the
        same as adding them one by one, since the first download of a fact always wins."""
        if not downloads:
            return 0
        rows = pl.concat(
            [
                part.select(table.data.names())
                .cast(table.data)
                .with_columns(
                    landing_file=pl.lit(record.file),
                    landing_sha256=pl.lit(record.sha256),
                    downloaded_at=pl.lit(record.downloaded, UTC_TIME),
                )
                for part, record in downloads
            ]
        )
        added = 0
        for (year,), part in rows.group_by(pl.col("delivery_day").dt.year(), maintain_order=True):
            current = self.read(table, int(year))
            merged = _canonical(
                table,
                pl.concat([current, part.select(table.schema.names()).cast(table.schema)]),
            )
            added += merged.height - current.height
            # Rewrite only if something changed: loading the same data twice touches nothing.
            if not merged.equals(current) or not self.partition(table, int(year)).exists():
                self.write_safely(merged, self.partition(table, int(year)))
        return added

    def delete_day(self, day: date) -> int:
        """Remove every row of delivery day `day` from the raw tables. The landing files stay
        (they are the record of what was received); loading the day again restores it.
        Must be called inside `lock()`. Returns the rows removed."""
        removed = 0
        for table in TABLES.values():
            target = self.partition(table, day.year)
            if not target.exists():
                continue
            current = pl.read_parquet(target)
            kept = current.filter(pl.col("delivery_day") != day)
            if kept.height != current.height:
                removed += current.height - kept.height
                self.write_safely(kept, target)
        return removed

    def replace_all(self, tables: dict[str, pl.DataFrame]) -> None:
        """Replace every raw table with the given contents (used by the rebuild).

        Must be called inside `lock()`. The new tables are written to a fresh folder and then
        swapped in, so a failure leaves the old tables as they were.
        """
        fresh = self.data_dir / f".raw-rebuild-{uuid.uuid4().hex}"
        old = self.data_dir / f".raw-old-{uuid.uuid4().hex}"
        try:
            for name, frame in tables.items():
                table = TABLES[name]
                frame = _canonical(table, frame)
                for (year,), part in frame.group_by(pl.col("delivery_day").dt.year()):
                    target = fresh / table.name / f"year={year}" / "part.parquet"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    part.sort([*table.identity, "downloaded_at"], nulls_last=True).write_parquet(
                        target
                    )
            if self.raw.exists():
                self.raw.rename(old)
            fresh.mkdir(parents=True, exist_ok=True)
            fresh.rename(self.raw)
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
            shutil.rmtree(old, ignore_errors=True)


def latest_omie_prices(prices: pl.DataFrame) -> pl.DataFrame:
    """One row per period: the highest file version OMIE published for its day (test T-02).

    The version used stays in the `file_version` column, so it is recorded with the price.
    """
    best = prices.group_by("delivery_day").agg(pl.col("file_version").max().alias("best"))
    chosen = prices.join(best, on="delivery_day").filter(pl.col("file_version") == pl.col("best"))
    chosen = chosen.drop("best").sort("delivery_start", "downloaded_at")
    # Two downloads of the same version with different values would be a revision without
    # a new version number: keep the first one received, as for every raw table.
    return chosen.unique(subset=["delivery_start"], keep="first", maintain_order=True)
