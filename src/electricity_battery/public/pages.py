"""What the pages of the site say, worked out from the saved results (D-103).

The templates only place words and drawings; the sums, the comparisons and the choice of
words that depend on the results are here, so that the site rewrites itself after every
run. A day not yet paid is never a zero, and what could not be judged never reads as fine
(tests T-275, T-313 and T-367).
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from electricity_battery.monitoring import notices
from electricity_battery.public import charts
from electricity_battery.public import test_year as years
from electricity_battery.public.content import Day, Site

RULES = {
    "mean7": ("Average of 7 days", "plans with the last 7 days", "7-day average"),
    "fixed_rule": ("Same hours", "buys and sells at fixed times", "Same hours"),
    "naive": ("Yesterday's prices", "expects the same as the day before", "Yester-day"),
}
CENT = 0.005  # two amounts closer than this are the same on the page
EXAMPLE_DAY = date(2026, 12, 29)  # two clear cycles, chosen by hand for the first page
STRIP_DAYS = 14  # batteries on the first page
TABLE_DAYS = 10  # days of the table of the simple rules
PLANS = {"official": "Plan A", "fallback": "Plan B", "safety": "Plan C", "idle": "No plan"}
PERIODS = 96  # of a day without a clock change

# A problem of a run in a few words (the keys are those of live/daily.py).
PROBLEMS = {
    "download-omie": "one download from OMIE failed",
    "download-esios": "one download from Red Eléctrica failed",
    "download-mibgas": "the gas price could not be downloaded",
    "download-entsoe": "the French prices came late",
    "download-time": "the downloads took longer than usual",
    "compute-time": "it took longer than usual",
    "validation": "some data did not pass a check",
    "data-late": "some data came late",
    "evaluation-gap": "a past day could not be paid yet",
    "plan-official": "plan A could not be made",
    "plan-fallback": "plan B could not be made",
    "plan-safety": "plan C could not be made",
    "plan-used": "the battery had no plan",
    "image-pull": "the published program could not be loaded",
}
OTHER_PROBLEM = "one of its steps failed"

# The inputs of the model by family: the drawing, and each input in words.
FAMILIES: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("Past prices", "data-prices", {
        "price_lag1": "the day before", "price_lag1_mean": "its average",
        "price_lag1_max": "its highest", "price_lag1_min": "its lowest",
        "price_lag1_std": "how much it moved", "price_lag2": "two days before",
        "price_lag3": "three days before", "price_lag7": "a week before",
        "price_week_mean": "average of the week",
    }),
    ("Wind and sun", "data-renewables", {
        "wind_fc": "wind, tomorrow", "solar_fc": "sun, tomorrow",
        "wind_solar_fc": "both, tomorrow", "wind_fc_lag1": "wind, the day before",
        "solar_fc_lag1": "sun, the day before", "wind_solar_fc_lag7": "both, a week before",
    }),
    ("Demand", "data-demand", {
        "demand_fc": "tomorrow", "demand_fc_lag1": "the day before",
        "demand_fc_lag7": "a week before",
    }),
    ("The rest of the demand", "data-residual", {
        "residual_fc": "tomorrow", "residual_fc_mean": "its average",
        "residual_fc_max": "its highest",
    }),
    ("Gas", "data-gas", {
        "gas_price": "its price", "gas_change_7d": "its change in 7 days",
        "gas_age_days": "how old the price is",
    }),
)  # fmt: skip


# ---------------------------------------------------------------- words and numbers


def euros(value: float | None, digits: int = 2) -> str:
    return charts.MISSING if value is None else charts.signed_number(value, digits)


def lead(value: float) -> str:
    """An amount ahead (+) or behind (with a minus sign)."""
    return ("+" if value >= 0 else "") + euros(value)


def share(value: float | None) -> str:
    return charts.MISSING if value is None else f"{charts.signed_number(value * 100)}%"


def short_day(day: date) -> str:
    return f"{day.day} {day:%b}"


def day_month(day: date) -> str:
    return f"{day.day} {day:%B}"


def full_day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def week_day(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def full(value: float | None) -> float:
    """How full a battery is drawn, from 0 to 1."""
    return round(max(0.0, min(1.0, value or 0.0)), 4)


def span(first: date, last: date) -> str:
    """Two days in words, the month once when it is the same: "24 to 30 Dec"."""
    start = f"{first.day}" if first.month == last.month else short_day(first)
    return f"{start} to {short_day(last)}"


# ---------------------------------------------------------------- the days


def example(site: Site) -> Day | None:
    """The day drawn on the first pages: the one chosen by hand, or the last one paid with a
    plan when the site does not have it."""
    paid = [d for d in site.evaluated if d.periods and all(p.price is not None for p in d.periods)]
    chosen = [d for d in paid if d.delivery_day == EXAMPLE_DAY]
    acted = [d for d in paid if charts.turns(d.periods) and d.periods[0].low is not None]
    found = chosen or acted
    return found[-1] if found else None


def inside(day: Day) -> int:
    """How many real prices of a day fell inside its 80 % range."""
    return sum(
        p.low <= p.price <= p.high
        for p in day.periods
        if p.price is not None and p.low is not None and p.high is not None
    )


def latest_days(site: Site, count: int = 3) -> list[Day]:
    """The last days with a plan, in a row, for the chart at the top of the diary."""
    found = [d for d in site.days if d.periods][-count:]
    return [d for d in found if (found[-1].delivery_day - d.delivery_day).days < count]


def standings(day: Day) -> list[dict[str, Any]]:
    """The system and the simple rules on a paid day, with who earned the most."""
    paid = day.euros or {}
    names = {"used": ("This system", "forecasts and then decides", "")} | RULES
    found = {s: paid[s] for s in names if s in paid}
    top = max(found.values(), default=0.0)
    best = day.max_euros or 0.0
    return [
        {
            "key": s,
            "name": names[s][0],
            "how": names[s][1],
            "euros": value,
            "full": full(value / best if best > 0 else 0.0),
            "best": abs(value - top) < CENT,
        }
        for s, value in found.items()
    ]


def how_planned(day: Day) -> str:
    """Which plan the battery used, in a sentence."""
    if day.used == "idle":
        return "No plan was ready in time, so the battery stays idle this day."
    if day.used == "safety":
        return "Plan C: no forecast was ready in time, so it used the average of the last 7 days."
    when = ""
    if day.made_at:
        when = f", made the morning before at {charts.local_time(day.made_at, False)}"
    if day.used == "fallback":
        return f"Plan B{when}, without the official forecasts for the day."
    return f"Plan A{when}."


@dataclass(frozen=True)
class Month:
    key: str  # 2026-12, the name of its place on the page
    name: str
    blanks: int  # empty places before its first day
    days: list[tuple[int, Day | None]]


def months(site: Site) -> list[Month]:
    """Every month with a live day, the latest first, with each day of the calendar."""
    by_day = {d.delivery_day: d for d in site.days}
    out = []
    for year, month in sorted({(d.year, d.month) for d in by_day}, reverse=True):
        first, length = calendar.monthrange(year, month)
        out.append(
            Month(
                key=f"{year}-{month:02d}",
                name=f"{date(year, month, 1):%B %Y}",
                blanks=first,
                days=[(k, by_day.get(date(year, month, k))) for k in range(1, length + 1)],
            )
        )
    return out


def playable(site: Site) -> list[str]:
    """The days of the game: already paid, with a forecast and its range, and of 24 hours
    (T-370)."""
    return [
        d.delivery_day.isoformat()
        for d in site.evaluated
        if d.used in ("official", "fallback")
        and len(d.periods) == PERIODS
        and not charts.clock_change(d.periods)
        and all(p.price is not None and p.low is not None for p in d.periods)
    ]


# ---------------------------------------------------------------- against the simple rules


@dataclass(frozen=True)
class Rival:
    key: str
    name: str
    short: str
    lead: float  # € the system is ahead of it, over every paid day
    won: int
    tied: int
    lost: int


def rivals(site: Site) -> list[Rival]:
    out = []
    for key, (name, _, narrow) in RULES.items():
        gaps = [(d.euros or {}).get("used", 0.0) - (d.euros or {}).get(key, 0.0)
                for d in site.evaluated]  # fmt: skip
        won, lost = sum(g > CENT for g in gaps), sum(g < -CENT for g in gaps)
        out.append(Rival(key, name, narrow, sum(gaps), won, len(gaps) - won - lost, lost))
    return out


def best_rule(paid: dict[str, float]) -> float:
    return max((paid[k] for k in RULES if k in paid), default=0.0)


def against_the_best(site: Site) -> float:
    """What the system is ahead of someone who guessed the best simple rule every day."""
    return sum((d.euros or {}).get("used", 0.0) - best_rule(d.euros or {}) for d in site.evaluated)


def last_days(site: Site) -> list[dict[str, Any]]:
    """The euros of each strategy on the last paid days, with the best rule of each."""
    out = []
    for d in site.evaluated[-TABLE_DAYS:]:
        paid = d.euros or {}
        best = best_rule(paid)
        out.append(
            {
                "day": d.delivery_day,
                "euros": {k: paid.get(k) for k in ("used", *RULES)},
                "best": {k for k in RULES if k in paid and abs(paid[k] - best) < CENT},
                "won": paid.get("used", 0.0) >= best - CENT,
            }
        )
    return out


# ---------------------------------------------------------------- the test year


def test_year(found: dict[str, Any]) -> dict[str, Any]:
    """The test year as the pages tell it: means, months, best and worst day, squares."""
    days = [(date.fromisoformat(d["delivery_day"]), d) for d in found["days"]]
    ours = [(day, float(d[years.CHAMPION])) for day, d in days]
    count = len(ours)
    best, worst = max(ours, key=lambda r: r[1]), min(ours, key=lambda r: r[1])
    by_month: dict[str, list[float]] = {}
    for day, earned in ours:
        by_month.setdefault(f"{day:%b}", []).append(earned)
    first = ours[0][0] - timedelta(days=ours[0][0].weekday())
    return years.summary(found) | {
        "from": ours[0][0],
        "to": ours[-1][0],
        "best": best,
        "worst": worst,
        "negative": sum(earned < 0 for _, earned in ours),
        "months": [(name, sum(v) / len(v)) for name, v in by_month.items()],
        "best_rule_each_day": sum(max(d[k] for k in RULES) for _, d in days) / count,
        "weeks": (ours[-1][0] - first).days // 7 + 1,
        "squares": [
            {
                "x": (day - first).days // 7,
                "y": day.weekday(),
                "shade": charts.shade(earned),
                "says": f"{full_day(day)}: {euros(earned)} €",
                "mark": day in (best[0], worst[0]),
            }
            for day, earned in ours
        ],
    }


# ---------------------------------------------------------------- monitoring


@dataclass(frozen=True)
class Light:
    name: str
    state: str  # good, warning or unknown
    when: str
    says: str


@dataclass(frozen=True)
class Measure:
    """One of the three needles: its value today, its words and its chart."""

    name: str
    value: str
    of: str
    aim: str
    dial: str
    trend: str


def problem_words(problems: str) -> str:
    """The problems of a run in words, each once."""
    keys = [k.strip() for k in problems.split(",") if k.strip()]
    return "; ".join(dict.fromkeys(PROBLEMS.get(k, OTHER_PROBLEM) for k in keys))


def week(site: Site) -> list[dict[str, Any]]:
    """The 7-day means of the official plan, one row per evening."""
    return site.watch.of(notices.PLAN, notices.WINDOW)


def _percent(rows: Sequence[dict[str, Any]], column: str) -> list[float | None]:
    return [None if r[column] is None else r[column] * 100 for r in rows]


def measures(site: Site) -> list[Measure]:
    """The three needles; empty before the first evening measured."""
    rows = week(site)
    while rows and rows[0]["relative_error"] is None:  # evenings before the first forecast
        rows = rows[1:]
    if not rows:
        return []
    error, limit = _percent(rows, "relative_error"), _percent(rows, "relative_error_limit")
    held = _percent(rows, "held_80")
    narrow, wide = _percent(rows, "held_80_low"), _percent(rows, "held_80_high")
    gain, least = [r["gain"] for r in rows], [r["gain_limit"] for r in rows]

    def draw(needle: charts.Needle) -> str:
        return charts.trend(needle, rows, notices.DAYS_NEEDED)

    def text(value: float | None) -> str:
        return charts.MISSING if value is None else f"{charts.signed_number(value)}%"

    return [
        Measure(
            "Its error", text(error[-1]), "of the error made by the average of 7 days",
            "The lower, the better",
            charts.dial(error[-1], (None, limit[-1]), (0, 150), "%", better=-1),
            draw(charts.Needle("watch-error", "Its error", "%", error, high=limit, floor=0.0)),
        ),
        Measure(
            "Its range", text(held[-1]), "of the real prices fell inside its 80% range",
            "The closer to 80%, the better",
            charts.dial(held[-1], (narrow[-1], wide[-1]), (40, 100), "%", goal=80),
            draw(charts.Needle("watch-band", "Its range", "%", held, narrow, wide, goal=80.0)),
        ),
        Measure(
            "Its lead", charts.MISSING if gain[-1] is None else f"{lead(gain[-1])} €",
            "a day over the average of 7 days", "The higher, the better",
            charts.dial(gain[-1], (least[-1], None), (-20, 40), "€", better=1),
            draw(charts.Needle("watch-gain", "Its lead", "€", gain, low=least, floor=0.0)),
        ),
    ]  # fmt: skip


def unusual(site: Site, plan: str = notices.PLAN) -> dict[str, list[int]]:
    """Input -> the windows (7 and 28 days) in which it looks like nothing seen before."""
    return {
        i["input"]: [size for size in (7, 28) if i[f"unusual_{size}"]]
        for i in site.watch.inputs.get(plan, [])
    }


def families(site: Site) -> list[dict[str, Any]]:
    """The inputs of the official plan by family, in words, with what is unusual. An input
    without words here yet is shown by its own name, never left out."""
    left = unusual(site)
    out = []
    for name, drawing, words in FAMILIES:
        inputs = [(words[k], left.pop(k)) for k in words if k in left]
        if inputs:
            out.append({"name": name, "drawing": drawing, "inputs": inputs})
    if left:
        inputs = [(k.replace("_", " "), windows) for k, windows in left.items()]
        out.append({"name": "Others", "drawing": "data-all", "inputs": inputs})
    return out


NOT_YET = "Not enough days yet."


def lights(site: Site) -> list[Light]:
    """The state of the system today: the model, its range, its data and the last run."""
    rows = week(site)
    if rows:
        last = rows[-1]["delivery_day"]
        when = f"last 7 days, {span(last - timedelta(days=6), last)}"
    else:
        when = "last 7 days"
    model, margin = site.watch.states

    def judged(state: notices.State, name: str, good: str, bad: str) -> Light:
        if not state.judged:
            return Light(name, "unknown", when, NOT_YET)
        return Light(
            name, "warning" if state.active else "good", when, bad if state.active else good
        )

    out = [
        judged(model, "The model", "As good as in its own past.", "It does worse than usual."),
        judged(margin, "Its range", "It holds the real price as often as it should.",
               "It is not reliable now."),
    ]  # fmt: skip
    known = site.watch.inputs.get(notices.PLAN, [])
    odd = sum(bool(i["unusual_7"]) for i in known)
    if not known or all(i["unusual_7"] is None for i in known):
        out.append(Light("The data", "unknown", when, NOT_YET))
    elif odd:
        noun = "input looks" if odd == 1 else "inputs look"
        out.append(Light("The data", "warning", when, f"{odd} {noun} like nothing seen before."))
    else:
        out.append(Light("The data", "good", when, "Every input looks like something seen before."))
    if not site.watch.health:
        return [*out, Light("The last run", "unknown", "no run yet", NOT_YET)]
    run = site.watch.health[-1]
    made = run["official_made_at"] or run["fallback_made_at"]
    says = f"The plan was ready at {made}." if made else "The morning run did not make a plan."
    if run["problems"]:
        says += f" But {problem_words(run['problems'])}, and it will be tried again."
    state = "good" if made and not run["problems"] else "warning"
    return [
        *out,
        Light("The last run", state, f"the plan for {short_day(run['delivery_day'])}", says),
    ]


def warnings_now(site: Site) -> list[str]:
    """What each warning has to say today, when a needle is outside what is normal."""
    names = {notices.MODEL: "the model does worse than usual", notices.MARGIN: "its range is off"}
    out = []
    for state in site.watch.states:
        if state.since is None:
            continue
        days = f"{state.streak} evening{'' if state.streak == 1 else 's'} in a row"
        since = f"since {day_month(state.since)}, {days}"
        if state.active:
            out.append(f"Warning on: {names[state.key]} {since}.")
        else:
            out.append(f"Outside what is normal, {since}. No warning yet: it needs three.")
    return out


def last_runs(site: Site, count: int = 10) -> list[dict[str, Any]]:
    """The last plans, the newest first, with what went wrong in words."""
    out = []
    for run in reversed(site.watch.health[-count:]):
        used = run["used"] or "idle"
        said = problem_words(run["problems"])
        if said:
            said = said[0].upper() + said[1:] + "."
        elif run["used"] is None:
            said = "There was no run."
        elif used in ("safety", "idle"):
            came = run["morning_runs"] > 0
            said = "No forecast was ready in time." if came else "The morning run did not come."
        else:
            said = "All went well."
        out.append(
            {
                "day": run["delivery_day"],
                "used": used,
                "plan": PLANS.get(used, "No plan"),
                "good": used == "official" and not run["problems"],
                "says": said,
                "ready": run["official_made_at"] or run["fallback_made_at"],
            }
        )
    return out


SUBJECTS = (("Plan A", "official"), ("Plan B", "fallback"), ("What it used", "used"))


def versus(site: Site) -> list[dict[str, Any]]:
    """The three measures of each plan over the last 7 and 28 days."""
    out = []
    for size in (7, 28):
        rows = []
        note = ""
        for name, subject in SUBJECTS:
            found = site.watch.of(subject, size)
            if not found:
                continue
            last = found[-1]
            rows.append(
                {
                    "name": name,
                    "error": share(last["relative_error"]),
                    "range": share(last["held_80"]),
                    "lead": charts.MISSING if last["gain"] is None else f"{lead(last['gain'])} €",
                }
            )
            day = last["delivery_day"]
            note = span(day - timedelta(days=size - 1), day)
            if last["days"] < size:
                note = f"{last['days']} days so far, up to {short_day(day)}"
        if rows:
            out.append({"title": f"Last {size} days", "note": note, "rows": rows})
    return out
