"""What the public page shows, gathered from the saved results (D-079, D-080).

Only the days the flow could plan count as live days (from `daily.first_live_day`): the
past forecasts copied in as calibration history are not shown as live. A delivery day is
on the page once the flow recorded which plan the battery uses; it shows the real price
and the euros only once it is evaluated (tests T-274, T-275).

Every value is rounded for the page: prices and euros to the cent, power and energy to
the kWh. Times are in Madrid's time with their offset (test T-282).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import polars as pl

from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.daily import first_live_day
from electricity_battery.live.state import IDLE, KINDS, LiveStore
from electricity_battery.public import test_year as years
from electricity_battery.public import watch

API_VERSION = "v1"
LOW, HIGH = "calibrated_q10", "calibrated_q90"  # the 80 % band (D-054)
# The strategies of the euros, in the order of the page and of the charts' colours.
COMPARED = ("used", "mean7", "fixed_rule", "naive", "perfect_foresight")
NAMES = {
    "used": "Our plan",
    "official": "Official plan",
    "fallback": "Fallback plan",
    "safety": "Safety plan (7-day mean)",
    "mean7": "7-day mean",
    "fixed_rule": "Fixed rule",
    "naive": "Naive (yesterday's prices)",
    "perfect_foresight": "Maximum (perfect foresight)",
    years.CHAMPION: "Our plan (champion)",
    IDLE: "Idle (no plan)",
}


def madrid(moment: datetime) -> str:
    """ISO time in Madrid with its offset, to the second."""
    return moment.astimezone(MADRID).isoformat(timespec="seconds")


def money(value: float | None) -> float | None:
    return None if value is None else round(float(value), 2)


@dataclass(frozen=True)
class Period:
    start: datetime  # UTC
    minutes: int
    forecast: float
    low: float | None
    high: float | None
    price: float | None
    charge_mw: float
    discharge_mw: float
    stored_mwh: float


def periods_api(periods: list[Period]) -> dict[str, list[Any]]:
    """The periods of a day as columns (one list per field): a third of the size of one
    object per period, for the same values (test T-283)."""
    return {
        "start": [madrid(p.start) for p in periods],
        "forecast": [money(p.forecast) for p in periods],
        "low": [money(p.low) for p in periods],
        "high": [money(p.high) for p in periods],
        "price": [money(p.price) for p in periods],
        "charge_mw": [round(p.charge_mw, 3) for p in periods],
        "discharge_mw": [round(p.discharge_mw, 3) for p in periods],
        "stored_mwh": [round(p.stored_mwh, 3) for p in periods],
    }


@dataclass(frozen=True)
class Day:
    delivery_day: date
    used: str  # official, fallback, safety or idle
    reason: str
    made_at: datetime | None  # when the plan used was made
    planned_euros: float | None
    periods: list[Period]
    plans_made: dict[str, datetime]
    euros: dict[str, float] | None  # strategy -> euros, once evaluated
    max_euros: float | None
    capture_rate: float | None

    @property
    def evaluated(self) -> bool:
        return self.euros is not None

    def api(self) -> dict[str, Any]:
        return {
            "version": API_VERSION,
            "delivery_day": self.delivery_day.isoformat(),
            "plan_used": self.used,
            "reason": self.reason,
            "made_at": madrid(self.made_at) if self.made_at else None,
            "plans_made": {k: madrid(v) for k, v in sorted(self.plans_made.items())},
            "planned_euros": money(self.planned_euros),
            "evaluated": self.evaluated,
            "euros": {k: money(v) for k, v in self.euros.items()} if self.euros else None,
            "max_euros": money(self.max_euros),
            "capture_rate": None if self.capture_rate is None else round(self.capture_rate, 4),
            "resolution_min": self.periods[0].minutes if self.periods else None,
            "periods": periods_api(self.periods),
        }


@dataclass(frozen=True)
class Site:
    days: list[Day]  # live days, oldest first
    updated_at: datetime | None  # the end of the last run of the flow
    first_live_day: date | None
    test_year: dict[str, Any]
    problems: list[str] = field(default_factory=list)
    version: str | None = None  # the software of the last run (T-288, D-083)
    watch: watch.Watch = field(default_factory=watch.Watch)  # the monitoring (step 6.2)

    @property
    def latest(self) -> Day | None:
        return self.days[-1] if self.days else None

    @property
    def evaluated(self) -> list[Day]:
        return [d for d in self.days if d.evaluated]

    def cumulative(self) -> list[dict[str, Any]]:
        """Euros added up over the evaluated days, per compared strategy."""
        totals = dict.fromkeys(COMPARED, 0.0)
        rows = []
        for day in self.evaluated:
            for s in COMPARED:
                totals[s] += (day.euros or {}).get(s, 0.0)
            rows.append({"delivery_day": day.delivery_day.isoformat()} | dict(totals))
        return rows

    def euros_api(self) -> dict[str, Any]:
        evaluated = self.evaluated
        totals = dict.fromkeys(COMPARED, 0.0)
        days = []
        for day in evaluated:
            paid = day.euros or {}
            for s in COMPARED:
                totals[s] += paid.get(s, 0.0)
            days.append(
                {
                    "delivery_day": day.delivery_day.isoformat(),
                    "plan_used": day.used,
                    "euros": {s: money(paid.get(s)) for s in COMPARED},
                    "capture_rate": None
                    if day.capture_rate is None
                    else round(day.capture_rate, 4),
                }
            )
        best = totals["perfect_foresight"]
        return {
            "version": API_VERSION,
            "strategies": list(COMPARED),
            "evaluated_days": len(evaluated),
            "pending_days": [d.delivery_day.isoformat() for d in self.days if not d.evaluated],
            "totals": {s: money(v) for s, v in totals.items()},
            "capture_rate": round(totals["used"] / best, 4) if evaluated and best > 0 else None,
            "days": days,
        }

    def index_api(self) -> dict[str, Any]:
        latest = self.latest
        return {
            "version": API_VERSION,
            "updated_at": madrid(self.updated_at) if self.updated_at else None,
            "first_live_day": self.first_live_day.isoformat() if self.first_live_day else None,
            "latest": latest.delivery_day.isoformat() if latest else None,
            "days": [
                {
                    "delivery_day": d.delivery_day.isoformat(),
                    "plan_used": d.used,
                    "evaluated": d.evaluated,
                    "euros": money(d.euros.get("used")) if d.euros else None,
                    "api": f"days/{d.delivery_day.isoformat()}.json",
                    "page": f"../../days/{d.delivery_day.isoformat()}.html",
                }
                for d in self.days
            ],
            "endpoints": [
                "index.json",
                "latest.json",
                "euros.json",
                "test_year.json",
                "monitoring.json",
                "days/<delivery day>.json",
            ],
        }

    def monitoring_api(self) -> dict[str, Any]:
        return self.watch.api(API_VERSION, self.updated_at, self.first_live_day)

    def test_year_api(self) -> dict[str, Any]:
        return {
            "version": API_VERSION,
            "simulated": True,
            "summary": years.summary(self.test_year),
        } | self.test_year


def omie_prices(table: pl.DataFrame, days: Iterable[date]) -> pl.DataFrame:
    """OMIE's final price of every period of `days` (as the evaluation pays, T-93)."""
    wanted = sorted(set(days))
    if not wanted:
        return pl.DataFrame(
            schema={"delivery_start": pl.Datetime("us", "UTC"), "price": pl.Float64}
        )
    return (
        table.filter((pl.col("series") == OMIE_ES.name) & pl.col("delivery_day").is_in(wanted))
        .sort("delivery_start", "known_at", "revision")
        .unique(subset=["delivery_start"], keep="last", maintain_order=True)
        .select("delivery_start", price="value")
    )


