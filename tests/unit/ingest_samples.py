"""Made-up files in the formats of OMIE, ESIOS, MIBGAS and ENTSO-E, and fake servers, for the
ingestion tests. Every value here is invented: no real data enters the repository (REE and
OMIE terms, test T-14). Written by hand from the formats seen in the data audit (step 0.2).
"""

import io
import json
import urllib.parse
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import polars as pl
import xlsxwriter

from electricity_battery.ingest import entsoe
from electricity_battery.ingest.sources import NetworkError, Response
from electricity_battery.ingest.timeutil import (
    MADRID,
    day_end_utc,
    day_start_utc,
    days,
    market_resolution_minutes,
)

IMPERVA_PAGE = (
    b"<html><head><META NAME='robots' CONTENT='noindex,nofollow'></head>"
    b"<body>Request unsuccessful. Incapsula incident ID: 0-000</body></html>"
)


def periods(day: date) -> int:
    """Periods of a market day, from the real length of the day in Madrid."""
    minutes = (day_end_utc(day) - day_start_utc(day)).total_seconds() / 60
    return int(minutes // market_resolution_minutes(day))


def made_up_price(day: date, period: int) -> float:
    return round(40 + (day.toordinal() % 17) + period * 0.25, 2)


def omie_file(day: date, prices: Sequence[tuple[float, float]] | None = None) -> bytes:
    """An OMIE marginalpdbc file: header, ``Y;M;D;period;PT;ES;`` lines, ``*``; CRLF."""
    if prices is None:
        prices = [
            (made_up_price(day, p) + 1, made_up_price(day, p)) for p in range(1, periods(day) + 1)
        ]
    lines = ["MARGINALPDBC;"]
    for period, (pt, es) in enumerate(prices, start=1):
        lines.append(f"{day.year};{day:%m};{day:%d};{period};{pt};{es};")
    lines.append("*")
    return ("\r\n".join(lines) + "\r\n").encode("latin-1")


def omie_archive(year: int) -> bytes:
    """OMIE's yearly zip: one version-1 daily file per day of the year."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for day in days(date(year, 1, 1), date(year, 12, 31)):
            archive.writestr(f"marginalpdbc_{day:%Y%m%d}.1", omie_file(day))
    return buffer.getvalue()


def esios_json(
    indicator: int,
    values: Sequence[tuple[datetime, float, int]],
    updated: str | None = "2026-12-04T14:47:17.000+01:00",
) -> bytes:
    """An ESIOS indicator answer: (UTC start, value, geo id) for each value."""
    body = {
        "indicator": {
            "name": f"made-up indicator {indicator}",
            "id": indicator,
            "values_updated_at": updated,
            "values": [
                {
                    "value": value,
                    "datetime": start.astimezone(MADRID).isoformat(),
                    "datetime_utc": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "tz_time": start.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                    "geo_id": geo,
                    "geo_name": {3: "España", 1: "Portugal"}.get(geo, "Other"),
                }
                for start, value, geo in values
            ],
        }
    }
    return json.dumps(body).encode()


def hourly_starts(day: date) -> list[datetime]:
    start, end = day_start_utc(day), day_end_utc(day)
    return [start + timedelta(hours=h) for h in range(int((end - start).total_seconds() // 3600))]


def quarter_starts(day: date) -> list[datetime]:
    start, end = day_start_utc(day), day_end_utc(day)
    return [
        start + timedelta(minutes=15 * q) for q in range(int((end - start).total_seconds() // 900))
    ]


MIBGAS_CSV_HEADER = (
    "Trading day;Product;Place of delivery;Area;First Day Delivery;Last Day Delivery;"
    '"MIBGAS Daily Price [EUR/MWh]";'
)


@dataclass(frozen=True)
class GasRow:
    trading_day: date
    product: str
    price: float | None


def gas_rows(year: int) -> list[GasRow]:
    """Made-up trading days of a year: the day-ahead product and another one."""
    rows = []
    for day in days(date(year, 1, 1), date(year, 1, 10)):
        price = None if day.day == 10 else round(20 + day.day * 0.5, 2)  # last one not priced
        rows.append(GasRow(day, "GDAES_D+1", price))
        rows.append(GasRow(day, "GWDES", 99.0))
    return rows


def mibgas_csv(rows: Sequence[GasRow], issued: str = "06/12/2026 - 09:33") -> bytes:
    lines = [f"Fecha Emisión :{issued};", MIBGAS_CSV_HEADER]
    for row in rows:
        delivery = row.trading_day + timedelta(days=1)
        price = "" if row.price is None else f"{row.price}"
        lines.append(
            f"{row.trading_day:%d/%m/%Y};{row.product};PVB;ES;{delivery:%d/%m/%Y};"
            f"{delivery:%d/%m/%Y};{price};"
        )
    return ("﻿" + "\r\n".join(lines) + "\r\n").encode("utf-8")


def mibgas_excel(
    rows: Sequence[GasRow],
    sheet: str = "Trading Data PVB&VTP",
    *,
    names_from_2023: bool = False,
    other_hubs: Sequence[str] = ("Trading Data LNG",),
) -> bytes:
    """A MIBGAS yearly workbook: a disclaimer sheet, the trading sheet and other hubs' sheets.

    From 2023 the price columns lost the word "Daily" (`names_from_2023`)."""
    daily = "" if names_from_2023 else "Daily "
    trading = pl.DataFrame(
        {
            "Trading day": [
                datetime(r.trading_day.year, r.trading_day.month, r.trading_day.day) for r in rows
            ],
            "Product": [r.product for r in rows],
            "Place of delivery": ["PVB"] * len(rows),
            "Area": ["ES"] * len(rows),
            "First Day Delivery": [
                datetime.combine(r.trading_day + timedelta(days=1), datetime.min.time())
                for r in rows
            ],
            "Last Day Delivery": [
                datetime.combine(r.trading_day + timedelta(days=1), datetime.min.time())
                for r in rows
            ],
            f"{daily}Reference Price\n[EUR/MWh]": [
                None if r.price is None else r.price + 1 for r in rows
            ],
            f"Last {daily}Price\n[EUR/MWh]": [r.price for r in rows],
            "Daily Volume Traded\n[MWh]": [1000.0] * len(rows),
        }
    )
    buffer = io.BytesIO()
    with xlsxwriter.Workbook(buffer) as workbook:
        pl.DataFrame({"note": ["Made-up workbook for tests."]}).write_excel(
            workbook, worksheet="Disclaimer"
        )
        trading.write_excel(workbook, worksheet=sheet)
        for other in other_hubs:  # same columns, other prices: must not be read
            trading.head(2).with_columns(pl.lit(999.0).alias(trading.columns[7])).write_excel(
                workbook, worksheet=other
            )
    return buffer.getvalue()


# ----------------------------------------------------------------------------- ENTSO-E

GL_NS = "urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0"
PUB_NS = "urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3"


def utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def made_up_fr(series: entsoe.Series, start: datetime) -> float:
    """A made-up French value, inside every rule's usual range."""
    hour = start.astimezone(MADRID).hour
    if series.query == "price":
        return 60.0 + hour
    if series.psr_type == "B16":
        return 3000.0 if 9 <= hour <= 18 else 0.0
    if series.query.startswith("load"):
        return 50000.0 + 100.0 * hour
    if series.query.startswith("capacity"):
        return 2000.0 if series.direction == "FR>ES" else 1500.0
    return 1000.0 + 10.0 * hour


def entsoe_ack(text: str = "No matching data found for Data item X and interval Y.") -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Acknowledgement_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-1:'
        'acknowledgementdocument:7:0"><mRID>0123456789abcdef0123456789abcdef</mRID>'
        "<createdDateTime>2026-12-06T09:00:00Z</createdDateTime>"
        f"<Reason><code>999</code><text>{text}</text></Reason>"
        "</Acknowledgement_MarketDocument>"
    ).encode()


