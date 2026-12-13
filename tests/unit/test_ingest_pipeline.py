"""T-53: the backfill and the daily load are the same code, and the commands reject bad
dates with a clear message."""

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.cli import _day, main
from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
)
from electricity_battery.ingest.tables import TABLES, RawStore
from electricity_battery.ingest.timeutil import MADRID, days
from tests.unit.ingest_samples import FakeHttp, FakeTime, Ticker, fake_internet


def _clients(http: FakeHttp) -> pipeline.Clients:
    time = FakeTime()
    pacer = Pacer(0.5, sleep=time.sleep, clock=time.clock)
    return pipeline.Clients(
        omie=OmieClient(http, pacer),
        esios=EsiosClient(http, "fake-token", sleep=time.sleep, pacer=pacer),
        mibgas=MibgasClient(http, pacer),
        entsoe=EntsoeClient(http, "fake-token", sleep=time.sleep, pacer=pacer),
    )


def _data(store: RawStore) -> dict[str, pl.DataFrame]:
    return {
        name: store.read(table).select(table.identity).sort(table.identity, nulls_last=True)
        for name, table in TABLES.items()
    }


# T-53
def test_backfill_gives_the_same_rows_as_loading_day_by_day(tmp_path: Path) -> None:
    # Across a new year and across OMIE's switch from yearly archives to daily files.
    first, last = date(2022, 12, 30), date(2023, 1, 2)
    backfilled = RawStore(tmp_path / "backfill")
    report = pipeline.load(backfilled, _clients(fake_internet()), first, last, now=Ticker())
    assert report.ok

    daily = RawStore(tmp_path / "daily")
    clock = Ticker()
    for day in days(first, last):
        assert pipeline.load(daily, _clients(fake_internet()), day, day, now=clock).ok

    one_go, day_by_day = _data(backfilled), _data(daily)
    for name in TABLES:
        assert one_go[name].height > 0, name
        assert one_go[name].equals(day_by_day[name]), name


def test_esios_backfill_asks_a_year_at_a_time(tmp_path: Path) -> None:
    http = fake_internet()
    pipeline.load(
        RawStore(tmp_path),
        _clients(http),
        date(2024, 6, 1),
        date(2026, 2, 1),
        ("esios",),
        now=Ticker(),
    )
    price_calls = [url for url, _ in http.calls if "/indicators/600?" in url]
    assert len(price_calls) == 3  # 2024 (from June), 2025, 2026 (to February)


def test_dates_are_checked(capsys: pytest.CaptureFixture[str]) -> None:
    tomorrow = datetime.now(MADRID).date() + timedelta(days=1)
    assert _day(tomorrow.isoformat()) == tomorrow  # tomorrow's prices are published today
    with pytest.raises(argparse.ArgumentTypeError, match="in the future"):
        _day((tomorrow + timedelta(days=1)).isoformat())

    for argv, message in [
        (["ingest", "--date", "5/12/2026"], "is not a date like 2026-12-05"),
        (["ingest", "--date", "2026-02-30"], "is not a date like 2026-12-05"),
        (["backfill", "--from", "2026-12-05", "--to", "2026-12-01"], "is after --to"),
        (["ingest", "--date", (tomorrow + timedelta(days=2)).isoformat()], "in the future"),
    ]:
        with pytest.raises(SystemExit) as stopped:
            main(argv)
        assert stopped.value.code == 2
        assert message in capsys.readouterr().err

    with pytest.raises(ValueError, match="starts"):
        pipeline.load(
            RawStore(Path("unused")), pipeline.Clients(), date(2026, 12, 5), date(2026, 12, 1)
        )
