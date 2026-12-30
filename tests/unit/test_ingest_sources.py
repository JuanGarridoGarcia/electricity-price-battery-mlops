"""Source clients: ESIOS retries and the token (T-10), OMIE versions, missing days and
spacing (T-56), and the files asked for again when a server is busy or cut (E-105): OMIE
(T-361) and MIBGAS (T-362). A fake network and a fake clock: no test waits or goes online."""

import itertools
from datetime import date
from pathlib import Path

import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import (
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
    Response,
    SourceError,
)
from electricity_battery.ingest.tables import OMIE_PRICES, RawStore
from tests.unit.ingest_samples import (
    IMPERVA_PAGE,
    FakeHttp,
    FakeTime,
    Ticker,
    esios_json,
    fake_omie,
    hourly_starts,
    mibgas_csv,
    omie_file,
    queue,
    timeout,
)

TOKEN = "fake-token-for-tests-0123456789"
GOOD = Response(200, esios_json(1775, [(s, 1.0, 8741) for s in hourly_starts(date(2026, 12, 5))]))


def _esios(http: FakeHttp, time: FakeTime) -> EsiosClient:
    return EsiosClient(http, TOKEN, sleep=time.sleep, pacer=Pacer(2.0, time.sleep, time.clock))


# T-10
def test_esios_retries_after_anti_bot_pages_and_timeouts(caplog: pytest.LogCaptureFixture) -> None:
    http = FakeHttp(
        routes={"https://api.esios.ree.es/": queue(Response(403, IMPERVA_PAGE), timeout(), GOOD)}
    )
    time = FakeTime()

    download = _esios(http, time).indicator(1775, date(2026, 12, 5), date(2026, 12, 5))

    assert download.body == GOOD.body
    assert len(http.calls) == 3
    assert [s for s in time.slept if s >= 30] == [30.0, 60.0]  # growing waits
    assert "anti-bot page" in caplog.text
    assert "timed out" in caplog.text


def test_esios_fails_clearly_when_every_attempt_fails(caplog: pytest.LogCaptureFixture) -> None:
    http = FakeHttp(routes={"https://api.esios.ree.es/": queue(Response(200, IMPERVA_PAGE))})
    client = _esios(http, FakeTime())

    with pytest.raises(
        SourceError, match=r"ESIOS 1775_20261205_20261205: every attempt failed \(4\)"
    ) as raised:
        client.indicator(1775, date(2026, 12, 5), date(2026, 12, 5))

    assert len(http.calls) == 4
    for text in (str(raised.value), caplog.text, repr(client), *(url for url, _ in http.calls)):
        assert TOKEN not in text
    assert all(headers["x-api-key"] == TOKEN for _, headers in http.calls)
    with pytest.raises(SourceError, match="ESIOS_API_TOKEN is not set"):
        EsiosClient(http, "")


def test_esios_asks_for_madrid_days_in_utc_and_the_price_for_spain() -> None:
    http = FakeHttp(routes={"https://api.esios.ree.es/": queue(GOOD)})
    _esios(http, FakeTime()).indicator(600, date(2026, 12, 5), date(2026, 12, 5), geo_id=3)

    url = http.calls[0][0]
    assert "start_date=2026-12-04T23%3A00%3A00Z" in url
    assert "end_date=2026-12-05T22%3A59%3A59Z" in url
    assert "geo_ids%5B%5D=3" in url


# T-56
@pytest.mark.parametrize(
    ("versions", "expected", "requests"),
    [
        ((1,), [1], 2),  # .1 found, .2 missing: stop
        ((2,), [2], 3),  # only .2 exists (E-003)
        ((1, 2), [1, 2], 3),  # a corrected version beside the first
        ((), [], 5),  # none: every version tried
    ],
)
def test_omie_versions(versions: tuple[int, ...], expected: list[int], requests: int) -> None:
    day = date(2026, 12, 5)
    http = FakeHttp(routes={"https://www.omie.es/": fake_omie({day: versions})})
    time = FakeTime()

    found = OmieClient(http, Pacer(0.5, time.sleep, time.clock)).day(day)

    assert [int(d.request_key[-1]) for d in found] == expected
    assert len(http.calls) == requests


def test_omie_page_instead_of_a_file_counts_as_missing() -> None:
    http = FakeHttp(
        routes={"https://www.omie.es/": queue(Response(200, b"<html>no such file</html>"))}
    )
    assert OmieClient(http, Pacer(0.0)).day(date(2026, 12, 5)) == []


def test_omie_leaves_half_a_second_between_requests() -> None:
    http = FakeHttp(routes={"https://www.omie.es/": fake_omie()})
    time = FakeTime()
    client = OmieClient(http, Pacer(0.5, time.sleep, time.clock))
    moments = []
    original = http.get

    def timed(url: str, headers: dict[str, str]) -> Response:
        moments.append(time.now)
        return original(url, headers)

    http.get = timed  # type: ignore[method-assign]
    for day in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)):
        client.day(day)

    gaps = [b - a for a, b in itertools.pairwise(moments)]
    assert len(gaps) == 5
    assert min(gaps) >= 0.5


