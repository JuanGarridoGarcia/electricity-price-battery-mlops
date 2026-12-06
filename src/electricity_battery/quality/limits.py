"""Official price limits of the European day-ahead market (SDAC), by delivery day.

A price outside them cannot exist: it is a reading or unit error (rule R-07, test T-04).
Each change applies from a trading day, so from the next delivery day.

Before May 2022 the harmonised limits were -500 and +3,000 EUR/MWh. The Iberian market
used narrower limits in earlier years (0 and 180.30 EUR/MWh); they are not checked here, so
for those years the bound is looser than the market's own.
"""

from dataclasses import dataclass
from datetime import date

import polars as pl


@dataclass(frozen=True)
class Limit:
    first_day: date  # first delivery day it applies to
    minimum: float
    maximum: float
    source: str


HARMONISED_LIMITS = (
    Limit(date(2014, 1, 1), -500.0, 3000.0, "SDAC harmonised limits before May 2022"),
    Limit(
        date(2022, 5, 11),
        -500.0,
        4000.0,
        "maximum raised to +4,000 from trading day 10 May 2022 (EPEX SPOT and NEMO notices); "
        "the step to +5,000 announced for September 2022 was suspended",
    ),
    Limit(
        date(2026, 5, 29),
        -600.0,
        4000.0,
        "minimum lowered to -600 from trading day 28 May 2026 (NEMO Committee notice)",
    ),
)


def limit_for(day: date) -> Limit:
    """The limits in force on delivery day `day`."""
    chosen = HARMONISED_LIMITS[0]
    for limit in HARMONISED_LIMITS:
        if limit.first_day <= day:
            chosen = limit
    return chosen


def limits_frame() -> pl.DataFrame:
    """The table above, to join on the delivery day (as of the latest change)."""
    return pl.DataFrame(
        {
            "first_day": [limit.first_day for limit in HARMONISED_LIMITS],
            "limit_min": [limit.minimum for limit in HARMONISED_LIMITS],
            "limit_max": [limit.maximum for limit in HARMONISED_LIMITS],
        }
    ).sort("first_day")