def time_series_xml(
    request: entsoe.Request,
    series: entsoe.Series,
    periods_xml: str,
    number: int,
) -> str:
    query = request.query
    if query.document == "A44":
        head = (
            "<auction.type>A01</auction.type><businessType>A62</businessType>"
            f"<in_Domain.mRID>{entsoe.FRANCE}</in_Domain.mRID>"
            f"<out_Domain.mRID>{entsoe.FRANCE}</out_Domain.mRID>"
            "<contract_MarketAgreement.type>A01</contract_MarketAgreement.type>"
            "<currency_Unit.name>EUR</currency_Unit.name>"
            "<price_Measure_Unit.name>MWH</price_Measure_Unit.name>"
        )
    elif request.direction:
        out_domain, in_domain = entsoe.DIRECTIONS[request.direction]
        head = (
            f"<in_Domain.mRID>{in_domain}</in_Domain.mRID>"
            f"<out_Domain.mRID>{out_domain}</out_Domain.mRID>"
            "<contract_MarketAgreement.type>A01</contract_MarketAgreement.type>"
            "<quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>"
        )
    else:
        zone = "outBiddingZone" if query.name.startswith("load") else "inBiddingZone"
        head = (
            f"<{zone}_Domain.mRID>{entsoe.FRANCE}</{zone}_Domain.mRID>"
            "<quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>"
        )
    psr = (
        f"<MktPSRType><psrType>{series.psr_type}</psrType></MktPSRType>" if series.psr_type else ""
    )
    return (
        f"<TimeSeries><mRID>{number}</mRID>{head}<curveType>A01</curveType>{psr}"
        f"{periods_xml}</TimeSeries>"
    )


