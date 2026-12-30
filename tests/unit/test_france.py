"""The French series from ENTSO-E (D-076, D-077): the client (T-257), the token (T-258), the
reader (T-259, T-260), the raw table (T-261), the knowledge hours (T-263), no leakage
(T-264), the demand forecast known only from the project's download (T-265) and the capacity of the
border when the offered one is late (T-266). Made-up answers written by hand in ENTSO-E's
format (`ingest_samples`), never real data (T-14); no test waits or goes online."""

import gzip
import html
import logging
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from electricity_battery.clean.calendar import SERIES
from electricity_battery.clean.query import PLANS, as_of, border_capacity, inputs
from electricity_battery.clean.table import CLEAN_SCHEMA, build_table
from electricity_battery.ingest import entsoe, pipeline
from electricity_battery.ingest.readers import ENTSOE_SCHEMA, ReaderError, read_entsoe
from electricity_battery.ingest.sources import (
    EntsoeClient,
    NetworkError,
    Pacer,
    Response,
    SourceError,
)
from electricity_battery.ingest.tables import ENTSOE_VALUES, RawStore
from tests.unit.clean_samples import ALL_DAYS, raw, table
from tests.unit.ingest_samples import (
    FakeHttp,
    FakeTime,
    Ticker,
    entsoe_ack,
    entsoe_document,
    entsoe_request_of,
    entsoe_xml,
    fake_entsoe,
    queue,
)
from tests.unit.quality_samples import entsoe_rows

MADRID = ZoneInfo("Europe/Madrid")
TOKEN = "planted-entsoe-token-0123456789abcdef"
API = "https://web-api.tp.entsoe.eu/"
PRICE = entsoe.Request(entsoe.QUERIES["price"])
LOAD = entsoe.Request(entsoe.QUERIES["load_forecast"])
WIND_SOLAR = entsoe.Request(entsoe.QUERIES["wind_solar_forecast"])
OFFERED = entsoe.Request(entsoe.QUERIES["capacity_offered"], direction="FR>ES")
NUCLEAR = entsoe.Request(entsoe.QUERIES["generation_actual"], psr_type="B14")
DAY = date(2026, 12, 5)
GOOD = Response(200, entsoe_xml(PRICE, [DAY]))


def client(http: FakeHttp, time: FakeTime | None = None, token: str = TOKEN) -> EntsoeClient:
    time = time or FakeTime()
    return EntsoeClient(http, token, sleep=time.sleep, pacer=Pacer(1.0, time.sleep, time.clock))


def params(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=MADRID)


# ---------------------------------------------------------------- T-257: the client


# T-257
@pytest.mark.parametrize(
    ("day", "start", "end"),
    [
        (date(2026, 7, 1), "202606302200", "202607012200"),  # summer: UTC + 2
        (date(2026, 12, 5), "202612042300", "202612052300"),  # winter: UTC + 1
        (date(2026, 3, 29), "202603282300", "202603292200"),  # 23 hours
        (date(2026, 10, 25), "202610242200", "202610252300"),  # 25 hours
    ],
)
def test_t257_entsoe_asks_for_madrid_days_in_utc(day: date, start: str, end: str) -> None:
    http = FakeHttp(routes={API: queue(GOOD)})
    download = client(http).fetch(OFFERED, day, day)
    assert download is not None
    sent = params(http.calls[0][0])
    assert (sent["periodStart"], sent["periodEnd"]) == (start, end)
    assert (sent["documentType"], sent["out_Domain"], sent["in_Domain"]) == (
        "A31",
        entsoe.FRANCE,
        entsoe.SPAIN,
    )
    assert download.request_key == f"capacity_offered_FR-ES_{day:%Y%m%d}_{day:%Y%m%d}"


