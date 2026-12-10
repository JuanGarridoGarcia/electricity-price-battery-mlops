"""Step 4.3 on the real validation year (D-066): T-218 the regenerated forecast runs give
F3's MAE and the baselines give step 4.2's euros; T-211 euros recomputed from the stored
plans; T-219 docs/euros.md says what the runs say. Needs the real data and the forecast runs
in DATA_DIR (`make data-pull results-pull`), so it runs with the network tests, outside the
CI (about 2 minutes)."""

import json
import os
import re
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import compare
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.battery import baselines, euros
from electricity_battery.clean.table import read_clean
from electricity_battery.ingest.tables import RawStore

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOC = Path(__file__).resolve().parents[2] / "docs" / "euros.md"
SAVED = DATA / "decision" / "euros"

# MAE on validation measured in F3 (docs/backtest.md), EUR/MWh.
F3_MAE = {
    "official": {
        "lear_ensemble": 13.65,
        "lightgbm_from_2023": 11.69,
        "mlp_lear_inputs_from_2019": 12.26,
        "combination_classics": 12.02,
        "combination_with_mlp": 11.54,
    },
    "fallback": {
        "lear_from_2023": 16.69,
        "lightgbm_from_2019_weighted": 17.05,
        "mlp_extended_from_2019": 16.30,
        "combination_classics": 16.10,
        "combination_with_mlp": 15.67,
    },
}


def _runs_ready(plan: str) -> bool:
    try:
        for name in euros.FORECASTS[plan]:
            compare.latest_run(DATA / "backtests", name, plan, VALIDATION.name)
    except compare.CompareError:
        return False
    return True


needs_runs = pytest.mark.skipif(
    not (DATA / "clean").exists() or not _runs_ready("official"),
    reason="no real data or forecast runs here: make data-pull results-pull",
)


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return read_clean(RawStore(DATA)).table


def _saved(plan: str) -> dict:  # type: ignore[type-arg]
    path = SAVED / f"validation_{plan}" / "summary.json"
    if not path.exists():
        pytest.skip(f"no saved euro run for {plan}: make euros PLAN={plan}")
    return json.loads(path.read_text())  # type: ignore[no-any-return]


# T-218
@needs_runs
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t218_the_regenerated_runs_give_f3s_mae(plan: str) -> None:
    if not _runs_ready(plan):
        pytest.skip(f"the {plan} runs are not all here")
    for name, mae in F3_MAE[plan].items():
        folder = compare.latest_run(DATA / "backtests", name, plan, VALIDATION.name)
        summary = json.loads((folder / "summary.json").read_text())
        assert summary["overall"]["mae"] == pytest.approx(mae, abs=0.01), name


# T-218
@needs_runs
def test_t218_the_baselines_give_step_4_2s_euros(table: pl.DataFrame) -> None:
    saved = pl.read_parquet(SAVED / "validation_official" / "days.parquet")
    mine = saved.filter(pl.col("battery") == "reference")
    step_4_2 = baselines.run_baselines(table, VALIDATION.first, VALIDATION.last).days
    joined = mine.join(step_4_2, on=["strategy", "delivery_day"], suffix="_4_2")
    assert set(joined["strategy"]) == set(baselines.STRATEGIES)
    assert joined.height == len(baselines.STRATEGIES) * mine["delivery_day"].n_unique()
    assert (joined["euros"] - joined["euros_4_2"]).abs().to_numpy().max() < 0.005


# T-211
@needs_runs
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t211_real_plans_give_back_their_euros(plan: str) -> None:
    folder = SAVED / f"validation_{plan}"
    if not (folder / "summary.json").exists():
        pytest.skip(f"no saved euro run for {plan}")
    days = pl.read_parquet(folder / "days.parquet")
    again = euros.resettle(pl.read_parquet(folder / "plans.parquet"))
    keys = ["battery", "strategy", "delivery_day"]
    joined = days.join(again, on=keys, suffix="_again")
    assert joined.height == days.height
    assert (joined["euros"] - joined["euros_again"]).abs().to_numpy().max() < 0.005


def _numbers(cell: str) -> float:
    return float(re.sub(r"[^0-9.\-]", "", cell))


def _table_after(text: str, marker: str) -> list[list[str]]:
    """The rows of the first Markdown table after `marker` (header and rule left out)."""
    lines = text.split(marker, 1)[1].splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("|"))
    table = []
    for line in lines[first:]:
        if not line.startswith("|"):
            break
        table.append([c.strip() for c in line.strip().strip("|").split("|")])
    return table[2:]


# T-219
@needs_runs
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t219_the_docs_tables_say_what_the_runs_say(plan: str) -> None:
    summary = _saved(plan)
    text = DOC.read_text()
    rows = _table_after(text, f"<!-- euros {plan} -->")
    reference = {s["strategy"]: s for s in summary["strategies"] if s["battery"] == "reference"}
    mae = {m["strategy"]: m for m in summary["mae_and_euros"]}
    assert {r[0].strip("`") for r in rows} == set(reference)
    for row in rows:
        name = row[0].strip("`")
        assert _numbers(row[1]) == pytest.approx(reference[name]["euros_per_day"], abs=0.01)
        assert _numbers(row[2]) == pytest.approx(100 * reference[name]["capture_rate"], abs=0.1)
        if name in mae:
            assert _numbers(row[3]) == pytest.approx(mae[name]["mae"], abs=0.01)
    pairs = _table_after(text, f"<!-- paired {plan} -->")
    stored = {(p["first"], p["second"]): p for p in summary["paired"]}
    assert pairs
    for row in pairs:
        pair = stored[(row[0].strip("`"), row[1].strip("`"))]
        low, high = (_numbers(x) for x in row[3].strip("[]").split(";"))
        assert _numbers(row[2]) == pytest.approx(pair["mean"], abs=0.01)
        assert (low, high) == pytest.approx((pair["low"], pair["high"]), abs=0.01)
