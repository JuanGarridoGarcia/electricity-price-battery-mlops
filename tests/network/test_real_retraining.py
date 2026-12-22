"""T-325: the tables of docs/retraining.md say what the saved results say, and T-326 on the
real validation run (step 6.3).

Needs the clean table, the champion's runs and `decision/retraining` in DATA_DIR (`make
data-pull results-pull clean-data`), so it runs with the network tests, outside the CI (about
2 minutes). Only validation is used to compare models; the two years of history are read as
the limits of the monitoring read them (D-069, D-095).
"""

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import polars as pl
import pytest

from electricity_battery.backtest.compare import latest_run
from electricity_battery.battery.baselines import actual_prices
from electricity_battery.clean.table import read_clean
from electricity_battery.ingest.tables import RawStore
from electricity_battery.live import commands
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import limits, profiles
from electricity_battery.registry.forecaster import FORECASTERS
from tests.network.test_real_models import DATA

pytestmark = pytest.mark.network
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    """The measurements, as they were made (`analysis/f6/retraining.py`)."""
    if not (DATA / "decision" / "retraining").exists():
        pytest.skip("no retraining results here: make results-pull")
    found = importlib.util.spec_from_file_location(
        "retraining", REPO / "analysis" / "f6" / "retraining.py"
    )
    assert found is not None
    assert found.loader is not None
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    return module


def written(name: str) -> list[list[str]]:
    """The cells of the table after the mark `name` in docs/retraining.md."""
    text = (REPO / "docs" / "retraining.md").read_text(encoding="utf-8")
    table = re.search(rf"<!-- {name} -->\n\n((?:\|.*\n)+)", text)
    assert table is not None, name
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in table[1].splitlines()]
    return rows[2:]


# T-325
def test_t325_the_training_table_says_what_the_forecasts_say(script: ModuleType) -> None:
    assert written("training") == [script.as_cells(row) for row in script.training(DATA)]


# T-325
def test_t325_the_other_tables_say_what_the_history_says(
    script: ModuleType, tmp_path: Path
) -> None:
    live = LiveStore(tmp_path)
    commands.seed(live, DATA / "backtests")
    table = read_clean(RawStore(DATA)).table
    official, fallback = (
        limits.reference(live, table, plan, FORECASTERS[plan].name, 182)
        for plan in ("official", "fallback")
    )
    assert written("switching") == [
        [name, str(days), script.signed(euros)]
        for name, days, euros in script.switching(official, fallback)
    ]
    assert written("limits") == [
        [kind, *map(str, counts)] for kind, *counts in script.ageing(official, fallback)
    ]


# T-325
# T-326
def test_t326_the_profiles_repeat_what_was_measured_on_validation(script: ModuleType) -> None:
    run = latest_run(DATA / "backtests", "combination_with_mlp", "official", "validation")
    forecast = pl.read_parquet(run / "predictions.parquet").select(
        *profiles.KEYS, price="prediction"
    )
    quarters = forecast.filter(pl.col("resolution_min") == 15)["delivery_day"]
    first, last = quarters.min(), quarters.max()
    table = read_clean(RawStore(DATA)).table
    past = profiles.past_from(first)  # type: ignore[arg-type]
    found = profiles.compare(forecast, actual_prices(table, past, last))  # type: ignore[arg-type]
    assert found.days == 61
    assert "nothing is chosen" in found.verdict
    assert found.champion == pytest.approx(159.34, abs=0.05)
    gains = {p.first: p for p, _ in found.rows}
    assert gains["daily"].mean == pytest.approx(0.38, abs=0.05)
    assert gains["recent"].mean == pytest.approx(1.15, abs=0.05)
    measured = {p.first for p, n in found.rows if n or p.first == profiles.FLAT}
    assert measured == {"no_profile", "daily", "recent"}
    assert written("profiles") == [
        [p.first, script.signed(p.mean), f"[{p.low:.2f}; {p.high:.2f}]"]
        for p, _ in found.rows
        if p.first in measured
    ]