def _periods(live: LiveStore, day: date, used: str, prices: dict[datetime, float]) -> list[Period]:
    plan = live.plan(used, day) if used in KINDS else None
    if plan is None:
        return []
    rows = plan.rows.sort("delivery_start")
    band: dict[datetime, tuple[float, float]] = {}
    forecast = live.forecast(used, day) if used != "safety" else None
    if forecast is not None and {LOW, HIGH} <= set(forecast.columns):
        band = {
            r["delivery_start"]: (r[LOW], r[HIGH])
            for r in forecast.select("delivery_start", LOW, HIGH).iter_rows(named=True)
        }
    out = []
    for r in rows.iter_rows(named=True):
        low, high = band.get(r["delivery_start"], (None, None))
        out.append(
            Period(
                start=r["delivery_start"],
                minutes=int(r["resolution_min"]),
                forecast=float(r["forecast_price"]),
                low=low,
                high=high,
                price=prices.get(r["delivery_start"]),
                charge_mw=float(r["charge_mw"]),
                discharge_mw=float(r["discharge_mw"]),
                stored_mwh=float(r["stored_mwh"]),
            )
        )
    return out


def _day(live: LiveStore, day: date, prices: dict[datetime, float]) -> Day | None:
    choice = live.choice(day)
    if choice is None:
        return None
    used = str(choice.get("used", IDLE))
    plans = {k: live.plan(k, day) for k in KINDS}
    made = {k: p.made_at for k, p in plans.items() if p is not None}
    evaluation = live.evaluation(day)
    euros = max_euros = capture = None
    if evaluation is not None and evaluation.height:
        euros = {
            str(r["strategy"]): float(r["euros"])
            for r in evaluation.iter_rows(named=True)
            if r["euros"] is not None
        }
        if "max_euros" in evaluation.columns:
            max_euros = float(evaluation["max_euros"][0])
        used_row = evaluation.filter(pl.col("strategy") == "used")
        if used_row.height and "capture_rate" in evaluation.columns:
            value = used_row["capture_rate"][0]
            capture = None if value is None else float(value)
    shown = prices if euros is not None else {}
    plan = plans.get(used)
    return Day(
        delivery_day=day,
        used=used,
        reason=str(choice.get("reason", "")),
        made_at=plan.made_at if plan else None,
        planned_euros=float(plan.rows["planned_euros"][0]) if plan and plan.rows.height else None,
        periods=_periods(live, day, used, shown),
        plans_made=made,
        euros=euros,
        max_euros=max_euros,
        capture_rate=capture,
    )


