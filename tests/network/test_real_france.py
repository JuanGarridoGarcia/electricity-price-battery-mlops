"""T-335: the French features on the real validation year; T-336: docs/france.md says what
the saved ablation says (D-097).

Needs the real data in DATA_DIR (the French history from 2015: `make backfill FROM=2015-01-01
TO=... SOURCE=entsoe`, then the clean table) and, for T-336, the saved ablation
(`decision/france`, `make france`), so it runs with the network tests, outside the CI.
"""

import json
import re
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.battery import france
from electricity_battery.clean.table import read_clean
from electricity_battery.features.build import features
from electricity_battery.features.catalogue import FEATURES
from electricity_battery.ingest.tables import RawStore
from tests.network.test_real_models import DATA

pytestmark = pytest.mark.network
REPO = Path(__file__).resolve().parents[2]
FRANCE = [f.name for f in FEATURES if f.group == "france"]
RANGES = {  # physical ranges, wide on purpose
    "capacity_fr_es": (0.0, 6000.0),
    "capacity_es_fr": (0.0, 6000.0),
    "fr_nuclear_lag2_mean": (15000.0, 65000.0),
    "coupled_es_fr_lag1": (0.0, 1.0),
}


# T-335
@pytest.mark.skipif(not (DATA / "clean").exists(), reason="no real data here: make data-pull")
def test_t335_the_french_features_of_the_validation_year_are_there_and_plausible() -> None:
    table = read_clean(RawStore(DATA)).table
    if table.filter(pl.col("series") == "fr_price").is_empty():
        pytest.skip("no French history here: make backfill SOURCE=entsoe FROM=2015-01-01")
    first = date.fromordinal(VALIDATION.first.toordinal() - 1)  # decision days
    last = date.fromordinal(VALIDATION.last.toordinal() - 1)
    frame = features(table, first, last)
    for name in FRANCE:
        assert frame[name].null_count() < frame.height / 100, name
        assert not frame[name].is_nan().any(), name
    for name, (low, high) in RANGES.items():
        values = frame[name].drop_nulls()
        assert values.min() >= low, name  # type: ignore[operator]
        assert values.max() <= high, name  # type: ignore[operator]


def written(name: str) -> list[list[str]]:
    """The cells of the table after the mark `name` in docs/france.md."""
    text = (REPO / "docs" / "france.md").read_text(encoding="utf-8")
    found = re.search(rf"<!-- {name} -->\n\n((?:\|.*\n)+)", text)
    assert found is not None, name
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in found[1].splitlines()]
    return rows[2:]


# T-336
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t336_the_france_document_says_what_the_saved_ablation_says(plan: str) -> None:
    saved = DATA / "decision" / "france" / f"validation_{plan}" / "summary.json"
    if not saved.exists():
        pytest.skip("no France ablation here: make france")
    summary = json.loads(saved.read_text(encoding="utf-8"))
    assert summary["plan"] == plan
    assert summary["members"]["challenger"] == list(france.members(plan))
    assert written(f"france_{plan}") == france.cells(summary)
    assert written(f"lightgbm_{plan}") == [france.lightgbm_cells(summary)]
