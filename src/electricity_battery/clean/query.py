"""What was known at hour H: the only way the rest of the system reads the clean table.

The backtest and the daily run call the same functions (test T-70), so a value that was not
known at the decision time cannot reach a decision in one and not in the other. The daily
run asks at the hour of its plan (D-031: fallback 10:00, official 11:00 Madrid), never at
the clock's hour, so a run started late still sees only what was known at its plan's hour.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

import polars as pl

from electricity_battery.clean.calendar import (
    ESIOS_PRICE,
    GAS_PRICE,
    OMIE_ES,
    REE_FORECASTS,
    SERIES,
)
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.quality.views import FIRST_DAY

# D-031: the fallback plan without REE's forecasts at 10:00, the official one with them
# from 11:00 (retried until 11:30, but always asking what was known at 11:00).
PLANS = {"fallback": time(10, 0), "official": time(11, 0)}
GAS_WARNING_DAYS = 3  # test T-09: a weekend without trading is not a warning
GAS_CRITICAL_DAYS = 7


def decision_time(day: date, plan: str) -> datetime:
    """The hour of `plan` on decision day `day`, in UTC."""
    if plan not in PLANS:
        raise ValueError(f"unknown plan {plan!r}; the plans are {sorted(PLANS)}")
    return datetime.combine(day, PLANS[plan], tzinfo=MADRID).astimezone(UTC)


def _aware(at: datetime) -> datetime:
    """`at` in UTC. A time without a time zone is refused: 11:00 read as UTC would be
    12:00 in Madrid in winter (test T-12)."""
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError(f"{at} has no time zone; give the hour with one (UTC or Madrid)")
    return at.astimezone(UTC)


def as_of(table: pl.DataFrame, at: datetime, series: Iterable[str] | None = None) -> pl.DataFrame:
    """The value of every period as it was known at `at`: rows known at `at` or before,
    the latest of them for each series and period (tests T-07, T-66)."""
    known = table.filter(pl.col("known_at") <= _aware(at))
    if series is not None:
        known = known.filter(pl.col("series").is_in(list(series)))
    return known.sort("series", "delivery_start", "known_at", "revision").unique(
        subset=["series", "delivery_start"], keep="last", maintain_order=True
    )


def as_of_many(table: pl.DataFrame, requests: pl.DataFrame) -> pl.DataFrame:
    """`as_of` for many hours at once, for the backtest: `requests` has the columns
    `series`, `delivery_start` and `at` (UTC); each request gets the `value` (and
    `known_at`, `revision`) of the last version of that period known at its `at`, or
    nulls. Same rule as `as_of`, checked against it by test T-74."""
    if requests.schema["at"] != pl.Datetime("us", "UTC"):
        raise ValueError("`at` must be a UTC time with its time zone")
    right = table.select("series", "delivery_start", "known_at", "revision", "value").sort(
        "known_at", "revision"
    )
    left = requests.with_row_index("_request").sort("at")
    joined = left.join_asof(
        right,
        left_on="at",
        right_on="known_at",
        by=["series", "delivery_start"],
        strategy="backward",
        check_sortedness=False,
    )
    return joined.sort("_request").drop("_request")


@dataclass(frozen=True)
class Price:
    """The day-ahead prices of a delivery day as known at an hour."""

    rows: pl.DataFrame
    source: str | None  # omie, esios (the fallback) or None
    warning: str | None = None


def price_at(table: pl.DataFrame, day: date, at: datetime) -> Price:
    """OMIE's price of `day` as known at `at`; ESIOS's only if OMIE is still missing after
    OMIE's own hour (D-014, test T-15). Before that hour a missing OMIE price is normal."""
    known = as_of(table, at, [OMIE_ES.name, ESIOS_PRICE.name]).filter(pl.col("delivery_day") == day)
    omie = known.filter(pl.col("series") == OMIE_ES.name)
    if omie.height:
        return Price(omie, "omie")
    if _aware(at) < OMIE_ES.known_at(day):
        return Price(omie, None)
    esios = known.filter(pl.col("series") == ESIOS_PRICE.name)
    if esios.height:
        return Price(
            esios, "esios", f"OMIE price of {day} missing at {at:%Y-%m-%d %H:%M %Z}: ESIOS used"
        )
    return Price(esios, None, f"no price of {day} at {at:%Y-%m-%d %H:%M %Z}")


@dataclass(frozen=True)
class Gas:
    """The latest gas price known at an hour, and how old it is."""

    value: float | None
    delivery_day: date | None
    age_days: int | None  # days between its delivery day and the day of the hour asked
    level: str | None  # None, "warning" or "critical"
    message: str = ""


def gas_at(table: pl.DataFrame, at: datetime) -> Gas:
    """The last gas price known at `at` (test T-09): over 3 days old is a warning, over 7
    critical."""
    known = as_of(table, at, [GAS_PRICE.name])
    if known.is_empty():
        return Gas(None, None, None, "critical", "no gas price known")
    last = known.sort("delivery_day").row(-1, named=True)
    age = (_aware(at).astimezone(MADRID).date() - last["delivery_day"]).days
    level = "critical" if age > GAS_CRITICAL_DAYS else "warning" if age > GAS_WARNING_DAYS else None
    message = f"gas price of {last['delivery_day']} is {age} days old" if level else ""
    return Gas(last["value"], last["delivery_day"], age, level, message)


