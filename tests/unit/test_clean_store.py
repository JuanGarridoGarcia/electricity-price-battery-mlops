"""Step 2.3 with a data folder: the clean table is written with its version label (T-69),
leaves out the quarantine (T-68), takes revision times from the landing cards (T-67), and
the commands ask at the plan's hour, never the clock's (T-70, T-72)."""

import json
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.clean import query
from electricity_battery.clean.calendar import FRENCH
from electricity_battery.clean.table import (
    FIRST_VERSION_NOT_SEEN,
    VERSION_KEY,
    build_clean,
    clean_path,
    read_clean,
)
from electricity_battery.ingest import pipeline
from electricity_battery.ingest.tables import RawStore
from electricity_battery.quality.validate import validate
from tests.unit.ingest_samples import Ticker, fake_internet
from tests.unit.quality_samples import clean_data, omie_rows
from tests.unit.test_ingest_pipeline import _clients
from tests.unit.test_quality_validate import BAD, FIRST, LAST, corrupt, offline, store_with

MADRID = ZoneInfo("Europe/Madrid")
RUN = datetime(2026, 12, 7, 17, 0, tzinfo=ZoneInfo("UTC"))


# T-69
def test_t69_the_version_is_stored_in_the_table_and_the_report(tmp_path: Path) -> None:
    store = store_with(tmp_path, clean_data(FIRST, LAST))
    build = build_clean(store, RUN)
    assert pl.read_parquet_metadata(clean_path(store))[VERSION_KEY] == build.version
    assert build.report is not None
    report = json.loads(build.report.read_text(encoding="utf-8"))
    assert report[VERSION_KEY] == build.version
    assert read_clean(store).version == build.version
    assert build_clean(store, RUN + timedelta(hours=1)).version == build.version


# T-67, T-69
@pytest.mark.image
def test_t67_t69_a_copy_of_the_original_files_gives_the_same_table_and_version(
    tmp_path: Path,
) -> None:
    first, last = date(2026, 3, 28), date(2026, 3, 30)
    original = RawStore(tmp_path / "original")
    assert pipeline.load(original, _clients(fake_internet()), first, last, now=Ticker()).ok
    built = build_clean(original, RUN)

    # A plain copy: new file times, same cards. Download times come from the cards.
    copy = RawStore(tmp_path / "elsewhere")
    shutil.copytree(original.landing.root, copy.landing.root, copy_function=shutil.copy)
    pipeline.rebuild(copy)
    rebuilt = build_clean(copy, RUN + timedelta(days=1))
    assert rebuilt.version == built.version
    assert rebuilt.table.equals(built.table)


# T-67
def test_t67_the_report_counts_omie_days_without_version_1(tmp_path: Path) -> None:
    data = clean_data(FIRST, LAST)
    omie = pl.concat(
        [data.omie_raw.filter(pl.col("delivery_day") != BAD), omie_rows(BAD, version=2)]
    )
    store = store_with(tmp_path, type(data)(omie, data.esios_raw, data.gas_raw))
    build = build_clean(store, RUN)
    assert build.first_version_not_seen == [BAD]
    assert build.report is not None
    report = json.loads(build.report.read_text(encoding="utf-8"))
    assert report[FIRST_VERSION_NOT_SEEN] == [BAD.isoformat()]


# T-68
def test_t68_series_days_in_quarantine_are_left_out_and_listed(tmp_path: Path) -> None:
    store = store_with(tmp_path, corrupt(clean_data(FIRST, LAST)))  # BAD loses an OMIE period
    assert not validate(store, FIRST, LAST, now=lambda: RUN).ok
    build = build_clean(store, RUN)
    on_bad = build.table.filter(pl.col("delivery_day") == BAD)
    assert set(on_bad["series"].unique()) == {
        "esios_price_es",
        "ree_demand",
        "ree_wind",
        "ree_solar",
        "ree_wind_solar",
        "gas_price",
        *(s.name for s in FRENCH),
    }
    assert set(build.left_out.select("series", "delivery_day").iter_rows()) == {
        ("omie_price_es", BAD),
        ("omie_price_pt", BAD),
    }
    # The decision then falls back to ESIOS for that day (T-15), with a warning.
    price = query.price_at(build.table, BAD, datetime.combine(BAD, datetime.min.time(), MADRID))
    assert price.source == "esios"


# T-70
def test_t70_the_inputs_command_asks_at_the_plan_hour_never_the_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = store_with(tmp_path, clean_data(FIRST, LAST))
    offline(monkeypatch, store)
    assert cli.main(["build-clean"]) == 0
    asked: list[datetime] = []
    real_as_of = query.as_of

    def spy(table: pl.DataFrame, at: datetime, series: object = None) -> pl.DataFrame:
        asked.append(at)
        return real_as_of(table, at, series)  # type: ignore[arg-type]

    monkeypatch.setattr(query, "as_of", spy)
    for plan in ("official", "fallback"):
        asked.clear()
        cli.main(["inputs", "--date", BAD.isoformat(), "--plan", plan])
        assert asked, "the command must go through query.as_of"
        assert set(asked) == {query.decision_time(BAD, plan)}
    out = capsys.readouterr().out
    assert "known at 2026-03-10 11:00 CET" in out
    assert "known at 2026-03-10 10:00 CET" in out


# T-72
def test_t72_the_daily_load_reports_values_missing_after_their_calendar_hour(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = clean_data(FIRST, LAST)
    esios = data.esios_raw.filter(
        ~((pl.col("indicator") == 1777) & (pl.col("delivery_day") == LAST))
    )
    store = store_with(tmp_path, type(data)(data.omie_raw, esios, data.gas_raw))
    offline(monkeypatch, store)
    cli.main(["ingest", "--date", LAST.isoformat()])
    err = capsys.readouterr().err
    assert f"calendar too early? ree_wind {LAST} missing" in err