# T-257
def test_t257_entsoe_is_asked_a_year_at_most(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at most a year"):
        client(FakeHttp()).fetch(PRICE, date(2025, 1, 1), date(2026, 1, 2))
    http = FakeHttp(routes={API: fake_entsoe()})
    report = pipeline.load(
        RawStore(tmp_path),
        pipeline.Clients(entsoe=client(http)),
        date(2024, 12, 30),
        date(2025, 1, 2),
        ("entsoe:price",),
        now=Ticker(),
    )
    assert report.ok, report
    asked = [(params(u)["periodStart"], params(u)["periodEnd"]) for u, _ in http.calls]
    assert asked == [("202412292300", "202412312300"), ("202412312300", "202501022300")]


# T-257
def test_t257_entsoe_retries_busy_servers_and_cuts(caplog: pytest.LogCaptureFixture) -> None:
    cut = NetworkError("no answer from web-api.tp.entsoe.eu: timed out")
    http = FakeHttp(routes={API: queue(Response(429, b""), Response(599, b""), cut, GOOD)})
    time = FakeTime()
    download = client(http, time).fetch(PRICE, DAY, DAY)
    assert download is not None
    assert download.body == GOOD.body
    assert len(http.calls) == 4
    assert [s for s in time.slept if s >= 30] == [30.0, 60.0, 90.0]
    assert "HTTP 599" in caplog.text
    assert "timed out" in caplog.text


# T-257
def test_t257_entsoe_fails_clearly_after_the_last_attempt() -> None:
    http = FakeHttp(routes={API: queue(Response(503, b"Service unavailable"))})
    with pytest.raises(SourceError, match=r"ENTSO-E price_20261205_20261205: .*HTTP 503"):
        client(http).fetch(PRICE, DAY, DAY)
    assert len(http.calls) == 4


# T-257
def test_t257_no_data_is_not_an_error_but_a_refusal_is(tmp_path: Path) -> None:
    http = FakeHttp(routes={API: queue(Response(200, entsoe_ack()))})
    assert client(http).fetch(PRICE, DAY, DAY) is None
    assert len(http.calls) == 1
    report = pipeline.load(
        RawStore(tmp_path), pipeline.Clients(entsoe=client(http)), DAY, DAY, ("entsoe:price",)
    )
    assert report.missing == ["ENTSOE price 2026-12-05 to 2026-12-05"]
    assert report.failures == []
    # A request the platform refuses is an error at once: asking again would not help.
    refused = entsoe_ack("Invalid parameter value for in_Domain")
    http = FakeHttp(routes={API: queue(Response(400, refused))})
    with pytest.raises(SourceError, match="Invalid parameter value"):
        client(http).fetch(PRICE, DAY, DAY)
    assert len(http.calls) == 1


# ---------------------------------------------------------------- T-258: the token


def every_text(folder: Path) -> str:
    """Every file under `folder`, decompressed when it is gzip, as text."""
    texts = []
    for path in folder.rglob("*"):
        if path.is_file():
            body = path.read_bytes()
            if path.suffix == ".gz":
                body = gzip.decompress(body)
            texts.append(body.decode("latin-1"))
    return "\n".join(texts)


# T-258
def test_t258_the_entsoe_token_never_leaves_the_request(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    good = fake_entsoe()

    def answer(url: str) -> Response:
        if "documentType=A44" in url:  # a refusal that echoes the request, token included
            return Response(400, entsoe_ack(f"Invalid request {html.escape(url)}"))
        return good(url)

    http = FakeHttp(routes={API: answer})
    store = RawStore(tmp_path / "data")
    entsoe_client = client(http)
    with caplog.at_level(logging.DEBUG):
        report = pipeline.load(
            store, pipeline.Clients(entsoe=entsoe_client), DAY, DAY, ("entsoe",), now=Ticker()
        )
    assert all(TOKEN in url for url, _ in http.calls)  # the token is used...
    assert report.downloads == len(entsoe.requests()) - 1
    assert len(report.failures) == 1
    # ...and is nowhere else: not in the landing cards (their URL), the files, the tables,
    # the logs, the failure message or the client's repr.
    assert TOKEN not in every_text(tmp_path)
    assert TOKEN not in caplog.text
    assert TOKEN not in " ".join(report.failures)
    assert "***" in report.failures[0]
    assert TOKEN not in repr(entsoe_client)
    cards = list(store.landing.records("entsoe"))
    assert cards
    assert all("securityToken" not in c.url for c in cards)


# ---------------------------------------------------------------- T-259: the reader


def period(start: str, end: str, resolution: str, points: list[tuple[int, float]]) -> str:
    body = "".join(
        f"<Point><position>{p}</position><quantity>{v}</quantity></Point>" for p, v in points
    )
    return (
        f"<Period><timeInterval><start>{start}</start><end>{end}</end></timeInterval>"
        f"<resolution>{resolution}</resolution>{body}</Period>"
    )


def series(
    periods: str,
    *,
    curve: str = "A03",
    head: str = "<outBiddingZone_Domain.mRID>10YFR-RTE------C</outBiddingZone_Domain.mRID>",
    psr: str = "",
    unit: str = "MAW",
) -> str:
    holder = f"<MktPSRType><psrType>{psr}</psrType></MktPSRType>" if psr else ""
    return (
        f"<TimeSeries><mRID>1</mRID>{head}<quantity_Measure_Unit.name>{unit}"
        f"</quantity_Measure_Unit.name><curveType>{curve}</curveType>{holder}{periods}"
        "</TimeSeries>"
    )


# T-259
def test_t259_a03_points_hold_until_the_next_point_or_the_end_of_their_period() -> None:
    first = period("2026-12-04T23:00Z", "2026-12-05T00:00Z", "PT15M", [(1, 10.0), (3, 30.0)])
    second = period("2026-12-05T00:00Z", "2026-12-05T01:00Z", "PT15M", [(1, 50.0), (2, 60.0)])
    body = entsoe_document("A65", series(first + second))
    rows = read_entsoe(body, "load.xml", LOAD)
    assert rows["value"].to_list() == [10.0, 10.0, 30.0, 30.0, 50.0, 60.0, 60.0, 60.0]
    assert rows["delivery_start"][0] == datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    assert rows["delivery_day"].unique().to_list() == [DAY]
    assert rows.schema == ENTSOE_SCHEMA


# T-259
def test_t259_one_point_fills_the_whole_day() -> None:
    head = (
        "<in_Domain.mRID>10YES-REE------0</in_Domain.mRID>"
        "<out_Domain.mRID>10YFR-RTE------C</out_Domain.mRID>"
        "<contract_MarketAgreement.type>A01</contract_MarketAgreement.type>"
    )
    day = period("2026-12-04T23:00Z", "2026-12-05T23:00Z", "PT15M", [(1, 2300.0)])
    rows = read_entsoe(entsoe_document("A31", series(day, head=head)), "a31.xml", OFFERED)
    assert rows.height == 96
    assert set(rows["value"]) == {2300.0}
    assert set(rows["direction"]) == {"FR>ES"}


# T-259
def test_t259_curve_a01_hourly_and_quarter_hour_periods() -> None:
    hours = period(
        "2025-09-29T22:00Z", "2025-09-30T22:00Z", "PT60M", [(n, n) for n in range(1, 25)]
    )
    quarters = period(
        "2025-09-30T22:00Z", "2025-10-01T22:00Z", "PT15M", [(n, n) for n in range(1, 97)]
    )
    rows = read_entsoe(entsoe_document("A65", series(hours + quarters, curve="A01")), "x", LOAD)
    counts = dict(rows.group_by("delivery_day").agg(pl.col("resolution_min").first()).iter_rows())
    assert counts == {date(2025, 9, 30): 60, date(2025, 10, 1): 15}
    assert rows.height == 24 + 96


# T-259
@pytest.mark.parametrize(
    ("day", "minutes", "count"),
    [
        (date(2026, 3, 29), 15, 92),
        (date(2026, 10, 25), 15, 100),
        (date(2024, 3, 31), 60, 23),
        (date(2024, 10, 27), 60, 25),
    ],
)
def test_t259_clock_change_days(day: date, minutes: int, count: int) -> None:
    rows = read_entsoe(entsoe_xml(LOAD, [day], minutes=minutes), "x", LOAD)
    assert rows.height == count
    assert rows["delivery_day"].unique().to_list() == [day]
    midnight = datetime(day.year, day.month, day.day, tzinfo=MADRID).astimezone(UTC)
    assert rows["delivery_start"].min() == midnight


# T-259
def test_t259_only_the_day_ahead_contract_and_production_are_kept() -> None:
    price = entsoe_xml(PRICE, [DAY]).decode()
    intraday = price.split("<TimeSeries>", 1)[1].split("</TimeSeries>", 1)[0]
    intraday = intraday.replace(
        "<contract_MarketAgreement.type>A01<", "<contract_MarketAgreement.type>A07<"
    ).replace("<price.amount>", "<price.amount>9")
    both = price.replace("</TimeSeries>", f"</TimeSeries><TimeSeries>{intraday}</TimeSeries>", 1)
    rows = read_entsoe(both.encode(), "a44.xml", PRICE)
    assert rows.height == 96
    assert max(rows["value"].to_list()) < 900  # none of the A07 prices
    # Generation: the pumping that consumes (outBiddingZone) and types not used are left out.
    produced = entsoe_xml(WIND_SOLAR, [DAY]).decode()
    pumping = series(
        period("2026-12-04T23:00Z", "2026-12-05T23:00Z", "PT15M", [(1, 999.0)]), psr="B16"
    )
    other = series(
        period("2026-12-04T23:00Z", "2026-12-05T23:00Z", "PT15M", [(1, 999.0)]),
        head="<inBiddingZone_Domain.mRID>10YFR-RTE------C</inBiddingZone_Domain.mRID>",
        psr="B05",
    )
    body = produced.replace("</GL_MarketDocument>", f"{pumping}{other}</GL_MarketDocument>")
    rows = read_entsoe(body.encode(), "a69.xml", WIND_SOLAR)
    assert sorted(rows["psr_type"].unique()) == ["B16", "B18", "B19"]
    assert 999.0 not in rows["value"].to_list()
    assert rows.height == 3 * 96


# ---------------------------------------------------------------- T-260: bad files

ONE_DAY = ("2026-12-04T23:00Z", "2026-12-05T23:00Z")


def broken(points: list[tuple[int, float]] | str, resolution: str = "PT15M") -> bytes:
    if isinstance(points, str):
        body = series(points)
    else:
        body = series(period(*ONE_DAY, resolution, points))
    return entsoe_document("A65", body)


# T-260
@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (b"", "empty"),
        (b"<html><body>Service unavailable</body></html>", "HTML page"),
        (b"<root><child/></root>", "expected A65"),
        (entsoe_document("A44", series(period(*ONE_DAY, "PT15M", [(1, 1.0)]))), "expected A65"),
        (entsoe_ack("Too many requests"), "acknowledgement"),
        (b"<GL_MarketDocument", "not XML"),
        (broken([(1, 1.0)]).replace(b">1.0<", b">abc<"), "not numeric"),
        (broken([(0, 1.0)]), "position 0 is outside"),
        (broken([(97, 1.0)]), "position 97 is outside"),
        (broken([(1, 1.0), (1, 2.0)]), "appears twice"),
        (broken([(1, 1.0)], resolution="PT7M"), "unknown resolution"),
        (
            broken(
                period(*ONE_DAY, "PT15M", [(1, 1.0)])
                + period("2026-12-05T10:00Z", "2026-12-05T11:00Z", "PT15M", [(1, 2.0)])
            ),
            "periods overlap",
        ),
        (broken([(1, 1.0)]).replace(b">MAW<", b">KWH<"), "values in KWH"),
    ],
)
def test_t260_a_bad_file_fails_naming_the_file(body: bytes, problem: str) -> None:
    with pytest.raises(ReaderError, match=problem) as error:
        read_entsoe(body, "load_forecast_20261205_20261205", LOAD)
    assert str(error.value).startswith("load_forecast_20261205_20261205: ")


