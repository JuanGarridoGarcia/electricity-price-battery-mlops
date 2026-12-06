"""Source clients: ESIOS retries and the token (T-10), OMIE versions, missing days and
spacing (T-56). A fake network and a fake clock: no test waits or goes online."""

import itertools
from datetime import date
from pathlib import Path

import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import (
    EsiosClient,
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
