"""Readers: turn the bytes of one download into a table with fixed columns and types.

A reader normalises the format (separators, dates, time zones, units) and nothing else. If a
file does not look as expected it raises ReaderError naming the file; it never guesses or
fills in values (test T-47). Content checks (ranges, missing periods) belong to step 2.2.
"""

import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import UTC, date, datetime, timedelta
from typing import Any

import fastexcel
import polars as pl

from electricity_battery.ingest import entsoe
from electricity_battery.ingest.timeutil import (
    MADRID,
    QUARTER_HOUR_START,
    day_start_utc,
    market_resolution_minutes,
)

UTC_TIME = pl.Datetime("us", "UTC")

OMIE_SCHEMA = pl.Schema(
    {
        "delivery_day": pl.Date(),
        "delivery_start": UTC_TIME,
        "resolution_min": pl.Int16(),
        "period": pl.Int16(),
        "price_es": pl.Float64(),
        "price_pt": pl.Float64(),
        "file_version": pl.Int8(),
    }
)
ESIOS_SCHEMA = pl.Schema(
    {
        "indicator": pl.Int32(),
        "geo_id": pl.Int32(),
        "delivery_day": pl.Date(),
        "delivery_start": UTC_TIME,
        "resolution_min": pl.Int16(),
        "value": pl.Float64(),
        "values_updated_at": UTC_TIME,
    }
)
MIBGAS_SCHEMA = pl.Schema(
    {
        "trading_day": pl.Date(),
        "product": pl.String(),
        "delivery_day": pl.Date(),
        "last_price": pl.Float64(),
        "reference_price": pl.Float64(),
        "issued_at": UTC_TIME,
    }
)
ENTSOE_SCHEMA = pl.Schema(
    {
        "query": pl.String(),
        "psr_type": pl.String(),
        "direction": pl.String(),
        "delivery_day": pl.Date(),
        "delivery_start": UTC_TIME,
        "resolution_min": pl.Int16(),
        "value": pl.Float64(),
    }
)
# The product used by the project: gas delivered the next day at the Spanish virtual point.
MIBGAS_PRODUCT = "GDAES_D+1"
SPAIN_GEO_ID = 3


class ReaderError(ValueError):
    """A downloaded file does not have the expected format."""

    def __init__(self, name: str, problem: str) -> None:
        super().__init__(f"{name}: {problem}")


def looks_like_html(body: bytes) -> bool:
    """An HTML page instead of data: the Imperva anti-bot page or an error page (E-002)."""
    head = body[:2000].lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html")) or b"incapsula" in head


def _check_not_empty_or_html(body: bytes, name: str) -> None:
    if not body.strip():
        raise ReaderError(name, "the file is empty")
    if looks_like_html(body):
        raise ReaderError(name, "an HTML page arrived instead of data (anti-bot or error page)")


# ------------------------------------------------------------------------------- OMIE

_OMIE_NAME = re.compile(r"marginalpdbc_(\d{8})\.(\d)")


