"""T-193: the daily optimiser of step 4.1 (D-062) on the real history. Needs the real data
in DATA_DIR (`make data-pull`), so it runs with the network tests, outside the CI."""

import os
import shutil
import time
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.battery.optimiser import daily_maximum, plan_days
from electricity_battery.clean.table import build_clean
from electricity_battery.ingest.tables import RawStore

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))


# T-193
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_t193_the_real_maximum_to_the_cent_and_never_both_ways_at_once(tmp_path: Path) -> None:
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
    start = time.perf_counter()
    best = daily_maximum(prices)
    assert time.perf_counter() - start < 60  # 3,263 days in about 6 s on the cloud machine
    # D-037's figure with the hand-written matrix: 209.77 EUR/day over F0's 430 days.
    f0 = best.filter(pl.col("delivery_day").is_between(date(2025, 10, 1), date(2026, 12, 4)))
    assert f0.height == 430
    assert round(float(f0["euros"].to_numpy().mean()), 2) == pytest.approx(209.77, abs=0.005)
    # The lowest real price is -15 EUR/MWh, far above the -110 where both ways pay.
    days = plan_days(prices, prices).days
    assert days.height == best.height
    assert days["simultaneous_periods"].sum() == 0
    gap = (days["euros"] - days["max_euros"]).abs().to_numpy()
    assert gap.max() < 1e-6
