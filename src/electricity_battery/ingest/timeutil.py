"""Market days and periods. Everything is stored in UTC; Madrid time only names the day."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")
# First delivery day of the day-ahead market in 15-minute periods (data audit, section 3).
QUARTER_HOUR_START = date(2025, 10, 1)


def day_start_utc(day: date) -> datetime:
    """Midnight in Madrid at the start of `day`, as a UTC time."""
    return datetime(day.year, day.month, day.day, tzinfo=MADRID).astimezone(UTC)


def day_end_utc(day: date) -> datetime:
    """Midnight in Madrid at the end of `day` (the start of the next day), in UTC."""
    return day_start_utc(day + timedelta(days=1))


def delivery_day(start: datetime) -> date:
    """The Madrid calendar day that a period starting at `start` (aware) belongs to."""
    return start.astimezone(MADRID).date()


def market_resolution_minutes(day: date) -> int:
    """Length of a day-ahead period: 60 minutes before 1 Oct 2025, 15 from then on."""
    return 15 if day >= QUARTER_HOUR_START else 60


def days(first: date, last: date) -> list[date]:
    """Every day from `first` to `last`, both included."""
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]