# ---------------------------------------------------------------- T-261: the raw table


# T-261
def test_t261_the_raw_table_rebuilds_loads_once_and_keeps_revisions(tmp_path: Path) -> None:
    store = RawStore(tmp_path / "data")
    revised = {"done": False}
    good = fake_entsoe()

    def answer(url: str) -> Response:
        request, first, _last = entsoe_request_of(url)
        if revised["done"] and request.query.name == "load_forecast":
            return Response(200, entsoe_xml(request, [first], lambda s, t: 70000.0))
        return good(url)

    http = FakeHttp(routes={API: answer})
    clients = pipeline.Clients(entsoe=client(http))
    clock = Ticker()
    first = pipeline.load(store, clients, DAY, DAY, ("entsoe",), now=clock)
    assert first.ok, first
    loaded = store.read(ENTSOE_VALUES)
    assert loaded.schema == ENTSOE_VALUES.schema
    assert loaded.height == len(entsoe.SERIES) * 96
    # Loading the same day again adds nothing; the daily flow does not even land it.
    again = pipeline.load(store, clients, DAY, DAY, ("entsoe",), now=clock, skip_unchanged=True)
    assert (again.new_rows, again.downloads, again.unchanged) == (0, 0, len(entsoe.requests()))
    assert store.read(ENTSOE_VALUES).equals(loaded)
    # A revision keeps both versions, each with its own download time.
    revised["done"] = True
    pipeline.load(store, clients, DAY, DAY, ("entsoe:load_forecast",), now=clock)
    versions = store.read(ENTSOE_VALUES).filter(pl.col("query") == "load_forecast")
    assert versions.height == 2 * 96
    assert versions["downloaded_at"].n_unique() == 2
    # The table comes back byte for byte from the landing files alone (as T-49).
    before = store.read(ENTSOE_VALUES).sort(ENTSOE_VALUES.identity)
    pipeline.rebuild(store)
    assert store.read(ENTSOE_VALUES).sort(ENTSOE_VALUES.identity).equals(before)


