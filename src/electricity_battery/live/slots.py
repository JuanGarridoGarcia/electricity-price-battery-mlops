"""When the flow does what, in Madrid time (D-031, D-073, D-074).

GitHub schedules in UTC and Madrid moves between UTC+1 and UTC+2, and its runs come hours
late, so this module decides, from the Madrid clock, which slot a run is in; a run in no
slot makes nothing and only publishes the page again (tests T-246, T-339).
"""

from datetime import UTC, date, datetime, time, timedelta

from electricity_battery.clean.query import PLANS
from electricity_battery.ingest.timeutil import MADRID

MORNING = "morning"
EVENING = "evening"
SLOTS = (MORNING, EVENING)

ON_SCHEDULE = ("schedule", "clock")  # T-256: GitHub's crons and the clock in AWS (D-078)

MORNING_OPENS = time(9, 0)  # the morning run starts about 09:35 and waits for 10:00
PLAN_DEADLINE = time(12, 0)  # the day-ahead auction closes: a plan made later is never used
EVENING_OPENS = time(15, 45)  # OMIE's prices of tomorrow are known from 15:30 (D-032)
FALLBACK_LAST_TRY = time(10, 55)  # the fallback plan waits for a late input until here
OFFICIAL_LAST_TRY = time(11, 30)  # D-031: the official plan retries until 11:30
RETRY_MINUTES = 5
CATCH_UP_DAYS = 7  # D-074: data and evaluations are recovered up to 7 days back


def madrid(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError(f"{moment} has no time zone")
    return moment.astimezone(MADRID)


def at(day: date, hour: time) -> datetime:
    """Madrid's `hour` of `day`, in UTC (right on clock-change days)."""
    return datetime.combine(day, hour, tzinfo=MADRID).astimezone(UTC)


def slot_at(moment: datetime) -> str | None:
    """The slot a run started at `moment` belongs to: the morning from 09:00 to 12:00, the
    evening from 15:45 to midnight, otherwise none (the other UTC hour of a schedule)."""
    local = madrid(moment).time()
    if MORNING_OPENS <= local < PLAN_DEADLINE:
        return MORNING
    if local >= EVENING_OPENS:
        return EVENING
    return None


def today(moment: datetime) -> date:
    """The Madrid day of `moment`: the decision day of a morning run."""
    return madrid(moment).date()


def plan_hour(day: date, plan: str) -> datetime:
    """The hour of `plan` on decision day `day`, in UTC (D-031)."""
    return at(day, PLANS[plan])


def deadline(delivery_day: date) -> datetime:
    """The latest moment a plan for `delivery_day` may be made: 12:00 the day before."""
    return at(delivery_day - timedelta(days=1), PLAN_DEADLINE)
