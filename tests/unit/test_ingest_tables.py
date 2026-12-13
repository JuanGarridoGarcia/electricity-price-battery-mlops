"""Raw tables (D-025, D-027): idempotent loads (T-13), versions and duplicates (T-02),
rebuilt from the landing files (T-49), safe writes and the lock (T-50), one file per year
(T-51), and loading, reloading and deleting a day (T-52)."""

import hashlib
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
)
from electricity_battery.ingest.tables import (
    ESIOS_VALUES,
    OMIE_PRICES,
    TABLES,
    RawStore,
    StoreBusyError,
    latest_omie_prices,
)
from tests.unit.ingest_samples import FakeHttp, FakeTime, Ticker, fake_internet, fake_omie


def _clients(http: FakeHttp) -> pipeline.Clients:
    time = FakeTime()
    pacer = Pacer(0.5, sleep=time.sleep, clock=time.clock)
    return pipeline.Clients(
        omie=OmieClient(http, pacer),
        esios=EsiosClient(http, "fake-token", sleep=time.sleep, pacer=pacer),
        mibgas=MibgasClient(http, pacer),
        entsoe=EntsoeClient(http, "fake-token", sleep=time.sleep, pacer=pacer),
    )


def _load(
    store: RawStore,
    first: date,
    last: date,
    http: FakeHttp | None = None,
    now: Ticker | None = None,
    sources: tuple[str, ...] = pipeline.SOURCES,
) -> pipeline.LoadReport:
    clients = _clients(http or fake_internet())
    report = pipeline.load(store, clients, first, last, sources, now=now or Ticker())
    assert report.ok, report
    return report


def _fingerprints(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*.parquet"))
    }


# T-13
def test_loading_the_same_day_twice_changes_nothing(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    clock = Ticker()
    first = _load(store, date(2026, 12, 5), date(2026, 12, 5), now=clock)
    before = _fingerprints(store.raw)

    second = _load(store, date(2026, 12, 5), date(2026, 12, 5), now=clock)

    assert first.new_rows > 0
    assert second.new_rows == 0
    assert _fingerprints(store.raw) == before  # same files, byte for byte
    assert second.downloads == first.downloads  # downloaded again and kept in landing


# T-02
def test_highest_omie_version_is_used_and_recorded(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    day = date(2026, 12, 5)
    http = FakeHttp(routes={"https://www.omie.es/": fake_omie({day: (1, 2)})})
    _load(store, day, day, http=http, sources=("omie",))

    raw = store.read(OMIE_PRICES)
    assert sorted(set(raw["file_version"])) == [1, 2]  # both kept: what was received
    latest = latest_omie_prices(raw)
    assert latest.height == 96
    assert latest["delivery_start"].is_unique().all()
    assert set(latest["file_version"]) == {2}


def test_overlapping_downloads_leave_no_duplicate_periods(tmp_path: Path) -> None:
    """A year request and a day request of ESIOS hold the same values: one row each."""
    store = RawStore(tmp_path)
    _load(store, date(2026, 12, 1), date(2026, 12, 5))
    _load(store, date(2026, 12, 3), date(2026, 12, 3))

    for table in TABLES.values():
        frame = store.read(table)
        assert not frame.select(table.identity).is_duplicated().any(), table.name
    esios = store.read(ESIOS_VALUES)
    assert not esios.select("indicator", "geo_id", "delivery_start").is_duplicated().any()


# T-49
def test_raw_tables_are_rebuilt_from_landing_exactly(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2025, 12, 30), date(2026, 1, 2))
    before = _fingerprints(store.raw)

    pipeline.rebuild(store)
    assert _fingerprints(store.raw) == before

    for path in store.raw.rglob("*.parquet"):
        path.unlink()
    pipeline.rebuild(store)
    assert _fingerprints(store.raw) == before


def test_raw_tables_have_fixed_columns_and_types(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2026, 12, 5), date(2026, 12, 5))

    for table in TABLES.values():
        frame = store.read(table)
        assert frame.height > 0, table.name
        assert frame.schema == table.schema, table.name
        assert frame.schema["downloaded_at"] == pl.Datetime("us", "UTC")
        assert frame["landing_file"].null_count() == 0