# ---------------------------------------------------------------- T-263: knowledge hours


# T-263
@pytest.mark.parametrize(
    ("name", "day", "expected"),
    [
        ("fr_price", date(2026, 12, 17), datetime(2026, 12, 16, 17, 0, tzinfo=UTC)),
        ("fr_price", date(2026, 7, 1), datetime(2026, 6, 30, 16, 0, tzinfo=UTC)),
        ("fr_price", date(2026, 3, 29), datetime(2026, 3, 28, 17, 0, tzinfo=UTC)),  # eve CET
        ("fr_price", date(2026, 3, 30), datetime(2026, 3, 29, 16, 0, tzinfo=UTC)),  # eve CEST
        ("capacity_forecast_fr_es", date(2026, 12, 17), datetime(2026, 12, 16, 7, 0, tzinfo=UTC)),
        ("capacity_offered_es_fr", date(2026, 12, 17), datetime(2026, 12, 16, 10, 0, tzinfo=UTC)),
        ("fr_solar_forecast", date(2026, 7, 1), datetime(2026, 6, 30, 16, 30, tzinfo=UTC)),
        ("fr_generation_forecast", date(2026, 12, 17), datetime(2026, 12, 16, 17, 30, tzinfo=UTC)),
    ],
)
def test_t263_french_series_take_their_calendar_hour(
    name: str, day: date, expected: datetime
) -> None:
    assert SERIES[name].known_at(day) == expected
    tab = fr_table(entsoe_rows(day))
    first = tab.filter((pl.col("series") == name) & (pl.col("revision") == 0))
    assert set(first["known_at"]) == {expected}


