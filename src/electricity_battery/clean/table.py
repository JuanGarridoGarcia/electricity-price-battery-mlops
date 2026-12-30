"""The clean table: one long table of every series, with the time each value became known
(D-032, D-033), and the version label of its content (D-034).

Columns (test T-12: times in UTC, with their time zone):

| Column | Meaning |
|---|---|
| series | what the value is (see `calendar.SERIES`) |
| delivery_day | Madrid day the value is for |
| delivery_start | start of the period, UTC |
| resolution_min | length of the period in minutes (gas: the whole day) |
| value | EUR/MWh for prices, MW for forecasts |
| known_at | from when the value could be used, UTC |
| revision | 0 for the first value seen for that period, 1 for the next change, ... |
| source | omie, esios, mibgas or entsoe |
| landing_file | the download the value comes from |
| flag | `first_version_not_seen` on an OMIE day whose version 1 was never downloaded |

How `known_at` is set:
- the first value of a period: the calendar hour of its series (`calendar.py`); for realised
  French values, two hours after the start of the period's last quarter-hour (D-076); for
  the French demand forecast, the project's download time (D-077);
- a later, different value (a revision): its download time, never before the calendar hour,
  read from the landing card of the download (a copy of the data folder keeps it, T-67);
- `known_at` never goes back within a period (test T-71).

An OMIE day of which only version 2 or 3 exists keeps the calendar hour for its first
version seen, and carries the flag (chosen on 7 Dec 2026): version 1 is unknown, the
day is counted in the build report.

Days in quarantine (step 2.2, D-029) are left out (test T-68). The data version is
`data-<newest delivery day>-<first 8 hex digits of the SHA-256 of the table written as CSV
in a fixed order>`: readable, and the same content gives the same label on any machine
(test T-69).
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from electricity_battery.clean.calendar import (
    AFTER_PERIOD_LAG,
    ESIOS_INDICATORS,
    LAST_QUARTER,
    ROLLING_INDICATORS,
    SERIES,
    Known,
    calendar_frame,
)
from electricity_battery.ingest import entsoe
from electricity_battery.ingest.readers import SPAIN_GEO_ID
from electricity_battery.ingest.tables import (
    ENTSOE_VALUES,
    ESIOS_VALUES,
    MIBGAS_GAS,
    OMIE_PRICES,
    RawStore,
)
from electricity_battery.quality.validate import read_quarantine
from electricity_battery.quality.views import PRICE, Data
from electricity_battery.store import StoreError

UTC_TIME = pl.Datetime("us", "UTC")
CLEAN_SCHEMA = pl.Schema(
    {
        "series": pl.String(),
        "delivery_day": pl.Date(),
        "delivery_start": UTC_TIME,
        "resolution_min": pl.Int16(),
        "value": pl.Float64(),
        "known_at": UTC_TIME,
        "revision": pl.Int16(),
        "source": pl.String(),
        "landing_file": pl.String(),
        "flag": pl.String(),
    }
)
FIRST_VERSION_NOT_SEEN = "first_version_not_seen"
VERSION_KEY = "data_version"
# What every source contributes before the knowledge times are set.
_CANDIDATE = pl.Schema(
    {
        "series": pl.String(),
        "delivery_day": pl.Date(),
        "delivery_start": UTC_TIME,
        "resolution_min": pl.Int16(),
        "value": pl.Float64(),
        "downloaded_at": UTC_TIME,
        "order": pl.Int64(),  # order of the versions of a period, before the download time
        "source": pl.String(),
        "landing_file": pl.String(),
        "flag": pl.String(),
    }
)


class CleanError(RuntimeError):
    """The clean table cannot be built or read."""


# ---------------------------------------------------------------- candidates per source


def omie_candidates(raw: pl.DataFrame) -> pl.DataFrame:
    """Every OMIE version of every period, Spain and Portugal as two series."""
    first = raw.group_by("delivery_day").agg(first_version=pl.col("file_version").min())
    long = (
        raw.join(first, on="delivery_day")
        .unpivot(
            index=[c for c in raw.columns if c not in ("price_es", "price_pt")] + ["first_version"],
            on=["price_es", "price_pt"],
            variable_name="column",
            value_name="value",
        )
        .with_columns(
            series=pl.col("column").replace_strict(
                {"price_es": "omie_price_es", "price_pt": "omie_price_pt"}
            ),
            order=pl.col("file_version").cast(pl.Int64),
            source=pl.lit("omie"),
            flag=pl.when(pl.col("first_version") > 1)
            .then(pl.lit(FIRST_VERSION_NOT_SEEN))
            .otherwise(pl.lit(None, pl.String)),
        )
    )
    return long.select(_CANDIDATE.names()).cast(_CANDIDATE)


def esios_candidates(raw: pl.DataFrame) -> pl.DataFrame:
    """Every value downloaded from ESIOS for the indicators of the clean table."""
    indicators = set(raw["indicator"].unique().to_list())
    rolling = sorted(indicators & set(ROLLING_INDICATORS))
    if rolling:
        raise CleanError(
            f"rolling forecasts {rolling} are in the raw table: their history is rewritten "
            "every hour, so they may only come from the project's own snapshots (test T-08)"
        )
    unknown = sorted(indicators - set(ESIOS_INDICATORS))
    if unknown:
        raise CleanError(f"ESIOS indicators {unknown} have no series in the clean table")
    kept = raw.filter((pl.col("indicator") != PRICE) | (pl.col("geo_id") == SPAIN_GEO_ID))
    geos = kept.group_by("indicator").agg(pl.col("geo_id").n_unique().alias("geos"))
    if geos.filter(pl.col("geos") > 1).height:
        raise CleanError(f"an ESIOS forecast has more than one area: {geos}")
    return (
        kept.with_columns(
            series=pl.col("indicator").replace_strict(ESIOS_INDICATORS, return_dtype=pl.String),
            order=pl.lit(0, pl.Int64),
            source=pl.lit("esios"),
            flag=pl.lit(None, pl.String),
        )
        .select(_CANDIDATE.names())
        .cast(_CANDIDATE)
    )


def gas_candidates(raw: pl.DataFrame) -> pl.DataFrame:
    """One gas value per delivery day: the Excel workbook of a closed year over the CSV
    (D-030), the same view the validation checks. Only the closing price: the reference
    price is not in the CSV of the current year, so it could not be had live."""
    view = Data(pl.DataFrame(), pl.DataFrame(), raw).gas
    start = (
        pl.col("delivery_day")
        .cast(pl.Datetime("us"))
        .dt.replace_time_zone("Europe/Madrid")
        .dt.convert_time_zone("UTC")
    )
    end = (
        pl.col("delivery_day")
        .dt.offset_by("1d")
        .cast(pl.Datetime("us"))
        .dt.replace_time_zone("Europe/Madrid")
        .dt.convert_time_zone("UTC")
    )
    long = view.unpivot(
        index=["delivery_day", "downloaded_at", "landing_file"],
        on=["last_price"],
        variable_name="column",
        value_name="value",
    )
    return (
        long.with_columns(
            series=pl.lit("gas_price"),
            delivery_start=start,
            resolution_min=(end - start).dt.total_minutes(),
            order=pl.lit(0, pl.Int64),
            source=pl.lit("mibgas"),
            flag=pl.lit(None, pl.String),
        )
        .select(_CANDIDATE.names())
        .cast(_CANDIDATE)
    )


def entsoe_candidates(raw: pl.DataFrame) -> pl.DataFrame:
    """Every value downloaded from ENTSO-E for the French series (`entsoe.SERIES`); rows
    of no series (none today) are left out."""
    named = raw.join(
        entsoe.series_frame().select("query", "psr_type", "direction", "name"),
        on=["query", "psr_type", "direction"],
        how="inner",
    )
    return (
        named.with_columns(
            series=pl.col("name"),
            order=pl.lit(0, pl.Int64),
            source=pl.lit("entsoe"),
            flag=pl.lit(None, pl.String),
        )
        .select(_CANDIDATE.names())
        .cast(_CANDIDATE)
    )


# ---------------------------------------------------------------- knowledge times


def with_knowledge(candidates: pl.DataFrame) -> pl.DataFrame:
    """Keep each change of value of a period and give it the time it became known."""
    period = ["series", "delivery_start"]
    ordered = candidates.filter(pl.col("value").is_not_null() & pl.col("value").is_not_nan())
    ordered = ordered.sort([*period, "order", "downloaded_at", "landing_file"])
    changes = ordered.with_columns(previous=pl.col("value").shift(1).over(period)).filter(
        pl.col("previous").is_null() | (pl.col("value") != pl.col("previous"))
    )
    changes = changes.with_columns(revision=pl.int_range(pl.len()).over(period).cast(pl.Int16))
    changes = changes.join(
        calendar_frame(changes["delivery_day"]), on=["series", "delivery_day"], how="left"
    )
    modes = {name: str(s.known) for name, s in SERIES.items()}
    mode = pl.col("series").replace_strict(modes, return_dtype=pl.String)
    end = pl.col("delivery_start") + pl.duration(minutes=pl.col("resolution_min"))
    changes = changes.with_columns(
        calendar_at=pl.when(mode == str(Known.AFTER_PERIOD))
        .then(end - LAST_QUARTER + AFTER_PERIOD_LAG)
        .when(mode == str(Known.DOWNLOAD))
        .then(pl.col("downloaded_at"))
        .otherwise(pl.col("calendar_at"))
    )
    first_known = (
        pl.when(pl.col("revision") == 0)
        .then(pl.col("calendar_at"))
        .otherwise(pl.max_horizontal("calendar_at", "downloaded_at"))
    )
    return (
        changes.with_columns(known_at=first_known.cum_max().over(period))
        .select(CLEAN_SCHEMA.names())
        .cast(CLEAN_SCHEMA)
        .sort("series", "delivery_start", "revision")
    )


def leave_out_quarantine(table: pl.DataFrame, quarantine: pl.DataFrame) -> pl.DataFrame:
    """The rows of `table` whose series and day are not in quarantine (test T-68)."""
    checked_as = {name: s.checked_as for name, s in SERIES.items()}
    bad = quarantine.select(checked_as="series", delivery_day="delivery_day").unique()
    return (
        table.with_columns(checked_as=pl.col("series").replace_strict(checked_as))
        .join(bad, on=["checked_as", "delivery_day"], how="anti")
        .drop("checked_as")
    )


def data_version(table: pl.DataFrame) -> str:
    """`data-<last delivery day>-<8 hex digits>`, for example `data-2026-12-07-c6a90843`:
    the newest day in the table, for people, and the start of the SHA-256 of the table's
    content in a fixed order, so the same label means the same data on any machine."""
    canonical = (
        table.select(CLEAN_SCHEMA.names())
        .sort("series", "delivery_start", "revision")
        .write_csv(datetime_format="%Y-%m-%dT%H:%M:%S%.6f%z")
    )
    newest = table["delivery_day"].max()
    day = newest.isoformat() if isinstance(newest, date) else "empty"
    return f"data-{day}-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:8]}"


def build_table(
    omie_raw: pl.DataFrame,
    esios_raw: pl.DataFrame,
    gas_raw: pl.DataFrame,
    entsoe_raw: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """The clean table of the raw tables, before the quarantine."""
    parts = []
    if omie_raw.height:
        parts.append(omie_candidates(omie_raw))
    if esios_raw.height:
        parts.append(esios_candidates(esios_raw))
    if gas_raw.height:
        parts.append(gas_candidates(gas_raw))
    if entsoe_raw is not None and entsoe_raw.height:
        parts.append(entsoe_candidates(entsoe_raw))
    if not parts:
        return pl.DataFrame(schema=CLEAN_SCHEMA)
    return with_knowledge(pl.concat(parts))


# ---------------------------------------------------------------- the stored table


@dataclass
class Build:
    table: pl.DataFrame
    version: str
    built_at: datetime
    left_out: pl.DataFrame  # series and days left out by the quarantine
    first_version_not_seen: list[date] = field(default_factory=list)
    path: Path | None = None
    report: Path | None = None


def clean_dir(store: RawStore) -> Path:
    return store.data_dir / "clean"


def clean_path(store: RawStore) -> Path:
    return clean_dir(store) / "observations.parquet"


def build_clean(store: RawStore, now: datetime | None = None) -> Build:
    """Build the clean table from the raw tables and the quarantine, write it with its
    version label, and write a report."""
    built_at = now or datetime.now(UTC)
    with store.lock():
        full = build_table(
            store.read(OMIE_PRICES),
            store.read(ESIOS_VALUES),
            store.read(MIBGAS_GAS),
            store.read(ENTSOE_VALUES),
        )
        table = leave_out_quarantine(full, read_quarantine(store))
        left_out = (
            full.join(table, on=["series", "delivery_start", "revision"], how="anti")
            .group_by("series", "delivery_day")
            .len()
            .sort("delivery_day", "series")
        )
        flagged = (
            table.filter(pl.col("flag") == FIRST_VERSION_NOT_SEEN)["delivery_day"]
            .unique()
            .sort()
            .to_list()
        )
        version = data_version(table)
        build = Build(table, version, built_at, left_out, flagged)
        build.path = clean_path(store)
        RawStore.write_safely(
            table, build.path, metadata={VERSION_KEY: version, "built_at": built_at.isoformat()}
        )
        build.report = write_report(clean_dir(store), build)
    return build


def write_report(folder: Path, build: Build) -> Path:
    table = build.table
    per_series = table.group_by("series").agg(
        rows=pl.len(),
        revisions=(pl.col("revision") > 0).sum(),
        first_day=pl.col("delivery_day").min(),
        last_day=pl.col("delivery_day").max(),
    )
    report = {
        "built_at": build.built_at.isoformat(),
        VERSION_KEY: build.version,
        "rows": table.height,
        "series": {
            r["series"]: {
                "rows": r["rows"],
                "revisions": r["revisions"],
                "first_day": r["first_day"].isoformat(),
                "last_day": r["last_day"].isoformat(),
            }
            for r in per_series.sort("series").iter_rows(named=True)
        },
        FIRST_VERSION_NOT_SEEN: [d.isoformat() for d in build.first_version_not_seen],
        "left_out_by_quarantine": [
            {"series": r["series"], "delivery_day": r["delivery_day"].isoformat()}
            for r in build.left_out.iter_rows(named=True)
        ],
    }
    target = folder / "reports" / f"clean_{build.built_at:%Y%m%dT%H%M%S%fZ}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return target


@dataclass(frozen=True)
class CleanData:
    table: pl.DataFrame
    version: str


def read_clean(store: RawStore) -> CleanData:
    """The stored clean table and its version label."""
    path = clean_path(store)
    if not path.exists():
        raise CleanError(f"no clean table in {path.parent}: run `electricity-battery build-clean`")
    try:
        metadata = pl.read_parquet_metadata(path)
        table = pl.read_parquet(path)
    except OSError as error:  # pragma: no cover (a damaged file)
        raise StoreError(f"the clean table {path} cannot be read: {error}") from error
    return CleanData(table, metadata.get(VERSION_KEY, "unknown"))
