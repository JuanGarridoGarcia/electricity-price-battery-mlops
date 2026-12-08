"""T-100: the naive baseline runs end to end on the real data (the "done when" of step
3.1). T-108: every baseline of step 3.2 reproduces its metrics and the results table of
docs/backtest.md. Needs the real clean and feature tables in DATA_DIR (`make data-pull`, `make
clean-data`, `make features`), so it runs with the network tests, outside the CI. The test
period is never run."""

import os
import re
import time
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest.engine import load_data, run
from electricity_battery.backtest.periods import DIAGNOSTIC, VALIDATION, Period
from electricity_battery.backtest.recipes import RECIPES, WEEKLY_DAYS, NaiveDaily
from electricity_battery.clean.table import read_clean
from electricity_battery.features.labels import with_labels
from electricity_battery.ingest.tables import RawStore

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOCS = Path(__file__).resolve().parents[2] / "docs" / "backtest.md"


def independent_mae(
    features: pl.DataFrame,
    table: pl.DataFrame,
    plan: str,
    first: date,
    last: date,
    forecast: pl.Expr | None = None,
) -> float:
    """MAE of `forecast` (default `price_lag1`) against the final price, weighted by
    minutes, straight from the feature table: no engine code."""
    rows = (
        with_labels(
            features.filter(
                (pl.col("plan") == plan) & pl.col("delivery_day").is_between(first, last)
            ),
            table,
        )
        .with_columns(forecast=forecast if forecast is not None else pl.col("price_lag1"))
        .drop_nulls(["forecast", "target_price"])
    )
    w = rows.get_column("resolution_min").cast(pl.Float64)
    error = (rows.get_column("forecast") - rows.get_column("target_price")).abs()
    return float((w * error).sum()) / float(w.sum())


POINT_FORECASTS = {
    "naive_daily": pl.col("price_lag1"),
    "naive_weekly": pl.col("price_lag7"),
    "naive_mixed": pl.when(pl.col("delivery_day").dt.weekday().is_in(list(WEEKLY_DAYS)))
    .then(pl.col("price_lag7"))
    .otherwise(pl.col("price_lag1")),
}


def documented_results() -> dict[tuple[str, str], list[str]]:
    """The results table of docs/backtest.md: (recipe, plan) to its figures as written."""
    rows = re.findall(r"^\| `(naive_\w+)` \| (fallback|official) \|(.*)\|$", DOCS.read_text(), re.M)
    return {(r, p): [c.strip() for c in cells.split("|")] for r, p, cells in rows}


def _fmt(value: object, percent: bool = False) -> str:
    if value is None:
        return "-"
    return f"{float(value):.1%}" if percent else f"{float(value):.2f}"  # type: ignore[arg-type]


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


# T-108
@pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data here: make features")
@pytest.mark.parametrize("plan", ["fallback", "official"])
@pytest.mark.parametrize("name", sorted(RECIPES))
def test_t108_the_baselines_reproduce_their_metrics_and_the_docs_table(
    tmp_path: Path, name: str, plan: str
) -> None:
    store = RawStore(DATA)
    data = load_data(store)
    recipe = RECIPES[name]
    first = run(
        recipe, data, plan, VALIDATION.first, VALIDATION.last, tmp_path / "a", commit="t108"
    )
    again = run(
        recipe, data, plan, VALIDATION.first, VALIDATION.last, tmp_path / "b", commit="t108"
    )
    overall = first.summary["overall"]
    assert again.summary["overall"] == overall
    assert first.summary["leak_audit"]["result"] == "passed"
    if name in POINT_FORECASTS:
        expected = independent_mae(
            pl.read_parquet(DATA / "features" / "features.parquet"),
            read_clean(store).table,
            plan,
            VALIDATION.first,
            VALIDATION.last,
            POINT_FORECASTS[name],
        )
        assert overall["mae"] == pytest.approx(expected, rel=1e-6)
    written = documented_results()[name, plan]
    assert written == [
        _fmt(overall["mae"]),
        _fmt(overall["rmse"]),
        _fmt(overall.get("pinball")),
        _fmt(overall.get("interval_80"), percent=True),
    ]
