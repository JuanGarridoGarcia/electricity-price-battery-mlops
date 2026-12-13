"""Validation runs (D-029): the daily load stops on a corrupt day (T-59), a backfill puts it
in quarantine and goes on (T-60), every run writes a report and running again changes
nothing (T-61), and damaged original files are found (R-18)."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.ingest import pipeline
from electricity_battery.ingest.tables import RawStore
from electricity_battery.quality.validate import read_quarantine, validate
from electricity_battery.quality.views import Data
from tests.unit.quality_samples import clean_data

FIRST, BAD, LAST = date(2026, 3, 9), date(2026, 3, 10), date(2026, 3, 11)
RUN = datetime(2026, 12, 6, 18, 0, tzinfo=UTC)


def store_with(tmp_path: Path, data: Data) -> RawStore:
    store = RawStore(tmp_path / "data")
    with store.lock():
        store.replace_all(
            {
                "omie_prices": data.omie_raw,
                "esios_values": data.esios_raw,
                "mibgas_gas": data.gas_raw,
                "entsoe_values": data.entsoe_raw,
            }
        )
    return store


def corrupt(data: Data, *, omie: bool = True, gas: bool = False) -> Data:
    """BAD loses a quarter-hour of OMIE (95 instead of 96) and/or gets an impossible gas price."""
    if omie:
        start = datetime(2026, 3, 10, 12, 15, tzinfo=UTC)
        data = replace(data, omie_raw=data.omie_raw.filter(pl.col("delivery_start") != start))
    if gas:
        gas_raw = data.gas_raw.with_columns(
            last_price=pl.when(pl.col("delivery_day") == BAD)
            .then(5000.0)
            .otherwise(pl.col("last_price"))
        )
        data = replace(data, gas_raw=gas_raw)
    return data


def no_download(*_args: object, **_kwargs: object) -> pipeline.LoadReport:
    return pipeline.LoadReport()


def offline(monkeypatch: pytest.MonkeyPatch, store: RawStore) -> None:
    """The commands run on `store` with no client and no download (no token needed)."""
    monkeypatch.setenv("DATA_DIR", str(store.data_dir))
    monkeypatch.setattr(cli, "_clients", lambda _sources: pipeline.Clients())
    monkeypatch.setattr(pipeline, "load", no_download)


# T-59
def test_a_corrupt_day_stops_the_daily_load_with_a_clear_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = store_with(tmp_path, corrupt(clean_data(FIRST, LAST)))
    offline(monkeypatch, store)
    assert cli.main(["ingest", "--date", BAD.isoformat()]) == 1
    error = capsys.readouterr().err
    assert "CRITICAL R-01 omie_prices/omie_price 2026-03-10: 95 periods, expected 96" in error
    # A clean day passes.
    assert cli.main(["ingest", "--date", LAST.isoformat()]) == 0


# T-60
def test_a_backfill_quarantines_the_bad_series_and_day_and_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = store_with(tmp_path, corrupt(clean_data(FIRST, LAST), gas=True))
    offline(monkeypatch, store)
    code = cli.main(["backfill", "--from", FIRST.isoformat(), "--to", LAST.isoformat()])
    assert code == 0
    assert "2 critical" in capsys.readouterr().out
    quarantine = read_quarantine(store).select("series", "delivery_day", "rule").rows()
    # Only the bad series of the bad day: the other series of that day stay usable.
    assert quarantine == [("mibgas_gas", BAD, "R-14"), ("omie_price", BAD, "R-01")]


# T-61
@pytest.mark.image
def test_every_run_writes_a_report_even_when_everything_passes(tmp_path: Path) -> None:
    store = store_with(tmp_path, clean_data(FIRST, LAST))
    result = validate(store, FIRST, LAST, now=lambda: RUN)
    assert result.ok
    assert result.report is not None
    report = json.loads(result.report.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert (report["critical"], report["warnings"], report["findings"]) == (0, 0, [])
    assert [r["id"] for r in report["rules"]][:2] == ["R-01", "R-02"]


def test_validating_again_changes_nothing_and_a_fixed_day_leaves_quarantine(
    tmp_path: Path,
) -> None:
    data = clean_data(FIRST, LAST)
    store = store_with(tmp_path, corrupt(data))
    first = validate(store, FIRST, LAST, now=lambda: RUN)
    quarantine = read_quarantine(store)
    second = validate(store, FIRST, LAST, now=lambda: RUN.replace(hour=19))
    assert first.findings == second.findings
    assert read_quarantine(store).drop("run_at").equals(quarantine.drop("run_at"))
    assert read_quarantine(store).height == 1

    # The day is loaded again, correctly: it leaves the quarantine.
    store = store_with(tmp_path, data)
    assert validate(store, BAD, BAD, now=lambda: RUN.replace(hour=20)).ok
    assert read_quarantine(store).is_empty()


def test_quarantine_outside_the_validated_range_is_kept(tmp_path: Path) -> None:
    store = store_with(tmp_path, corrupt(clean_data(FIRST, LAST)))
    validate(store, FIRST, LAST, now=lambda: RUN)
    validate(store, LAST, LAST, now=lambda: RUN.replace(hour=19))
    assert read_quarantine(store)["delivery_day"].to_list() == [BAD]


# T-58, R-18
def test_r18_a_damaged_original_file_is_critical(tmp_path: Path) -> None:
    store = store_with(tmp_path, clean_data(FIRST, LAST))
    record = store.landing.save(
        source="omie",
        request_key="day_file",
        year=2026,
        url="https://www.omie.es/x",
        body=b"some bytes",
        file_format="txt",
        downloaded_at=RUN,
    )
    assert validate(store, FIRST, LAST, now=lambda: RUN).ok
    (store.landing.root / record.file).write_bytes(b"damaged")
    result = validate(store, FIRST, LAST, now=lambda: RUN.replace(hour=19))
    (finding,) = result.critical
    assert (finding.rule, finding.series, finding.delivery_day) == ("R-18", "omie", None)
    assert record.file in finding.detail
    assert read_quarantine(store).is_empty()  # a file is not a day: reported, not quarantined
