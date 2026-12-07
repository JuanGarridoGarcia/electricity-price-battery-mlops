"""T-64: the real history passes every critical rule; T-07: no value of the real history
is ever seen before its hour. Needs the real data in DATA_DIR
(`make data-pull`, or a backfill), so it runs with the network tests, outside the CI.

It validates a copy of the raw tables, so the data folder's reports and quarantine stay
as they were."""

import os
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.clean.calendar import calendar_frame
from electricity_battery.clean.query import PLANS, inputs
from electricity_battery.clean.table import build_clean
from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.quality.validate import validate

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))


# T-64
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_the_real_history_passes_every_critical_rule(tmp_path: Path) -> None:
    copy = tmp_path / "data"
    shutil.copytree(DATA / "raw", copy / "raw")
    # The original files are checked in place (R-18) through a link, never changed.
    (copy / "landing").symlink_to((DATA / "landing").resolve())
    store = RawStore(copy)
    # The newest days may not be published yet for every source: stop two days before.
    newest = datetime.now(MADRID).date() - timedelta(days=2)
    result = validate(store, date(2014, 1, 1), newest)
    assert result.critical == [], "\n".join(f.line() for f in result.critical)


# T-07
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_t07_the_real_history_never_shows_a_value_before_its_hour(tmp_path: Path) -> None:
    copy = tmp_path / "data"
    shutil.copytree(DATA / "raw", copy / "raw")
    if (DATA / "quality").exists():
        shutil.copytree(DATA / "quality", copy / "quality")
    table = build_clean(RawStore(copy)).table

    # Every value: never known before its calendar hour.
    hours = table.join(calendar_frame(table["delivery_day"]), on=["series", "delivery_day"])
    assert hours.height == table.height
    assert (hours["known_at"] >= hours["calendar_at"]).all()

    # The target: no price of day X is known at 11:00 on X - 1, the latest plan's hour.
    prices = table.filter(
        pl.col("series").str.contains("price") & ~pl.col("series").eq("gas_price")
    )
    latest_plan = pl.col("delivery_day").dt.offset_by("-1d").cast(pl.Datetime("us")) + pl.duration(
        hours=11
    ).dt.replace_time_zone("Europe/Madrid").dt.convert_time_zone("UTC")
    eve = prices.select("known_at", latest_plan=latest_plan)
    assert (eve["known_at"] > eve["latest_plan"]).all()

    # One decision day in 29 (the weekday moves each time), both plans, through the
    # same query as the daily run.
    newest = datetime.now(MADRID).date() - timedelta(days=2)
    day = date(2019, 1, 7)
    while day <= newest:
        for plan in PLANS:
            seen = inputs(table, day, plan)
            assert all(k <= seen.at for k in seen.known["known_at"].to_list()), (day, plan)
            ahead = seen.known.filter(
                pl.col("series").is_in(["omie_price_es", "omie_price_pt", "esios_price_es"])
                & (pl.col("delivery_day") > day)
            )
            assert ahead.is_empty(), (day, plan)
        day += timedelta(days=29)