def read_omie(body: bytes, name: str) -> pl.DataFrame:
    """Read an OMIE ``marginalpdbc_YYYYMMDD.V`` file.

    Format: a first line ``MARGINALPDBC;``, then ``year;month;day;period;price PT;price ES;``
    per period, then a line ``*``; Windows line ends, Latin-1. Period ``p`` starts
    ``(p - 1)`` periods after midnight in Madrid, counted in real time, so clock-change days
    have 23 or 25 hours (92 or 100 quarter-hours) and every start is a distinct UTC time.
    """
    _check_not_empty_or_html(body, name)
    match = _OMIE_NAME.search(name)
    if match is None:
        raise ReaderError(name, "the name is not marginalpdbc_YYYYMMDD.V")
    day = datetime.strptime(match.group(1), "%Y%m%d").date()
    version = int(match.group(2))
    lines = [line.strip() for line in body.decode("latin-1").splitlines() if line.strip()]
    if not lines or not lines[0].startswith("MARGINALPDBC"):
        raise ReaderError(name, "the first line is not MARGINALPDBC")
    if lines[-1] != "*":
        raise ReaderError(name, "the last line is not '*' (file cut short?)")
    resolution = market_resolution_minutes(day)
    midnight = day_start_utc(day)
    rows: list[tuple[Any, ...]] = []
    for number, line in enumerate(lines[1:-1], start=2):
        parts = line.rstrip(";").split(";")
        if len(parts) != 6:
            raise ReaderError(name, f"line {number} has {len(parts)} fields, expected 6")
        try:
            year, month, dom, period = (int(p) for p in parts[:4])
            price_pt, price_es = float(parts[4]), float(parts[5])
        except ValueError as error:
            raise ReaderError(name, f"line {number} is not numeric: {line!r}") from error
        if date(year, month, dom) != day:
            raise ReaderError(name, f"line {number} is for {year}-{month}-{dom}, not {day}")
        start = midnight + timedelta(minutes=resolution * (period - 1))
        rows.append((day, start, resolution, period, price_es, price_pt, version))
    if not rows:
        raise ReaderError(name, "the file has no periods")
    return pl.DataFrame(rows, schema=OMIE_SCHEMA, orient="row")


def read_omie_zip(body: bytes, name: str) -> pl.DataFrame:
    """Read OMIE's yearly archive (2018 to 2022): every daily file inside, every version.

    OMIE publishes daily files only from 2023; earlier years come as one zip per year
    (E-012). A day can appear twice (4 July 2018 as .1 and .2): both are kept, and the
    highest version is chosen later (test T-02).
    """
    _check_not_empty_or_html(body, name)
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
        members = sorted(m for m in archive.namelist() if _OMIE_NAME.fullmatch(m))
        files = [(member, archive.read(member)) for member in members]
    except (zipfile.BadZipFile, OSError) as error:
        raise ReaderError(name, f"not a zip archive: {error}") from error
    if not files:
        raise ReaderError(name, "the archive holds no marginalpdbc files")
    return pl.concat([read_omie(content, f"{name}/{member}") for member, content in files])


# ------------------------------------------------------------------------------- ESIOS


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def read_esios(body: bytes, name: str) -> pl.DataFrame:
    """Read the JSON of one ESIOS indicator request.

    Uses ``datetime_utc`` of each value. Before 1 Oct 2025 the day-ahead market was hourly:
    if ESIOS returns those hours as four quarter-hours, the four must be identical and are
    kept as one hourly row; if they differ, the file is rejected (data audit, section 3).
    """
    _check_not_empty_or_html(body, name)
    try:
        indicator = json.loads(body)["indicator"]
        number = int(indicator["id"])
        values = indicator["values"]
        updated = indicator.get("values_updated_at")
        rows = [
            (number, int(v["geo_id"]), _utc(v["datetime_utc"]), float(v["value"])) for v in values
        ]
    except (ValueError, KeyError, TypeError) as error:
        raise ReaderError(name, f"not an ESIOS indicator response: {error!r}") from error
    frame = pl.DataFrame(
        rows,
        schema={
            "indicator": pl.Int32(),
            "geo_id": pl.Int32(),
            "delivery_start": UTC_TIME,
            "value": pl.Float64(),
        },
        orient="row",
    ).with_columns(
        delivery_day=pl.col("delivery_start").dt.convert_time_zone(str(MADRID)).dt.date(),
        values_updated_at=pl.lit(_utc(updated) if updated else None, dtype=UTC_TIME),
    )
    duplicated = frame.select(pl.struct("geo_id", "delivery_start").is_duplicated().any()).item()
    if duplicated:
        raise ReaderError(name, "the same period and geography appear twice")
    frame = frame.with_columns(
        quarter=pl.col("delivery_start").dt.minute() != 0,
        hour=pl.col("delivery_start").dt.truncate("1h"),
    ).with_columns(day_has_quarters=pl.col("quarter").any().over("geo_id", "delivery_day"))
    # Quarter-hours before the 15-minute market: an hourly price repeated four times.
    fake = (pl.col("delivery_day") < QUARTER_HOUR_START) & pl.col("day_has_quarters")
    repeated = frame.filter(fake)
    bad = (
        repeated.group_by("geo_id", "hour")
        .agg(n=pl.len(), distinct=pl.col("value").n_unique())
        .filter((pl.col("n") != 4) | (pl.col("distinct") != 1))
    )
    if bad.height:
        first = bad.sort("hour").row(0, named=True)["hour"]
        raise ReaderError(
            name,
            f"quarter-hours before {QUARTER_HOUR_START} that are not one hourly value "
            f"repeated four times (first: {first:%Y-%m-%d %H:%M} UTC)",
        )
    collapsed = repeated.filter(~pl.col("quarter")).with_columns(resolution_min=pl.lit(60))
    native = frame.filter(~fake).with_columns(
        resolution_min=pl.when(pl.col("day_has_quarters")).then(15).otherwise(60)
    )
    result = pl.concat([native, collapsed]).select(ESIOS_SCHEMA.names())
    return result.cast(ESIOS_SCHEMA).sort("geo_id", "delivery_start")


