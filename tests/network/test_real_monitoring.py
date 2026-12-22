"""T-293, T-298 and T-301 on the real history: what the monitoring says of two years of the
champion (step 6.1).

Needs the clean and feature tables from 2023 and the champion's runs of validation and of
the test year in DATA_DIR (`make data-pull results-pull clean-data features`), so it runs
with the network tests, outside the CI (about 2 minutes). The test year only says how much a
healthy champion moves: nothing is chosen with it (D-069, D-086).
"""

import json
from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from electricity_battery.backtest.periods import TEST, VALIDATION, Period
from electricity_battery.clean.table import read_clean
from electricity_battery.features.store import features_path
from electricity_battery.ingest.tables import RawStore
from electricity_battery.live import commands
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import drift, limits, metrics
from electricity_battery.registry.forecaster import FORECASTERS, signature_columns
from tests.network.test_real_models import DATA

pytestmark = pytest.mark.network

SPEC = json.dumps(FORECASTERS["official"].as_dict(), sort_keys=True)


@pytest.fixture(scope="module")
def history(tmp_path_factory: pytest.TempPathFactory) -> pl.DataFrame:
    """The champion's two years, official plan, as the daily flow makes its reference."""
    if not (DATA / "clean").exists() or not (DATA / "backtests").exists():
        pytest.skip("no real data here: make data-pull results-pull clean-data")
    live = LiveStore(tmp_path_factory.mktemp("live"))
    commands.seed(live, DATA / "backtests")
    table = read_clean(RawStore(DATA)).table
    return limits.reference(live, table, "official", FORECASTERS["official"].name)


def of(history: pl.DataFrame, period: Period, strategy: str) -> pl.DataFrame:
    return history.filter(
        pl.col("strategy") == strategy, pl.col("delivery_day").is_between(period.first, period.last)
    )


# T-293
def test_t293_the_two_years_give_the_published_figures(history: pl.DataFrame) -> None:
    validation, test = (of(history, p, "official") for p in (VALIDATION, TEST))
    assert validation.height == test.height == 365
    for rows, euros, share in ((validation, 148.19, 0.942), (test, 203.60, 0.940)):
        assert rows["euros"].mean() == pytest.approx(euros, abs=0.01)
        assert sum(rows["euros"].to_list()) / sum(rows["max_euros"].to_list()) == pytest.approx(
            share, abs=0.001
        )
    ceiling = of(history, TEST, "perfect_foresight")["euros"].mean()
    assert ceiling == pytest.approx(216.59, abs=0.01)


# T-298
def test_t298_the_real_limits_tell_a_broken_model_from_a_healthy_one(
    history: pl.DataFrame,
) -> None:
    normal = limits.limits_of(history, "official", SPEC)
    print(normal["windows"])
    days = history["delivery_day"].unique().sort().to_list()
    # The broken model: from a day on, its forecast is "tomorrow like today".
    naive = history.filter(pl.col("strategy") == "naive").with_columns(strategy=pl.lit("official"))
    keep = history.filter(pl.col("strategy") == "mean7")
    healthy = pl.concat([keep, history.filter(pl.col("strategy") == "official")])
    broken = pl.concat([keep, naive.select(keep.columns)])

    def outside(daily: pl.DataFrame, end: date, size: int) -> bool:
        found = metrics.judge(metrics.window(daily, "official", end, size), normal)
        return bool(found["outside"])

    for size in metrics.WINDOWS:
        share = np.mean([outside(healthy, d, size) for d in days[27::3]])
        print(f"{size} days: healthy outside {share:.1%}")
        assert share <= 0.10
    steady = np.mean([outside(broken, d, 28) for d in days[27::3]])
    print(f"28 days: broken outside {steady:.1%}")
    assert steady >= 0.75
    waits = []
    for start in days[60:-40:20]:
        since = pl.col("delivery_day") >= start
        both = pl.concat([healthy.filter(~since), broken.filter(since)])
        seen = (k for k in range(40) if outside(both, start + timedelta(days=k), 7))
        waits.append(next(seen, 40) + 1)
    print(f"7 days: broken seen after {np.median(waits):.0f} days (median)")
    assert np.median(waits) <= 10


type Change = Callable[[np.ndarray], np.ndarray]
FAULTS: dict[str, tuple[str, Change, float | None]] = {
    "solar at zero": ("solar_fc", lambda x: x * 0, 0.8),
    "solar three hours late": ("solar_fc", lambda x: np.roll(x, 3, axis=1), 0.8),
    "prices three times as high": ("price_lag1", lambda x: x * 3, 0.8),
    "demand flat all day": (
        "demand_fc",
        lambda x: np.repeat(np.nanmean(x, axis=1, keepdims=True), 24, axis=1),
        0.7,
    ),
    # Moderate changes: measured for the report, not required.
    "demand 10 % higher": ("demand_fc", lambda x: x * 1.1, None),
    "wind 30 % higher": ("wind_fc", lambda x: x * 1.3, None),
}


@pytest.fixture(scope="module")
def tables() -> tuple[date, dict[str, drift.Cube]]:
    if not features_path(RawStore(DATA)).exists():
        pytest.skip("no real features here: make features FROM=2022-12-31 TO=2026-12-05")
    rows = pl.read_parquet(features_path(RawStore(DATA))).filter(pl.col("plan") == "official")
    names = {name for name, _, _ in FAULTS.values()}
    return drift.cubes(rows.filter(pl.col("delivery_day") >= drift.KNOWN_FROM), names)


# T-301
@pytest.mark.parametrize("fault", FAULTS)
def test_t301_real_inputs_with_a_fault_are_seen(
    tables: tuple[date, dict[str, drift.Cube]], fault: str
) -> None:
    first, cubes = tables
    name, change, share = FAULTS[fault]
    days = [TEST.last - timedelta(days=k * 24) for k in range(15)]  # the last year
    # Of the same length as the window, and lasting two and three weeks, by either.
    found: dict[str, list[bool]] = {"7 days": [], "28 days": [], "lasting": []}
    for day in days:
        end = (day - first).days + 1
        for age in (7, 14, 21, 28):
            cube = cubes[name].copy()
            cube[end - age : end] = change(cube[end - age : end])
            sizes = (age,) if age in metrics.WINDOWS else metrics.WINDOWS
            hits = [
                bool(drift._of_input(name, cube, first, [day], size)[0]["signal"]) for size in sizes
            ]
            found[f"{age} days" if age in metrics.WINDOWS else "lasting"].append(any(hits))
    for window, seen in found.items():
        print(f"{fault}, {window}: seen {np.mean(seen):.0%}")
        assert share is None or np.mean(seen) >= share, (fault, window)


# T-299
# T-300
def test_the_real_signature_is_measured_whole() -> None:
    if not features_path(RawStore(DATA)).exists():
        pytest.skip("no real features here")
    rows = pl.read_parquet(features_path(RawStore(DATA))).filter(pl.col("plan") == "official")
    schema = dict.fromkeys(signature_columns("official"), "")
    found = drift.signals(rows, "official", schema, [TEST.last])
    assert found.height == 24 * 2
    assert found["signal"].null_count() == 0