def live_days(live: LiveStore) -> list[date]:
    """The delivery days with a recorded choice, from the first live day on."""
    first = first_live_day(live)
    if first is None:
        return []
    folder = live.root / "choices"
    found = sorted(date.fromisoformat(p.stem) for p in folder.glob("*.json"))
    return [d for d in found if d >= first]


def collect(live: LiveStore, table: pl.DataFrame | None, test_year: dict[str, Any]) -> Site:
    """Everything the page shows. `table` is the clean table (for OMIE's real prices); without
    it no real price is shown."""
    days = live_days(live)
    evaluated = [d for d in days if live.evaluation(d) is not None]
    prices: dict[datetime, float] = {}
    if table is not None and evaluated:
        frame = omie_prices(table, evaluated)
        prices = dict(zip(frame["delivery_start"], frame["price"], strict=True))
    built = [found for d in days if (found := _day(live, d, prices)) is not None]
    runs = [r for r in live.runs() if r.get("ended_at")]
    last = max(runs, key=lambda r: datetime.fromisoformat(r["ended_at"]), default=None)
    version = ((last or {}).get("software") or {}).get("version")
    first = first_live_day(live)
    return Site(
        days=built,
        updated_at=datetime.fromisoformat(last["ended_at"]) if last else None,
        first_live_day=first,
        test_year=test_year,
        version=version if version and version != "unknown" else None,
        watch=watch.collect(live, first, days),
    )