def keep_spain(frame: pl.DataFrame, name: str) -> pl.DataFrame:
    """The price indicator is requested for Spain only; anything else means a wrong request
    (test T-05), so it is an error, not a filter."""
    others = frame.filter(pl.col("geo_id") != SPAIN_GEO_ID)
    if others.height:
        geos = sorted(set(others["geo_id"].to_list()))
        raise ReaderError(name, f"values for geographies other than Spain ({SPAIN_GEO_ID}): {geos}")
    if frame.is_empty():
        raise ReaderError(name, "no values for Spain")
    return frame


# ------------------------------------------------------------------------------ MIBGAS

_ISSUED = re.compile(r"(\d{2}/\d{2}/\d{4}) - (\d{2}:\d{2})")
_PRICE_CSV = "MIBGAS Daily Price [EUR/MWh]"
# Each column and the names it has had: the prices lost the word "Daily" in 2023.
_EXCEL_COLUMNS = {
    "trading_day": ("Trading day",),
    "product": ("Product",),
    "delivery_day": ("First Day Delivery",),
    "last_price": ("Last Daily Price\n[EUR/MWh]", "Last Price\n[EUR/MWh]"),
    "reference_price": ("Daily Reference Price\n[EUR/MWh]", "Reference Price\n[EUR/MWh]"),
}


def _finish_mibgas(frame: pl.DataFrame) -> pl.DataFrame:
    """Keep the day-ahead product, one row per trading day, with the fixed schema."""
    frame = frame.filter(pl.col("product") == MIBGAS_PRODUCT).select(MIBGAS_SCHEMA.names())
    return frame.cast(MIBGAS_SCHEMA).sort("trading_day")