def period_xml(
    start: datetime, end: datetime, minutes: int, values: Sequence[float], tag: str
) -> str:
    points = "".join(
        f"<Point><position>{n}</position><{tag}>{v}</{tag}></Point>"
        for n, v in enumerate(values, start=1)
    )
    return (
        f"<Period><timeInterval><start>{utc_text(start)}</start><end>{utc_text(end)}</end>"
        f"</timeInterval><resolution>PT{minutes}M</resolution>{points}</Period>"
    )


def entsoe_document(document: str, body: str, created: str = "2026-12-06T09:00:00Z") -> bytes:
    root, ns = (
        ("Publication_MarketDocument", PUB_NS)
        if document in ("A44", "A31", "A61")
        else ("GL_MarketDocument", GL_NS)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<{root} xmlns="{ns}"><mRID>0123456789abcdef0123456789abcdef</mRID>'
        f"<revisionNumber>1</revisionNumber><type>{document}</type>"
        f"<createdDateTime>{created}</createdDateTime>{body}</{root}>"
    ).encode()


def entsoe_xml(
    request: entsoe.Request,
    day_list: Sequence[date],
    value: Callable[[entsoe.Series, datetime], float] = made_up_fr,
    created: str = "2026-12-06T09:00:00Z",
    until: datetime | None = None,
    minutes: int | None = None,
) -> bytes:
    """The answer to `request` for `day_list`: one time series per series (generation type),
    one Period per day, curve A01, hourly before 1 Oct 2025 and in quarter-hours from then
    on (or every `minutes`); with `until`, only the periods that end by then (realised
    values being published).
    No day: the acknowledgement "no matching data"."""
    tag = "price.amount" if request.query.document == "A44" else "quantity"
    chosen = [
        s
        for s in entsoe.SERIES
        if s.query == request.query.name
        and (not request.psr_type or s.psr_type == request.psr_type)
        and s.direction == request.direction
    ]
    parts = []
    for number, series in enumerate(chosen, start=1):
        periods_xml = ""
        for day in day_list:
            res = minutes or market_resolution_minutes(day)
            start = day_start_utc(day)
            end = day_end_utc(day)
            if until is not None:
                end = min(
                    end,
                    start
                    + timedelta(minutes=res)
                    * int(max(0.0, (until - start).total_seconds()) // (res * 60)),
                )
            count = int((end - start).total_seconds() // (res * 60))
            if count <= 0:
                continue
            step = timedelta(minutes=res)
            values = [value(series, start + step * n) for n in range(count)]
            periods_xml += period_xml(start, end, res, values, tag)
        if periods_xml:
            parts.append(time_series_xml(request, series, periods_xml, number))
    if not parts:
        return entsoe_ack()
    return entsoe_document(request.query.document, "".join(parts), created)


def entsoe_request_of(url: str) -> tuple[entsoe.Request, date, date]:
    """The request and the Madrid days a URL of the ENTSO-E client asks for."""
    params = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
    start = datetime.strptime(params["periodStart"], "%Y%m%d%H%M").replace(tzinfo=UTC)
    end = datetime.strptime(params["periodEnd"], "%Y%m%d%H%M").replace(tzinfo=UTC)
    for request in entsoe.requests():
        if all(params.get(k) == v for k, v in request.params().items()):
            first = start.astimezone(MADRID).date()
            last = (end - timedelta(minutes=1)).astimezone(MADRID).date()
            return request, first, last
    raise KeyError(f"no request matches {sorted(params)}")


def fake_entsoe() -> Callable[[str], Response]:
    """Answers every request for any range, every day published."""

    def answer(url: str) -> Response:
        request, first, last = entsoe_request_of(url)
        return Response(200, entsoe_xml(request, days(first, last)))

    return answer


# ----------------------------------------------------------------------- fake servers


@dataclass
class FakeHttp:
    """A fake network: `routes` maps a URL prefix to a function giving the answers."""

    routes: dict[str, Callable[[str], Response]] = field(default_factory=dict)
    calls: list[tuple[str, dict[str, str]]] = field(default_factory=list)

    def get(self, url: str, headers: dict[str, str]) -> Response:
        self.calls.append((url, dict(headers)))
        for prefix, answer in self.routes.items():
            if url.startswith(prefix):
                return answer(url)
        return Response(404, b"not found")


def queue(*answers: Response | Exception) -> Callable[[str], Response]:
    """Answers given one after the other (the last one repeats)."""
    remaining = list(answers)

    def answer(url: str) -> Response:
        item = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        if isinstance(item, Exception):
            raise item
        return item

    return answer


def fake_omie(versions: dict[date, Sequence[int]] | None = None) -> Callable[[str], Response]:
    """Every day exists as version 1, unless `versions` says otherwise."""

    def answer(url: str) -> Response:
        name = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["filename"][0]
        if name.endswith(".zip"):  # yearly archive, 2018 to 2022 (E-012)
            year = int(name[len("marginalpdbc_") : -len(".zip")])
            return Response(200, omie_archive(year))
        stem, version = name.rsplit(".", 1)
        day = datetime.strptime(stem.split("_")[1], "%Y%m%d").date()
        if int(version) not in (versions or {}).get(day, (1,)):
            return Response(404, b"")
        body = omie_file(day)
        if int(version) > 1:  # a corrected version: prices one euro lower
            body = omie_file(
                day,
                [
                    (made_up_price(day, p), made_up_price(day, p) - 1)
                    for p in range(1, periods(day) + 1)
                ],
            )
        return Response(200, body)

    return answer


def fake_esios() -> Callable[[str], Response]:
    """Answers any indicator for any range: hourly values, quarter-hours for the price
    from 1 Oct 2025, Spain (geo 3) for the price."""

    def answer(url: str) -> Response:
        parts = urllib.parse.urlsplit(url)
        indicator = int(parts.path.rsplit("/", 1)[1])
        query = urllib.parse.parse_qs(parts.query)
        start = datetime.fromisoformat(query["start_date"][0].replace("Z", "+00:00"))
        end = datetime.fromisoformat(query["end_date"][0].replace("Z", "+00:00"))
        first, last = start.astimezone(MADRID).date(), end.astimezone(MADRID).date()
        values = []
        for day in days(first, last):
            quarters = indicator == 600 and market_resolution_minutes(day) == 15
            for n, moment in enumerate(quarter_starts(day) if quarters else hourly_starts(day)):
                values.append(
                    (
                        moment.astimezone(UTC),
                        float(indicator % 100 + n),
                        3 if indicator == 600 else 8741,
                    )
                )
        return Response(200, esios_json(indicator, values))

    return answer


def fake_mibgas() -> Callable[[str], Response]:
    def answer(url: str) -> Response:
        name = urllib.parse.urlsplit(url).path.rsplit("/", 1)[1]
        year = int(name.split("_")[2].split(".")[0])
        if name.endswith(".csv"):
            return Response(200, mibgas_csv(gas_rows(year)))
        return Response(200, mibgas_excel(gas_rows(year)))

    return answer


def fake_internet() -> FakeHttp:
    return FakeHttp(
        routes={
            "https://www.omie.es/": fake_omie(),
            "https://api.esios.ree.es/": fake_esios(),
            "https://www.mibgas.es/": fake_mibgas(),
            "https://web-api.tp.entsoe.eu/": fake_entsoe(),
        }
    )


@dataclass
class FakeTime:
    """A clock that only moves when someone sleeps: tests never wait."""

    now: float = 1000.0
    slept: list[float] = field(default_factory=list)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


class Ticker:
    """Download times one second apart, so every landing file has its own name."""

    def __init__(self, start: datetime = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)) -> None:
        self.current = start

    def __call__(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def timeout() -> NetworkError:
    return NetworkError("no answer from api.esios.ree.es: timed out")
