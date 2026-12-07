"""T-100: the naive baseline runs end to end on the real data (the "done when" of step
3.1). Needs the real clean and feature tables in DATA_DIR (`make data-pull`, `make
clean-data`, `make features`), so it runs with the network tests, outside the CI. The test
period is never run."""

import os
import time
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest.engine import load_data, run
from electricity_battery.backtest.periods import DIAGNOSTIC, VALIDATION, Period
from electricity_battery.backtest.recipes import NaiveDaily
from electricity_battery.clean.table import read_clean
from electricity_battery.features.labels import with_labels
from electricity_battery.ingest.tables import RawStore

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))


def independent_mae(
    features: pl.DataFrame, table: pl.DataFrame, plan: str, first: date, last: date
) -> float:
    """MAE of `price_lag1` against the final price, weighted by minutes, straight from the
    feature table: no engine code."""
    rows = with_labels(
        features.filter((pl.col("plan") == plan) & pl.col("delivery_day").is_between(first, last)),
        table,
    ).drop_nulls(["price_lag1", "target_price"])
    w = rows.get_column("resolution_min").cast(pl.Float64)
    error = (rows.get_column("price_lag1") - rows.get_column("target_price")).abs()
    return float((w * error).sum()) / float(w.sum())


# T-100
@pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data here: make features")
@pytest.mark.parametrize("period", [VALIDATION, DIAGNOSTIC], ids=lambda p: p.name)
@pytest.mark.parametrize("plan", ["fallback", "official"])
def test_t100_the_naive_baseline_runs_end_to_end_on_the_real_data(
    tmp_path: Path, period: Period, plan: str
) -> None:
    store = RawStore(DATA)
    data = load_data(store)
    started = time.perf_counter()
    result = run(NaiveDaily(), data, plan, period.first, period.last, tmp_path, commit="t100")
    seconds = time.perf_counter() - started
    overall = result.summary["overall"]
    assert overall["days"] == len(period.days())
    assert overall["coverage"] >= 0.995
    assert result.summary["leak_audit"]["result"] == "passed"
    expected = independent_mae(
        pl.read_parquet(DATA / "features" / "features.parquet"),
        read_clean(store).table,
        plan,
        period.first,
        period.last,
    )
    assert overall["mae"] == pytest.approx(expected, rel=1e-6)
    if period is VALIDATION:
        assert seconds < 600
    assert not any("-test-" in p.name for p in tmp_path.iterdir())