def missing_at(table: pl.DataFrame, day: date, plan: str) -> list[str]:
    """What a plan of decision day `day` needs and was not known at its hour (test T-11):
    both plans need the prices and the gas of `day`; the official one also needs REE's
    forecasts for `day + 1`."""
    at = decision_time(day, plan)
    known = as_of(table, at)
    missing = []
    if price_at(table, day, at).source is None:
        missing.append(f"{OMIE_ES.name} {day}")
    needed = [(GAS_PRICE.name, day)]
    if plan == "official":
        needed += [(s.name, day + timedelta(days=1)) for s in REE_FORECASTS]
    for series, needed_day in needed:
        rows = known.filter((pl.col("series") == series) & (pl.col("delivery_day") == needed_day))
        if rows.is_empty():
            missing.append(f"{series} {needed_day}")
    return missing


@dataclass
class Inputs:
    """What a plan sees: the rows known at its hour and what is missing."""

    day: date
    plan: str
    at: datetime
    known: pl.DataFrame
    price: Price
    gas: Gas
    missing: list[str] = field(default_factory=list)


def inputs(table: pl.DataFrame, day: date, plan: str) -> Inputs:
    """Everything the plan of decision day `day` may use, as known at the plan's hour."""
    at = decision_time(day, plan)
    return Inputs(
        day,
        plan,
        at,
        as_of(table, at),
        price_at(table, day, at),
        gas_at(table, at),
        missing_at(table, day, plan),
    )


@dataclass(frozen=True)
class Gap:
    """A value still missing after its calendar hour: the calendar may be too early."""

    series: str
    delivery_day: date
    minutes_late: int

    def line(self) -> str:
        return (
            f"calendar too early? {self.series} {self.delivery_day} missing "
            f"{self.minutes_late} min after its calendar hour"
        )


def calendar_gaps(
    table: pl.DataFrame,
    days: Iterable[date],
    now: datetime,
    quarantine: pl.DataFrame | None = None,
) -> list[Gap]:
    """The series of `days` with no value although `now` is past their calendar hour
    (test T-72). Run after each live download: it is how a calendar hour that is earlier
    than the real publication shows up. Days in quarantine for a wrong value are left out
    (the validation reports them); a day in quarantine because it is missing (R-16) is
    exactly what this looks for, so it stays."""
    now = _aware(now)
    present = set(table.select("series", "delivery_day").unique().iter_rows())
    bad = set()
    if quarantine is not None:
        wrong = quarantine.filter(pl.col("rule") != "R-16")
        bad = set(wrong.select("series", "delivery_day").unique().iter_rows())
    gaps = []
    for day in days:
        for series in SERIES.values():
            due = series.known_at(day)
            if day < FIRST_DAY[series.checked_as] or now < due:
                continue
            if (series.name, day) in present or (series.checked_as, day) in bad:
                continue
            gaps.append(Gap(series.name, day, int((now - due).total_seconds() // 60)))
    return gaps


# ---------------------------------------------------------------- the French border (D-076)

OFFERED = ("capacity_offered_fr_es", "capacity_offered_es_fr")
FORECAST = ("capacity_forecast_fr_es", "capacity_forecast_es_fr")


@dataclass(frozen=True)
class Capacity:
    """The capacity of the French border for a delivery day, as a plan sees it: the
    capacity offered to the day-ahead market (A31, out between 10:20 and 10:55 on the eve)
    or, if it is late, the forecast capacity (A61, out overnight), with a warning."""

    values: pl.DataFrame  # delivery_start, fr_es, es_fr (MW)
    source: str | None  # "offered", "forecast" or None (neither is known)
    message: str


def border_capacity(table: pl.DataFrame, delivery_day: date, at: datetime) -> Capacity:
    """The capacity of the border for `delivery_day` known at `at` (test T-266)."""
    empty = pl.DataFrame(
        schema={
            "delivery_start": pl.Datetime("us", "UTC"),
            "fr_es": pl.Float64,
            "es_fr": pl.Float64,
        }
    )
    for source, names in (("offered", OFFERED), ("forecast", FORECAST)):
        known = as_of(table, at, names).filter(pl.col("delivery_day") == delivery_day)
        if set(known["series"].unique().to_list()) != set(names):
            continue
        values = known.pivot(on="series", index="delivery_start", values="value").select(
            "delivery_start", fr_es=pl.col(names[0]), es_fr=pl.col(names[1])
        )
        message = (
            ""
            if source == "offered"
            else f"the capacity offered on the French border for {delivery_day} was not out "
            f"at {at.astimezone(MADRID):%H:%M}: the forecast capacity is used"
        )
        return Capacity(values.sort("delivery_start"), source, message)
    return Capacity(
        empty,
        None,
        f"no capacity of the French border for {delivery_day} known at "
        f"{at.astimezone(MADRID):%H:%M}",
    )