def read_mibgas_csv(body: bytes, name: str) -> pl.DataFrame:
    """Read a yearly MIBGAS CSV (2021 on).

    First line ``Fecha Emisión :DD/MM/YYYY - HH:MM;`` (Madrid time), then a header and one row
    per trading day and product; dates ``DD/MM/YYYY``; ``;`` separated. The price column is
    the closing price (equal to "Last Daily Price" of the Excel files, checked on 2021). A row
    without a price is kept with an empty price: the price of a day traded today only arrives
    in the evening (test T-09).
    """
    _check_not_empty_or_html(body, name)
    text = body.decode("utf-8-sig")
    first, _, rest = text.partition("\n")
    issued = _ISSUED.search(first)
    if not first.startswith("Fecha Emisi") or issued is None:
        raise ReaderError(name, "the first line is not 'Fecha Emisión :DD/MM/YYYY - HH:MM'")
    issued_at = (
        datetime.strptime(" ".join(issued.groups()), "%d/%m/%Y %H:%M")
        .replace(tzinfo=MADRID)
        .astimezone(UTC)
    )
    try:
        raw = pl.read_csv(io.StringIO(rest), separator=";", infer_schema=False)
    except pl.exceptions.PolarsError as error:
        raise ReaderError(name, f"not a ';' separated table: {error}") from error
    needed = ["Trading day", "Product", "First Day Delivery", _PRICE_CSV]
    missing = [c for c in needed if c not in raw.columns]
    if missing:
        raise ReaderError(name, f"missing columns {missing}")
    try:
        frame = raw.select(
            trading_day=pl.col("Trading day").str.to_date("%d/%m/%Y"),
            product=pl.col("Product"),
            delivery_day=pl.col("First Day Delivery").str.to_date("%d/%m/%Y"),
            last_price=pl.col(_PRICE_CSV).str.strip_chars().replace("", None).cast(pl.Float64),
            reference_price=pl.lit(None, pl.Float64),
            issued_at=pl.lit(issued_at, UTC_TIME),
        )
    except pl.exceptions.PolarsError as error:
        raise ReaderError(name, f"a date or a price cannot be read: {error}") from error
    return _finish_mibgas(frame)


# Names of the Spanish virtual point's sheet, newest first.
_EXCEL_SHEETS = ("Trading Data PVB&VTP", "Trading Data PVB", "Trading Data")


def read_mibgas_excel(body: bytes, name: str) -> pl.DataFrame:
    """Read a yearly MIBGAS Excel file (closed years, D-030).

    The Spanish virtual point's sheet changed name: "Trading Data" (2015 to 2017), "Trading
    Data PVB" (2018 to 2020), "Trading Data PVB&VTP" (from 2021); later workbooks add other
    hubs ("Trading Data PVB-TTF", "... TVB"), which are not read. Excel keeps the closing
    price ("Last Daily Price") and the weighted average ("Daily Reference Price"); both are
    kept. The Excel file has no issue time.
    """
    _check_not_empty_or_html(body, name)
    try:
        workbook = fastexcel.read_excel(body)
    except fastexcel.FastExcelError as error:
        raise ReaderError(name, f"not an Excel workbook: {error}") from error
    sheets = [s for s in _EXCEL_SHEETS if s in workbook.sheet_names]
    if not sheets:
        raise ReaderError(
            name, f"no sheet named {' or '.join(_EXCEL_SHEETS)}, found {workbook.sheet_names}"
        )
    raw = workbook.load_sheet_by_name(sheets[0]).to_polars()
    found = {
        target: next((n for n in names if n in raw.columns), None)
        for target, names in _EXCEL_COLUMNS.items()
    }
    missing = [" or ".join(_EXCEL_COLUMNS[t]) for t, source in found.items() if source is None]
    if missing:
        raise ReaderError(name, f"missing columns {missing}")
    try:
        frame = raw.select(
            [pl.col(str(source)).alias(target) for target, source in found.items()]
        ).with_columns(
            pl.col("trading_day", "delivery_day").cast(pl.Date),
            pl.col("last_price", "reference_price").cast(pl.Float64),
            issued_at=pl.lit(None, UTC_TIME),
        )
    except pl.exceptions.PolarsError as error:
        raise ReaderError(name, f"a date or a price cannot be read: {error}") from error
    return _finish_mibgas(frame)


# ----------------------------------------------------------------------------- ENTSO-E

_RESOLUTIONS = {"PT15M": 15, "PT30M": 30, "PT60M": 60}
_ROOTS = {"Publication_MarketDocument", "GL_MarketDocument"}


def _local(tag: str) -> str:
    """A tag without its namespace: ``{urn:...}Period`` -> ``Period``."""
    return tag.rsplit("}", 1)[-1]