def fr_table(entsoe_raw: pl.DataFrame | None) -> pl.DataFrame:
    """The clean table of French rows alone."""
    data = raw([DAY])
    return build_table(
        data.omie_raw.clear(), data.esios_raw.clear(), data.gas_raw.clear(), entsoe_raw
    )


# T-263
@pytest.mark.parametrize("day", [date(2025, 6, 1), date(2026, 12, 5)])  # hours, quarter-hours
def test_t263_realised_values_are_known_two_hours_after_their_last_quarter_starts(
    day: date,
) -> None:
    tab = fr_table(entsoe_rows(day))
    for name in ("fr_load_actual", "fr_nuclear_actual", "fr_wind_onshore_actual"):
        rows = tab.filter(pl.col("series") == name)
        assert rows.height > 0
        end = pl.col("delivery_start") + pl.duration(minutes=pl.col("resolution_min"))
        expected = rows.select(end - pl.duration(minutes=15) + pl.duration(hours=2)).to_series()
        assert rows["known_at"].equals(expected.alias("known_at"))
        if day == date(2026, 12, 5):  # a quarter-hour: two hours after it starts
            assert rows["known_at"][0] == rows["delivery_start"][0] + timedelta(hours=2)


# T-263
def test_t263_a_revision_counts_from_our_download_never_before_its_calendar_hour() -> None:
    hour = SERIES["fr_price"].known_at(DAY)
    first = (
        entsoe_rows(DAY)
        .filter(pl.col("query") == "price")
        .with_columns(downloaded_at=pl.lit(hour - timedelta(hours=5)))
    )
    early = first.with_columns(
        value=pl.col("value") + 1, downloaded_at=pl.lit(hour - timedelta(hours=3))
    )
    late = first.with_columns(
        value=pl.col("value") + 2, downloaded_at=pl.lit(hour + timedelta(hours=5))
    )
    tab = fr_table(pl.concat([first, early, late]))
    prices = tab.filter(pl.col("series") == "fr_price").sort("delivery_start", "revision")
    per_revision = dict(prices.group_by("revision").agg(pl.col("known_at").unique()).iter_rows())
    assert per_revision[0] == [hour]  # the first value: its calendar hour
    assert per_revision[1] == [hour]  # a revision downloaded before the hour: not earlier
    assert per_revision[2] == [hour + timedelta(hours=5)]


