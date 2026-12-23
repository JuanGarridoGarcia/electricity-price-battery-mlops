"""T-64: the real history passes every critical rule; T-07: no value of the real history
is ever seen before its hour; T-85: the real feature table is complete and blind to the
future; T-89: the perfect-foresight maximum matches F0's figure. Needs the real data in DATA_DIR
(`make data-pull`, or a backfill), so it runs with the network tests, outside the CI.

It validates a copy of the raw tables, so the data folder's reports and quarantine stay
as they were."""

import os
import random
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.battery.perfect import daily_maximum
from electricity_battery.clean.calendar import calendar_frame
from electricity_battery.clean.query import PLANS, decision_time, inputs
from electricity_battery.clean.table import build_clean
from electricity_battery.features.build import features
from electricity_battery.features.catalogue import FEATURES
from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import (
    MADRID,
    day_end_utc,
    day_start_utc,
    days,
    market_resolution_minutes,
)
from electricity_battery.quality.validate import validate
from tests.unit.test_features import poisoned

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
    eve_11 = pl.col("delivery_day").dt.offset_by("-1d").cast(pl.Datetime("us")) + pl.duration(
        hours=11
    )
    latest_plan = eve_11.dt.replace_time_zone("Europe/Madrid").dt.convert_time_zone("UTC")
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


# T-85
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_t85_the_real_feature_table_is_complete_and_blind_to_the_future(tmp_path: Path) -> None:
    copy = tmp_path / "data"
    shutil.copytree(DATA / "raw", copy / "raw")
    if (DATA / "quality").exists():
        shutil.copytree(DATA / "quality", copy / "quality")
    table = build_clean(RawStore(copy)).table
    first = date(2019, 1, 1)  # REE's D+1 forecasts start in 2019
    newest = datetime.now(MADRID).date() - timedelta(days=2)
    frame = features(table, first, newest)

    # One row per period of the delivery day, for each plan.
    counts = frame.group_by("decision_day", "plan", "delivery_day").agg(
        pl.len(), pl.col("resolution_min").first()
    )
    expected = [
        int((day_end_utc(d) - day_start_utc(d)).total_seconds() // 60 // r)
        for d, r in zip(counts["delivery_day"], counts["resolution_min"], strict=True)
    ]
    assert counts["len"].to_list() == expected
    assert counts.height == 2 * ((newest - first).days + 1)
    assert all(
        r == market_resolution_minutes(d)
        for d, r in zip(counts["delivery_day"], counts["resolution_min"], strict=True)
    )

    # Empty only where docs/features.md says so: the D+1 forecasts in every fallback row,
    # and rarely a missing input (at most 1 row in 200 per feature; 1 in 100 for France, whose
    # history has more gaps and whose group is off in the base models, as in T-335).
    official_only = [f.name for f in FEATURES if f.plans == ("official",)]
    fallback = frame.filter(pl.col("plan") == "fallback")
    assert fallback.select(official_only).null_count().row(0) == (fallback.height,) * len(
        official_only
    )
    for f in FEATURES:
        rows = frame if f.name not in official_only else frame.filter(pl.col("plan") == "official")
        share = 100 if f.group == "france" else 200
        assert rows[f.name].null_count() <= rows.height // share, f.name
        if rows[f.name].dtype.is_float():
            assert not rows[f.name].is_nan().any(), f.name

    # Poison the future on 20 real days: no feature changes.
    pick = random.Random(85)  # noqa: S311 (a fixed sample of days, not a secret)
    for day in pick.sample(days(first, newest), 20):
        plan = pick.choice(sorted(PLANS))
        clean = features(table, day, day, (plan,))
        dirty = features(poisoned(table, decision_time(day, plan)), day, day, (plan,))
        assert [c for c in clean.columns if not clean[c].equals(dirty[c])] == [], (day, plan)


# T-89
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_t89_the_real_maximum_matches_the_f0_figure_and_covers_every_day(tmp_path: Path) -> None:
    copy = tmp_path / "data"
    shutil.copytree(DATA / "raw", copy / "raw")
    if (DATA / "quality").exists():
        shutil.copytree(DATA / "quality", copy / "quality")
    table = build_clean(RawStore(copy)).table
    prices = (
        table.filter(pl.col("series") == "omie_price_es")
        .sort("delivery_start", "revision")
        .unique(subset=["delivery_start"], keep="last")
        .select("delivery_day", "delivery_start", "resolution_min", price="value")
    )
    best = daily_maximum(prices)
    assert best["delivery_day"].to_list() == sorted(prices["delivery_day"].unique().to_list())
    # docs/battery.md, section 4: 209.8 EUR/day from 1 Oct 2025 to 4 Dec 2026, worked out
    # in F0 with other code (analysis/f0, scipy).
    f0 = best.filter(pl.col("delivery_day").is_between(date(2025, 10, 1), date(2026, 12, 4)))
    assert f0.height == 430
    assert f0["euros"].mean() == pytest.approx(209.8, rel=0.01)
