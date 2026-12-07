"""T-70: the clean table is filtered by knowledge time in one place only, the query module,
so the backtest and the daily run cannot see different things."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QUERY = Path("src/electricity_battery/clean/query.py")
# A comparison on the knowledge time column, written in any spacing.
COMPARISON = re.compile(r"""col\(\s*["']known_at["']\s*\)\s*(<=|<|>=|>)""")


# T-70
def test_t70_only_the_query_module_compares_knowledge_times() -> None:
    found = {
        path.relative_to(ROOT)
        for path in (ROOT / "src").rglob("*.py")
        if COMPARISON.search(path.read_text(encoding="utf-8"))
    }
    assert found == {QUERY}
