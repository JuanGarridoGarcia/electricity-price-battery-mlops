"""T-86: one implementation of the features. Only the feature module asks the clean table
for many hours at once, and nothing else builds features: the backtest and the daily
command both go through `features.build.features` (the command is checked with a spy in
tests/unit/test_features.py)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
QUERY = Path("src/electricity_battery/clean/query.py")
BUILD = Path("src/electricity_battery/features/build.py")
STORE = Path("src/electricity_battery/features/store.py")


def using(pattern: str) -> set[Path]:
    found = re.compile(pattern)
    return {
        path.relative_to(ROOT)
        for path in SRC.rglob("*.py")
        if found.search(path.read_text(encoding="utf-8"))
    }


# T-86
def test_t86_only_the_feature_module_asks_for_many_hours_at_once() -> None:
    assert using(r"\bas_of_many\b") == {QUERY, BUILD}


# T-86
def test_t86_only_the_feature_store_calls_the_feature_builder() -> None:
    assert using(r"features\.build import") == {STORE}
    # The lag and window logic lives in one module.
    assert using(r"def _same_period\b") == {BUILD}
