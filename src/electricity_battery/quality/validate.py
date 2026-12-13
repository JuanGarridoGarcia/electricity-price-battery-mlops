"""Run the rules on a range of days: a report per run and a quarantine (D-029).

- The daily load stops on a critical finding (exit code 1, one line per finding).
- A backfill never stops: each series and day with a critical finding goes to the
  quarantine table, which the clean tables of step 2.3 leave out, and the report lists it.

Validating a range again replaces that range's quarantine rows, so a day loaded again
correctly leaves the quarantine (test T-61).
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import pandera.polars as pa
import polars as pl

from electricity_battery.ingest.tables import RawStore
from electricity_battery.quality.rules import RULES, Context, Level, Rule
from electricity_battery.quality.views import SERIES_TABLE, load_data

QUARANTINE_SCHEMA = pl.Schema(
    {
        "series": pl.String(),
        "table": pl.String(),
        "delivery_day": pl.Date(),
        "rule": pl.String(),
        "detail": pl.String(),
        "run_at": pl.Datetime("us", "UTC"),
    }
)


@dataclass(frozen=True)
class Finding:
    rule: str
    level: Level
    series: str
    table: str
    delivery_day: date | None
    rows: int  # rows that failed for this series and day
    detail: str  # the first of them

    def line(self) -> str:
        day = self.delivery_day.isoformat() if self.delivery_day else "-"
        more = f" (and {self.rows - 1} more)" if self.rows > 1 else ""
        return (
            f"{self.level.upper()} {self.rule} {self.table}/{self.series} {day}: "
            f"{self.detail}{more}"
        )


@dataclass
class Result:
    first: date
    last: date
    run_at: datetime
    findings: list[Finding] = field(default_factory=list)
    report: Path | None = None
    sources: tuple[str, ...] = ("omie", "esios", "mibgas", "entsoe")

    @property
    def critical(self) -> list[Finding]:
        return [f for f in self.findings if f.level is Level.CRITICAL]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level is Level.WARNING]

    @property
    def ok(self) -> bool:
        return not self.critical


def failing_rows(rule: Rule, subject: pl.DataFrame) -> pl.DataFrame:
    """The rows of `subject` that break `rule`, as pandera reports them."""
    if subject.is_empty():
        return subject
    try:
        rule.schema.validate(subject, lazy=True)
    except pa.errors.SchemaErrors as error:
        cases = error.failure_cases
        if cases["index"].null_count():
            # A failure not tied to a row (a missing column, a wrong type) is a bug here.
            raise RuntimeError(f"{rule.id} cannot be checked: {cases}") from error
        failed = cases["index"].unique().implode()
        return subject.with_row_index("_row").filter(pl.col("_row").is_in(failed)).drop("_row")
    return subject.clear()


def check_rules(ctx: Context, rules: tuple[Rule, ...] = RULES) -> list[Finding]:
    findings = []
    in_range = pl.col("delivery_day").is_null() | pl.col("delivery_day").is_between(
        ctx.first, ctx.last
    )
    for rule in rules:
        subject = rule.subject(ctx).filter(in_range)
        failed = failing_rows(rule, subject)
        if failed.is_empty():
            continue
        grouped = (
            failed.group_by("series", "delivery_day", maintain_order=True)
            .agg(rows=pl.len(), detail=pl.col("detail").first())
            .sort("delivery_day", "series", nulls_last=True)
        )
        for row in grouped.iter_rows(named=True):
            findings.append(
                Finding(
                    rule=rule.id,
                    level=rule.level,
                    series=row["series"],
                    table=SERIES_TABLE.get(row["series"], "landing"),
                    delivery_day=row["delivery_day"],
                    rows=row["rows"],
                    detail=row["detail"],
                )
            )
    return findings


def source_of(series: str) -> str:
    """The source a series is downloaded from (landing findings are named by source)."""
    return series.split("_")[0]


def validate(
    store: RawStore,
    first: date,
    last: date,
    sources: tuple[str, ...] = ("omie", "esios", "mibgas", "entsoe"),
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Result:
    """Check the days `first` to `last` of `sources`, write the report and update the
    quarantine."""
    if first > last:
        raise ValueError(f"the range starts ({first}) after it ends ({last})")
    run_at = now()
    ctx = Context(load_data(store, first, last), first, last, store.landing, run_at)
    findings = [f for f in check_rules(ctx) if source_of(f.series) in sources]
    result = Result(first, last, run_at, findings, sources=sources)
    with store.lock():
        result.report = write_report(quality_dir(store), result)
        update_quarantine(store, result)
    return result


def quality_dir(store: RawStore) -> Path:
    return store.data_dir / "quality"


def quarantine_path(store: RawStore) -> Path:
    return quality_dir(store) / "quarantine.parquet"


def read_quarantine(store: RawStore) -> pl.DataFrame:
    path = quarantine_path(store)
    if not path.exists():
        return pl.DataFrame(schema=QUARANTINE_SCHEMA)
    return pl.read_parquet(path)


def update_quarantine(store: RawStore, result: Result) -> None:
    """Replace the quarantine rows of the validated range and sources with this run's
    critical findings (those tied to a day); the rows of sources not validated stay (E-064).
    Must be called inside `store.lock()`."""
    validated = pl.col("delivery_day").is_between(result.first, result.last) & pl.col(
        "series"
    ).str.split("_").list.first().is_in(result.sources)
    kept = read_quarantine(store).filter(~validated)
    new = pl.DataFrame(
        [
            (f.series, f.table, f.delivery_day, f.rule, f.detail, result.run_at)
            for f in result.critical
            if f.delivery_day is not None
        ],
        schema=QUARANTINE_SCHEMA,
        orient="row",
    )
    merged = pl.concat([kept, new]).sort("delivery_day", "series", "rule")
    if merged.equals(read_quarantine(store)) and quarantine_path(store).exists():
        return
    RawStore.write_safely(merged, quarantine_path(store))


def write_report(folder: Path, result: Result) -> Path:
    """One JSON file per run, also when everything passes (test T-61)."""
    counts: dict[str, int] = {}
    for f in result.findings:
        counts[f.rule] = counts.get(f.rule, 0) + 1
    report = {
        "run_at": result.run_at.isoformat(),
        "first": result.first.isoformat(),
        "last": result.last.isoformat(),
        "ok": result.ok,
        "critical": len(result.critical),
        "warnings": len(result.warnings),
        "findings_per_rule": dict(sorted(counts.items())),
        "rules": [{"id": r.id, "level": str(r.level), "title": r.title} for r in RULES],
        "findings": [
            {
                **asdict(f),
                "level": str(f.level),
                "delivery_day": f.delivery_day.isoformat() if f.delivery_day else None,
            }
            for f in result.findings
        ],
    }
    target = folder / "reports" / f"validation_{result.run_at:%Y%m%dT%H%M%S%fZ}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target