def _child(node: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in node if _local(c.tag) == name), None)


def _text(node: ET.Element, name: str) -> str | None:
    found = _child(node, name)
    return found.text.strip() if found is not None and found.text else None


def _parse_xml(body: bytes) -> ET.Element | None:
    try:
        # The answers come from one official https address; Python's expat (2.4 and later)
        # refuses entity expansion bombs and ElementTree never fetches external entities.
        return ET.fromstring(body)  # noqa: S314
    except ET.ParseError:
        return None


def entsoe_acknowledgement(body: bytes) -> str | None:
    """The reason given by an ENTSO-E acknowledgement (the answer that carries no data or
    an error), or None if `body` is not one."""
    if b"Acknowledgement_MarketDocument" not in body[:1000]:
        return None
    root = _parse_xml(body)
    if root is None:
        return "an acknowledgement that cannot be read"
    reasons = [n for n in root.iter() if _local(n.tag) == "Reason"]
    texts = [_text(r, "text") or _text(r, "code") or "" for r in reasons]
    return "; ".join(t for t in texts if t) or "an acknowledgement without a reason"


_VOLATILE = re.compile(rb"<createdDateTime>[^<]*</createdDateTime>|<mRID>[0-9a-fA-F]{32}</mRID>")


def entsoe_fingerprint(body: bytes) -> str:
    """The SHA-256 of an answer without the parts that change on every answer (the time it
    was made and the document's random id): two answers with the same data share it."""
    return hashlib.sha256(_VOLATILE.sub(b"", body)).hexdigest()


def _utc_minute(text: str | None, name: str, what: str) -> datetime:
    if text is None:
        raise ReaderError(name, f"{what} is missing")
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise ReaderError(name, f"{what} is not a time: {text!r}") from error
    if moment.tzinfo is None:
        raise ReaderError(name, f"{what} has no time zone: {text!r}")
    return moment.astimezone(UTC)