# ---------------------------------------------------------------- T-264: no leakage


# T-264
def test_t264_no_french_value_is_ever_seen_before_h_and_the_canary_never_appears() -> None:
    tab = table()
    french = tab.filter(pl.col("series").is_in([s.name for s in entsoe.SERIES]))
    assert french["series"].n_unique() == len(entsoe.SERIES)
    rng = random.Random(20261213)  # noqa: S311 (reproducible test hours, not secrets)
    times: list[datetime] = tab["known_at"].to_list()
    earliest, latest = min(times), max(times)
    span = int((latest - earliest).total_seconds())
    canary_value = -987654.321
    names = sorted(s.name for s in entsoe.SERIES)
    for _ in range(500):
        hour = earliest - timedelta(days=1) + timedelta(seconds=rng.randrange(span + 2 * 86400))
        seen = as_of(tab, hour)
        assert all(known <= hour for known in seen["known_at"].to_list())
        # A value planted one minute after H on a random period of every French series.
        canaries = []
        for name in names:
            rows = french.filter(pl.col("series") == name)
            row = rows.row(rng.randrange(rows.height), named=True)
            canaries.append(
                {**row, "value": canary_value, "known_at": hour + timedelta(minutes=1)}
                | {"revision": 99}
            )
        planted = pl.concat([tab, pl.DataFrame(canaries, schema=CLEAN_SCHEMA)])
        assert canary_value not in as_of(planted, hour)["value"].to_list()
        later = as_of(planted, hour + timedelta(minutes=1))
        assert later.filter(pl.col("value") == canary_value).height == len(names)


