"""T-389 to T-392: the change of year (E-108). Data of the new year that is not out yet is no
failure; the same data still missing at the hour it must be there is one."""

import hashlib
import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import (
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
    Response,
)
from electricity_battery.ingest.tables import ESIOS_VALUES, MIBGAS_GAS, OMIE_PRICES, RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live import daily
from electricity_battery.live.state import LiveStore
from tests.unit import live_samples as ls
from tests.unit.ingest_samples import (
    FakeHttp,
    FakeTime,
    GasRow,
    Ticker,
    esios_json,
    fake_omie,
    mibgas_csv,
    mibgas_excel,
    quarter_starts,
    queue,
)

EVE = date(2026, 12, 31)
NEW_YEAR = date(2027, 1, 1)
SECOND = date(2027, 1, 2)
PRICE = pipeline.ESIOS_PRICE


# ---------------------------------------------------------------- T-389


def price_answer(*days: date) -> Response:
    """ESIOS's price of Spain for `days`; none of them: an answer without values."""
    values = [(start, 45.0, 3) for day in days for start in quarter_starts(day)]
    return Response(200, esios_json(PRICE, values))


def load_price(
    tmp_path: Path, first: date, last: date, now: datetime, *answers: Response
) -> tuple[pipeline.LoadReport, RawStore]:
    """Only the price of ESIOS, asked for at `now`; the forecasts answer without values."""
    price = queue(*answers)

    def answer(url: str) -> Response:
        indicator = int(url.split("/indicators/")[1].split("?")[0])
        return price(url) if indicator == PRICE else Response(200, esios_json(indicator, []))

    time = FakeTime()
    client = EsiosClient(
        FakeHttp(routes={"https://api.esios.ree.es/": answer}),
        "fake-token",
        sleep=time.sleep,
        pacer=Pacer(0.5, time.sleep, time.clock),
    )
    store = RawStore(tmp_path)
    report = pipeline.load(
        store, pipeline.Clients(esios=client), first, last, ("esios",), now=lambda: now
    )
    return report, store


def saved_prices(store: RawStore) -> list[str]:
    keys = [r.request_key for r in store.landing.records()]
    return [k for k in keys if k.startswith(f"{PRICE}_")]


# T-389
@pytest.mark.parametrize(("hour", "minute", "failed"), [(9, 35, 0), (14, 29, 0), (14, 30, 1)])
def test_t389_tomorrows_price_alone_is_a_failure_only_from_its_hour(
    tmp_path: Path, hour: int, minute: int, failed: int
) -> None:
    first = EVE - timedelta(days=1)
    now = ls.madrid(EVE, hour, minute)
    report, store = load_price(
        tmp_path, first, NEW_YEAR, now, price_answer(first, EVE), price_answer()
    )
    assert len(report.failures) == failed
    if failed:
        assert "no values for Spain" in report.failures[0]
    else:
        assert report.missing == [f"ESIOS {PRICE} 2027-01-01 to 2027-01-01"]
    assert saved_prices(store) == ["600_20261230_20261231_geo3"]  # never the empty answer


# T-389
def test_t389_an_empty_answer_about_past_days_is_always_a_failure(tmp_path: Path) -> None:
    morning = ls.madrid(date(2026, 12, 16), 9, 35)
    report, store = load_price(
        tmp_path, date(2026, 12, 9), date(2026, 12, 17), morning, price_answer()
    )
    assert len(report.failures) == 1
    assert "no values for Spain" in report.failures[0]
    assert saved_prices(store) == []


# T-389
def test_t389_the_price_is_saved_once_it_is_out(tmp_path: Path) -> None:
    report, store = load_price(
        tmp_path, NEW_YEAR, NEW_YEAR, ls.madrid(EVE, 13, 30), price_answer(NEW_YEAR)
    )
    assert report.ok
    rows = store.read(ESIOS_VALUES).filter(pl.col("delivery_day") == NEW_YEAR)
    assert rows.height == 96


# ---------------------------------------------------------------- T-390

GONE = Response(404, b"")
PAGE = Response(200, b"<!DOCTYPE html><html>not here</html>")


def load_gas(
    tmp_path: Path, day: date, now: datetime, answer: Callable[[str], Response]
) -> pipeline.LoadReport:
    time = FakeTime()
    client = MibgasClient(
        FakeHttp(routes={"https://www.mibgas.es/": answer}), Pacer(0.5, time.sleep, time.clock)
    )
    clients = pipeline.Clients(mibgas=client)
    return pipeline.load(RawStore(tmp_path), clients, day, day, ("mibgas",), now=lambda: now)


def files(year: int, new: Response, closed: Response | None = None) -> Callable[[str], Response]:
    """The gas file of `year` answers `new`; those of the years before are there."""

    def answer(url: str) -> Response:
        if f"MIBGAS_Data_{year}" in url:
            return new
        rows = [GasRow(date(year - 1, 12, 30), "GDAES_D+1", 30.0)]
        if ".csv" in url:
            return Response(200, mibgas_csv(rows))
        return closed or Response(200, mibgas_excel(rows))

    return answer


# T-390
@pytest.mark.parametrize("year", [2027, 2028, 2031])
@pytest.mark.parametrize(
    ("day", "hour", "minute", "failed"),
    [((12, 31), 9, 35, 0), ((1, 1), 16, 5, 0), ((1, 2), 9, 44, 0), ((1, 2), 9, 45, 1)],
)
def test_t390_the_gas_file_of_a_new_year_has_until_its_first_own_price(
    tmp_path: Path, year: int, day: tuple[int, int], hour: int, minute: int, failed: int
) -> None:
    today = date(year - 1 if day[0] == 12 else year, *day)
    asked = max(today, date(year, 1, 1))
    report = load_gas(tmp_path, asked, ls.madrid(today, hour, minute), files(year, GONE))
    assert len(report.failures) == failed
    if failed:
        assert f"MIBGAS has no csv file for {year} (HTTP 404)" in report.failures[0]
    else:
        assert report.missing == [f"MIBGAS {year}"]