def _period_rows(
    period: ET.Element, curve: str | None, value_tag: str, name: str
) -> list[tuple[datetime, int, float]]:
    """The values of one Period: (start, resolution in minutes, value) per slot.

    Curve A03 leaves out a point equal to the one before: each point holds until the next
    point or the end of the period (so one point can fill a whole day). Curve A01 gives
    every point; a slot without a point stays empty (the validation finds the gap)."""
    interval = _child(period, "timeInterval")
    if interval is None:
        raise ReaderError(name, "a Period has no timeInterval")
    start = _utc_minute(_text(interval, "start"), name, "a Period start")
    end = _utc_minute(_text(interval, "end"), name, "a Period end")
    resolution = _text(period, "resolution")
    if resolution not in _RESOLUTIONS:
        raise ReaderError(name, f"unknown resolution {resolution!r}")
    minutes = _RESOLUTIONS[resolution]
    span = (end - start).total_seconds() / 60
    if span <= 0 or span % minutes:
        raise ReaderError(name, f"a Period from {start} to {end} is not whole {resolution} slots")
    slots = int(span // minutes)
    points: dict[int, float] = {}
    for point in period:
        if not point.tag.endswith("Point"):
            continue
        fields = {_local(c.tag): (c.text or "").strip() for c in point}
        position_text, value_text = fields.get("position"), fields.get(value_tag)
        try:
            position = int(position_text or "")
            value = float(value_text or "")
        except ValueError as error:
            raise ReaderError(
                name,
                f"a point is not numeric: position {position_text!r}, {value_tag} {value_text!r}",
            ) from error
        if not 1 <= position <= slots:
            raise ReaderError(name, f"position {position} is outside its Period (1 to {slots})")
        if position in points:
            raise ReaderError(name, f"position {position} appears twice in a Period")
        points[position] = value
    if not points:
        raise ReaderError(name, "a Period has no points")
    step = timedelta(minutes=minutes)
    rows = []
    if curve == "A03":
        positions = sorted(points)
        if positions[0] != 1:
            raise ReaderError(name, "a curve A03 Period does not start at position 1")
        for here, after in zip(positions, [*positions[1:], slots + 1], strict=True):
            rows += [(start + step * (p - 1), minutes, points[here]) for p in range(here, after)]
    elif curve in ("A01", None):
        rows = [(start + step * (p - 1), minutes, v) for p, v in sorted(points.items())]
    else:
        raise ReaderError(name, f"unknown curve type {curve!r}")
    return rows


def read_entsoe(body: bytes, name: str, request: entsoe.Request) -> pl.DataFrame:
    """Read one ENTSO-E answer (XML) of `request`.

    Keeps only the time series the project uses: the day-ahead contract (A01; prices also
    come with the intraday auctions, A07), production (time series with an
    outBiddingZone_Domain are consumption, such as pumping) and the generation types of
    `entsoe.GENERATION_TYPES`. Two values for the same slot (overlapping periods) are an
    error: nothing is guessed.
    """
    _check_not_empty_or_html(body, name)
    if entsoe_acknowledgement(body) is not None:
        raise ReaderError(
            name, f"an acknowledgement instead of data: {entsoe_acknowledgement(body)}"
        )
    root = _parse_xml(body)
    if root is None:
        raise ReaderError(name, "not XML")
    query = request.query
    if _local(root.tag) not in _ROOTS or _text(root, "type") != query.document:
        raise ReaderError(
            name, f"a {_local(root.tag)} of type {_text(root, 'type')}, expected {query.document}"
        )
    value_tag = "price.amount" if query.document == "A44" else "quantity"
    rows: list[tuple[Any, ...]] = []
    for series in (c for c in root if _local(c.tag) == "TimeSeries"):
        contract = _text(series, "contract_MarketAgreement.type")
        if contract not in (None, "A01"):
            continue
        if query.production_only and _child(series, "outBiddingZone_Domain.mRID") is not None:
            continue
        psr = None
        holder = _child(series, "MktPSRType")
        if holder is not None:
            psr = _text(holder, "psrType")
        if query.by_type:
            if psr not in entsoe.GENERATION_TYPES:
                continue
            if request.psr_type and psr != request.psr_type:
                raise ReaderError(name, f"generation type {psr}, asked for {request.psr_type}")
        unit = (
            f"{_text(series, 'currency_Unit.name')}/{_text(series, 'price_Measure_Unit.name')}"
            if query.document == "A44"
            else _text(series, "quantity_Measure_Unit.name")
        )
        if unit != query.unit:
            raise ReaderError(name, f"values in {unit}, expected {query.unit}")
        curve = _text(series, "curveType")
        for period in (c for c in series if _local(c.tag) == "Period"):
            for start, minutes, value in _period_rows(period, curve, value_tag, name):
                rows.append(
                    (
                        query.name,
                        psr if query.by_type else entsoe.NONE,
                        request.direction,
                        start,
                        minutes,
                        value,
                    )
                )
    if not rows:
        raise ReaderError(name, "no time series the project uses")
    frame = pl.DataFrame(
        rows,
        schema={
            "query": pl.String(),
            "psr_type": pl.String(),
            "direction": pl.String(),
            "delivery_start": UTC_TIME,
            "resolution_min": pl.Int16(),
            "value": pl.Float64(),
        },
        orient="row",
    ).with_columns(
        delivery_day=pl.col("delivery_start").dt.convert_time_zone(str(MADRID)).dt.date()
    )
    if frame.select(pl.struct("psr_type", "delivery_start").is_duplicated().any()).item():
        raise ReaderError(name, "periods overlap: two values for the same slot")
    return (
        frame.select(ENTSOE_SCHEMA.names()).cast(ENTSOE_SCHEMA).sort("psr_type", "delivery_start")
    )
