"""Health check of the data store: Parquet files queried with DuckDB (D-018).

The store is a folder (`DATA_DIR`, `data/` by default). The check writes a small table
there with DuckDB, reads it back with polars and removes it, so a folder that cannot be
written, or a broken Parquet stack, fails before any real data is loaded (test T-27).
"""

import contextlib
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import polars as pl

DEFAULT_DATA_DIR = Path("data")


class StoreError(RuntimeError):
    """The data store cannot be used."""


def data_dir() -> Path:
    """The store folder: `DATA_DIR` from the environment, or `data/`."""
    return Path(os.environ.get("DATA_DIR", DEFAULT_DATA_DIR))


def sample_table() -> pl.DataFrame:
    """Two quarter-hours of made-up prices, with the time each one became known."""
    return pl.DataFrame(
        {
            "delivery_start": [
                datetime(2026, 12, 5, 23, 0, tzinfo=UTC),
                datetime(2026, 12, 5, 23, 15, tzinfo=UTC),
            ],
            "known_at": [datetime(2026, 12, 5, 12, 45, tzinfo=UTC)] * 2,
            "price_eur_mwh": [61.25, -0.5],
        }
    )


def check_store(folder: Path) -> int:
    """Write the sample table to `folder` with DuckDB, read it back and remove it.

    Returns the number of rows read back. Raises StoreError, naming the folder, if the
    folder cannot be written or the table does not come back identical.
    """
    expected = sample_table()
    target = folder / f".store-check-{uuid.uuid4().hex}.parquet"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with duckdb.connect() as con:
            con.register("sample", expected)
            con.execute(f"COPY sample TO '{target.as_posix()}' (FORMAT parquet)")
        read_back = pl.read_parquet(target)
    except (OSError, duckdb.Error) as error:
        raise StoreError(f"the data folder {folder} cannot be used: {error}") from error
    finally:
        # Nothing to remove when the folder itself could not be made.
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
    if not read_back.equals(expected):
        raise StoreError(f"the data folder {folder} returned a different table")
    return read_back.height