# T-264
@pytest.mark.parametrize("plan", sorted(PLANS))
def test_t264_the_french_price_of_tomorrow_is_never_an_input(plan: str) -> None:
    tab = table()
    for day in ALL_DAYS:
        seen = inputs(tab, day, plan)
        prices = seen.known.filter(pl.col("series") == "fr_price")
        assert prices.filter(pl.col("delivery_day") > day).is_empty(), day
        assert prices.filter(pl.col("delivery_day") == day).height > 0, day  # today's is


# ---------------------------------------------------------------- T-265: D-077


def load_forecast(day: date, downloaded: datetime, shift: float = 0.0) -> pl.DataFrame:
    rows = entsoe_rows(day).filter(pl.col("query") == "load_forecast")
    return rows.with_columns(
        value=pl.col("value") + shift, downloaded_at=pl.lit(downloaded).dt.convert_time_zone("UTC")
    )


# T-265
def test_t265_history_downloaded_today_was_never_known_in_the_past() -> None:
    data = raw()
    today = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
    history = pl.concat([load_forecast(d, today) for d in ALL_DAYS])
    tab = build_table(data.omie_raw, data.esios_raw, data.gas_raw, history)
    rows = tab.filter(pl.col("series") == "fr_load_forecast")
    assert rows.height == history.height
    assert set(rows["known_at"]) == {today}
    for day in ALL_DAYS:
        for plan in PLANS:
            known = inputs(tab, day, plan).known
            assert known.filter(pl.col("series") == "fr_load_forecast").is_empty()


# T-265
def test_t265_the_morning_download_is_seen_at_11_and_the_1100_revision_is_not() -> None:
    day, tomorrow = date(2026, 3, 30), date(2026, 3, 31)
    early = load_forecast(tomorrow, at(day, 9, 35))
    revised = load_forecast(tomorrow, at(day, 11, 5), shift=500.0)
    tab = fr_table(pl.concat([early, revised]))
    for plan in PLANS:
        known = as_of(tab, inputs(tab, day, plan).at, ["fr_load_forecast"])
        assert set(known["value"]) == set(early["value"]), plan
    after = as_of(tab, at(day, 11, 5), ["fr_load_forecast"])
    assert set(after["value"]) == set(revised["value"])
    # Downloaded at 10:05, it is not there for the 10:00 plan, and it is for the 11:00 one.
    tab = fr_table(load_forecast(tomorrow, at(day, 10, 5)))
    assert as_of(tab, inputs(tab, day, "fallback").at, ["fr_load_forecast"]).is_empty()
    assert as_of(tab, inputs(tab, day, "official").at, ["fr_load_forecast"]).height == 96


# ---------------------------------------------------------------- T-266: late capacity


# T-266
def test_t266_without_the_offered_capacity_the_forecast_one_is_used_until_it_comes() -> None:
    day, tomorrow = date(2026, 3, 30), date(2026, 3, 31)
    eleven = at(day, 11)
    rows = entsoe_rows(tomorrow)
    offered = pl.col("query") == "capacity_offered"
    late = rows.filter(offered).with_columns(downloaded_at=pl.lit(at(day, 11, 40)))
    on_time = rows.filter(~offered).with_columns(downloaded_at=pl.lit(at(day, 9, 35)))
    # At 11:30 the offered capacity is still missing: the forecast one, with a warning.
    tab = fr_table(on_time)
    seen = border_capacity(tab, tomorrow, eleven)
    assert seen.source == "forecast"
    assert seen.values.height == 96
    assert set(seen.values["fr_es"]) == {2600.0}  # the forecast capacity of the samples
    assert "the forecast capacity is used" in seen.message
    # When it comes, the offered capacity is used again.
    tab = fr_table(pl.concat([on_time, late]))
    seen = border_capacity(tab, tomorrow, at(day, 11, 40))
    assert (seen.source, seen.message) == ("offered", "")
    assert set(seen.values["fr_es"]) == {2500.0}
    assert set(seen.values["es_fr"]) == {1500.0}
    # Neither known: no capacity, said plainly.
    nothing = border_capacity(fr_table(None), tomorrow, eleven)
    assert nothing.source is None
    assert nothing.values.is_empty()