# T-50
def test_a_failed_write_leaves_the_old_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2026, 12, 5), date(2026, 12, 5))
    before = _fingerprints(store.raw)
    original = pl.DataFrame.write_parquet

    def crash_half_way(self: pl.DataFrame, file: Path, **kwargs: object) -> None:
        Path(file).write_bytes(b"PAR1 half a file")  # something reached the disk...
        raise OSError("disk full")  # ...and then the write died

    monkeypatch.setattr(pl.DataFrame, "write_parquet", crash_half_way)
    with pytest.raises(OSError, match="disk full"):
        _load(store, date(2026, 12, 6), date(2026, 12, 6))
    monkeypatch.setattr(pl.DataFrame, "write_parquet", original)

    assert _fingerprints(store.raw) == before
    assert not [p for p in store.raw.rglob("*") if p.name.endswith(".tmp")]


def test_a_second_writer_fails_clearly(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    with store.lock():
        with (
            pytest.raises(StoreBusyError, match=f"another load is writing to {tmp_path}"),
            RawStore(tmp_path).lock(),
        ):
            pass
        with pytest.raises(StoreBusyError):
            pipeline.load(
                RawStore(tmp_path), _clients(fake_internet()), date(2026, 12, 5), date(2026, 12, 5)
            )
    with RawStore(tmp_path).lock():  # free again once the first one ends
        pass


# T-51
def test_rows_go_to_the_file_of_their_year(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2025, 12, 31), date(2026, 1, 1))

    for year in (2025, 2026):
        frame = pl.read_parquet(store.partition(ESIOS_VALUES, year))
        assert set(frame["delivery_day"].dt.year()) == {year}
    new_year = pl.read_parquet(store.partition(ESIOS_VALUES, 2026))
    # 00:00 in Madrid on 1 January is 23:00 UTC on 31 December: it belongs to 2026.
    assert new_year["delivery_start"].min() == datetime(2025, 12, 31, 23, 0, tzinfo=UTC)


def test_loading_a_day_rewrites_only_its_year(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2025, 12, 30), date(2025, 12, 31), sources=("omie",))
    old_year = store.partition(OMIE_PRICES, 2025)
    before = (old_year.read_bytes(), old_year.stat().st_mtime_ns)

    _load(store, date(2026, 12, 5), date(2026, 12, 5), sources=("omie",))

    assert (old_year.read_bytes(), old_year.stat().st_mtime_ns) == before
    assert store.partition(OMIE_PRICES, 2026).exists()


# T-52
def test_a_day_is_deleted_and_reloaded_without_side_effects(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    _load(store, date(2026, 12, 4), date(2026, 12, 5))
    full = {name: store.read(table) for name, table in TABLES.items()}
    landing_before = sorted(p.name for p in store.landing.root.rglob("*"))
    data = OMIE_PRICES.data.names()

    with store.lock():
        removed = store.delete_day(date(2026, 12, 5))

    assert removed > 0
    for table in (OMIE_PRICES, ESIOS_VALUES):  # the made-up gas file has only January
        frame = store.read(table)
        assert date(2026, 12, 5) not in frame["delivery_day"].to_list()
        assert date(2026, 12, 4) in frame["delivery_day"].to_list()
    assert store.read(TABLES["mibgas_gas"]).equals(full["mibgas_gas"])
    assert sorted(p.name for p in store.landing.root.rglob("*")) == landing_before

    # Downloaded again: the same values come back (with the new download time).
    _load(
        store, date(2026, 12, 5), date(2026, 12, 5), now=Ticker(datetime(2026, 12, 7, tzinfo=UTC))
    )
    assert (
        store.read(OMIE_PRICES)
        .select(data)
        .sort("delivery_start")
        .equals(full["omie_prices"].select(data).sort("delivery_start"))
    )
    # Rebuilt from landing: exactly as before the delete (first download times included).
    pipeline.rebuild(store)
    for name, table in TABLES.items():
        assert store.read(table).equals(full[name]), name