def test_a_missing_omie_day_is_reported_and_the_rest_load(tmp_path: Path) -> None:
    missing = date(2026, 12, 2)
    http = FakeHttp(routes={"https://www.omie.es/": fake_omie({missing: ()})})
    store = RawStore(tmp_path)
    clients = pipeline.Clients(omie=OmieClient(http, Pacer(0.0)))

    report = pipeline.load(
        store, clients, date(2026, 12, 1), date(2026, 12, 3), ("omie",), now=Ticker()
    )

    assert report.missing == ["OMIE 2026-12-02"]
    assert not report.ok
    loaded = set(store.read(OMIE_PRICES)["delivery_day"])
    assert loaded == {date(2026, 12, 1), date(2026, 12, 3)}


# ---------------------------------------------------------------- T-361, T-362 (E-105)

DAY = date(2026, 12, 27)
OMIE_FILE = Response(200, omie_file(DAY))
MISSING = Response(404, b"")


def busy() -> list[Response | Exception]:
    return [Response(503, b""), Response(429, b""), timeout()]


def _omie(*answers: Response | Exception) -> tuple[OmieClient, FakeHttp, FakeTime]:
    http = FakeHttp(routes={"https://www.omie.es/": queue(*answers)})
    time = FakeTime()
    return OmieClient(http, Pacer(0.5, time.sleep, time.clock)), http, time


def _mibgas(*answers: Response | Exception) -> tuple[MibgasClient, FakeHttp, FakeTime]:
    http = FakeHttp(routes={"https://www.mibgas.es/": queue(*answers)})
    time = FakeTime()
    return MibgasClient(http, Pacer(1.0, time.sleep, time.clock)), http, time


def _waits(time: FakeTime) -> list[float]:
    """The waits before asking again, without the pauses between requests."""
    return [s for s in time.slept if s >= 30]


# T-361
@pytest.mark.parametrize("problem", busy(), ids=["503", "429", "cut"])
def test_t361_omie_is_asked_again_and_no_version_is_lost(
    problem: Response | Exception, caplog: pytest.LogCaptureFixture
) -> None:
    # As on 30 December 2026: version 1 comes, version 2 fails once.
    client, http, time = _omie(OMIE_FILE, problem, OMIE_FILE, MISSING)

    found = client.day(DAY)

    assert [d.request_key[-1] for d in found] == ["1", "2"]
    assert [url[-1] for url, _ in http.calls] == ["1", "2", "2", "3"]
    assert _waits(time) == [30.0]
    assert "marginalpdbc_20261227.2 attempt 1 of 4 failed" in caplog.text


# T-361
def test_t361_an_omie_file_that_does_not_exist_is_not_asked_for_again() -> None:
    for answer in (MISSING, Response(200, b"<html>no such file</html>")):
        client, http, time = _omie(answer)
        assert client.day(DAY) == []
        assert len(http.calls) == client.MAX_VERSION
        assert _waits(time) == []


# T-361
def test_t361_omie_fails_naming_the_file_and_the_reason() -> None:
    client, http, time = _omie(OMIE_FILE, *busy(), Response(503, b""))
    with pytest.raises(
        SourceError, match=r"OMIE marginalpdbc_20261227\.2: every attempt failed \(4\).*HTTP 503"
    ):
        client.day(DAY)
    assert len(http.calls) == 5
    assert _waits(time) == [30.0, 60.0, 90.0]  # growing waits


# T-361
def test_t361_the_yearly_archive_is_asked_for_again_too() -> None:
    client, http, time = _omie(Response(503, b""), Response(200, b"PK made-up"))
    archive = client.year_archive(2022)
    assert archive is not None
    assert archive.body == b"PK made-up"
    assert len(http.calls) == 2
    assert _waits(time) == [30.0]


# T-362
@pytest.mark.parametrize("problem", busy(), ids=["503", "429", "cut"])
def test_t362_mibgas_is_asked_again(problem: Response | Exception) -> None:
    good = Response(200, mibgas_csv([]))
    client, http, time = _mibgas(problem, good)
    assert client.year(2026, closed=False).body == good.body
    assert len(http.calls) == 2
    assert _waits(time) == [30.0]


# T-362
def test_t362_a_gas_file_that_does_not_exist_is_not_asked_for_again() -> None:
    client, http, time = _mibgas(MISSING)  # the CSV of a year that has just begun
    with pytest.raises(SourceError, match=r"MIBGAS has no csv file for 2027 \(HTTP 404\)"):
        client.year(2027, closed=False)
    assert len(http.calls) == 1
    assert _waits(time) == []


# T-362
def test_t362_mibgas_fails_naming_the_file_and_the_reason() -> None:
    client, http, time = _mibgas(Response(503, b""), timeout())
    with pytest.raises(
        SourceError, match=r"MIBGAS csv of 2026: every attempt failed \(4\).*timed out"
    ):
        client.year(2026, closed=False)
    assert len(http.calls) == 4
    assert _waits(time) == [30.0, 60.0, 90.0]