# T-390
@pytest.mark.parametrize(
    ("new", "closed", "message"),
    [
        (Response(503, b""), None, "HTTP 503"),
        (PAGE, None, "MIBGAS has no csv file for 2027"),
        (GONE, GONE, "MIBGAS has no xlsx file for 2026"),
    ],
    ids=["busy", "a page instead", "a closed year"],
)
def test_t390_any_other_problem_with_a_gas_file_is_a_failure(
    tmp_path: Path, new: Response, closed: Response | None, message: str
) -> None:
    now = ls.madrid(NEW_YEAR, 9, 35)
    report = load_gas(tmp_path, NEW_YEAR, now, files(2027, new, closed))
    assert len(report.failures) == 1
    assert message in report.failures[0]


# ---------------------------------------------------------------- T-391


def run(data_dir: Path, day: date, hour: int, out: datetime | None) -> tuple[dict[str, Any], Any]:
    """A run of the flow with the gas file of 2027 appearing at `out` (None: never)."""
    clock = ls.FakeClock(ls.madrid(day, hour, 35 if hour == 9 else 5))
    world = ls.World(clock, ls.Holds(gas_file_out={2027: out}))
    issues = ls.FakeIssues()
    return daily.run(ls.settings(data_dir, clock, world, issues=issues)), issues


def used(data_dir: Path, day: date) -> object:
    return (LiveStore(data_dir).choice(day) or {}).get("used")


# T-391
def test_t391_the_flow_goes_through_the_change_of_year(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)
    data_dir = tmp_path / "data"
    ls.build_world(data_dir, EVE - timedelta(days=2))
    out = ls.madrid(NEW_YEAR, 18)
    run(data_dir, EVE - timedelta(days=1), 16, out)  # the evening before: the models

    def calm(day: date, hour: int) -> None:
        record, issues = run(data_dir, day, hour, out)
        assert record["problems"] == {}, (day, hour)
        assert "failed" not in {s["outcome"] for s in record["steps"]}, (day, hour)
        assert not issues.issues, (day, hour)

    calm(EVE, 9)
    assert used(data_dir, NEW_YEAR) == "official"
    calm(EVE, 16)
    calm(NEW_YEAR, 9)
    assert used(data_dir, SECOND) == "official"
    calm(NEW_YEAR, 16)
    never = ls.copy_world(data_dir, tmp_path / "never")
    calm(SECOND, 9)
    assert used(data_dir, SECOND + timedelta(days=1)) == "official"

    # Nothing was lost on the way.
    store = RawStore(data_dir)
    gas = store.read(MIBGAS_GAS).filter(pl.col("last_price").is_not_null())
    for day in (EVE, NEW_YEAR, SECOND):
        prices = gas.filter(pl.col("delivery_day") == day)["last_price"].unique().to_list()
        assert prices == [ls.gas_price(day)], day
        for table in (OMIE_PRICES, ESIOS_VALUES):
            rows = store.read(table).filter(pl.col("delivery_day") == day)
            if table is ESIOS_VALUES:
                rows = rows.filter(pl.col("indicator") == PRICE)
            assert rows["delivery_start"].n_unique() == 96, (table.name, day)

    # If the file never comes, on 2 January the gas is really missing: it warns, and the
    # battery follows the safety plan, as on any day without gas (D-074, T-241).
    record, issues = run(never, SECOND, 9, None)
    assert {"download-mibgas", "plan-official"} <= record["problems"].keys()
    assert "download-mibgas" in issues.open_issues()
    assert used(never, SECOND + timedelta(days=1)) == "safety"


# ---------------------------------------------------------------- T-392


# T-392
def test_t392_the_tables_are_rebuilt_with_an_empty_answer_already_saved(tmp_path: Path) -> None:
    time = FakeTime()
    pacer = Pacer(0.5, time.sleep, time.clock)
    clock = Ticker(datetime(2026, 12, 31, 12, tzinfo=MADRID))
    price = FakeHttp(routes={"https://api.esios.ree.es/": lambda url: _esios(url)})
    clients = pipeline.Clients(
        omie=OmieClient(FakeHttp(routes={"https://www.omie.es/": fake_omie()}), pacer),
        esios=EsiosClient(price, "fake-token", sleep=time.sleep, pacer=pacer),
    )
    store = RawStore(tmp_path)
    assert pipeline.load(store, clients, EVE, EVE, ("omie", "esios"), now=clock).ok
    # What the morning of 31 December 2026 left in the state (E-108).
    store.landing.save(
        source="esios",
        request_key="600_20270101_20270101_geo3",
        year=2027,
        url="https://api.esios.ree.es/indicators/600",
        body=price_answer().body,
        file_format="json",
        downloaded_at=clock(),
        content_sha256=None,
    )

    def tables() -> dict[str, str]:
        return {
            p.relative_to(store.raw).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(store.raw.rglob("*.parquet"))
        }

    before = tables()
    assert len(before) >= 2
    for path in store.raw.rglob("*.parquet"):
        path.unlink()
    pipeline.rebuild(store)
    assert tables() == before


def _esios(url: str) -> Response:
    indicator = int(url.split("/indicators/")[1].split("?")[0])
    if indicator == PRICE:
        return price_answer(EVE)
    starts = quarter_starts(EVE)[::4]
    body = esios_json(indicator, [(s, 100.0, 8741) for s in starts])
    assert json.loads(body)["indicator"]["values"]
    return Response(200, body)
