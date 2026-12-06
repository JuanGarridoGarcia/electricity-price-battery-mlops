"""Made-up, clean data for the validation tests (never real data, T-14): a few days of
every series that pass every rule, to be broken one way at a time."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl

from electricity_battery.ingest.landing import Landing
from electricity_battery.ingest.tables import ESIOS_VALUES, MIBGAS_GAS, OMIE_PRICES
from electricity_battery.ingest.timeutil import (
    MADRID,
    day_end_utc,
    day_start_utc,
    days,
    market_resolution_minutes,
)
from electricity_battery.quality.rules import Context
from electricity_battery.quality.views import DEMAND, PRICE, SOLAR, WIND, WIND_SOLAR, Data

DOWNLOADED = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
PROVENANCE = {"landing_sha256": "0" * 64, "downloaded_at": DOWNLOADED}


def periods(day: date, minutes: int) -> list[datetime]:
    start, end = day_start_utc(day), day_end_utc(day)
    count = int((end - start).total_seconds() // 60 // minutes)
    return [start + timedelta(minutes=minutes * n) for n in range(count)]


def price_at(start: datetime) -> float:
    """A made-up price: cheap at midday, dearer in the evening."""
    hour = start.astimezone(MADRID).hour
    return 40.0 + (30.0 if hour >= 19 else 0.0) - (25.0 if 11 <= hour <= 16 else 0.0)


def solar_at(start: datetime) -> float:
    hour = start.astimezone(MADRID).hour
    return 6000.0 if 9 <= hour <= 18 else 0.0


def omie_rows(day: date, version: int = 1, shift: float = 0.0) -> pl.DataFrame:
    res = market_resolution_minutes(day)
    starts = periods(day, res)
    return pl.DataFrame(
        {
            "delivery_day": [day] * len(starts),
            "delivery_start": starts,
            "resolution_min": [res] * len(starts),
            "period": list(range(1, len(starts) + 1)),
            "price_es": [price_at(s) + shift for s in starts],
            "price_pt": [price_at(s) + shift for s in starts],
            "file_version": [version] * len(starts),
            "landing_file": [f"omie/{day.year}/marginalpdbc_{day:%Y%m%d}.{version}.gz"]
            * len(starts),
            **{k: [v] * len(starts) for k, v in PROVENANCE.items()},
        }
    ).cast(OMIE_PRICES.schema)


def esios_rows(day: date) -> pl.DataFrame:
    frames = []
    res = market_resolution_minutes(day)
    price_starts = periods(day, res)
    frames.append((PRICE, 3, res, price_starts, [price_at(s) for s in price_starts]))
    hours = periods(day, 60)
    wind = [8000.0] * len(hours)
    solar = [solar_at(s) for s in hours]
    frames.append((DEMAND, 8741, 60, hours, [30000.0] * len(hours)))
    frames.append((WIND, 8741, 60, hours, wind))
    frames.append((SOLAR, 8741, 60, hours, solar))
    frames.append((WIND_SOLAR, 8741, 60, hours, [w + s for w, s in zip(wind, solar, strict=True)]))
    parts = []
    for indicator, geo, minutes, starts, values in frames:
        parts.append(
            pl.DataFrame(
                {
                    "indicator": [indicator] * len(starts),
                    "geo_id": [geo] * len(starts),
                    "delivery_day": [day] * len(starts),
                    "delivery_start": starts,
                    "resolution_min": [minutes] * len(starts),
                    "value": values,
                    "values_updated_at": [DOWNLOADED] * len(starts),
                    "landing_file": [f"esios/{day.year}/{indicator}.json.gz"] * len(starts),
                    **{k: [v] * len(starts) for k, v in PROVENANCE.items()},
                }
            )
        )
    return pl.concat(parts).cast(ESIOS_VALUES.schema)


def gas_rows(day: date, price: float | None = 30.0, excel: bool = True) -> pl.DataFrame:
    ext = "xlsx" if excel else "csv"
    return pl.DataFrame(
        {
            "trading_day": [day - timedelta(days=1)],
            "product": ["GDAES_D+1"],
            "delivery_day": [day],
            "last_price": [price],
            "reference_price": [None if price is None else price + 0.5],
            "issued_at": [None],
            "landing_file": [f"mibgas/{day.year}/MIBGAS_Data_{day.year}__x.{ext}.gz"],
            **PROVENANCE,
        }
    ).cast(MIBGAS_GAS.schema)


def clean_data(first: date, last: date) -> Data:
    """Every series for `first - 1` to `last` (the day before is read for day-to-day rules)."""
    checked = days(first - timedelta(days=1), last)
    return Data(
        omie_raw=pl.concat([omie_rows(d) for d in checked]),
        esios_raw=pl.concat([esios_rows(d) for d in checked]),
        gas_raw=pl.concat([gas_rows(d) for d in checked]),
    )


def context(data: Data, first: date, last: date, landing_root: Path) -> Context:
    return Context(data, first, last, Landing(landing_root))
