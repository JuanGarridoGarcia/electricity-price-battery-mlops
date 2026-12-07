"""T-90 (the periods of docs/backtest.md are the code's), T-91 (the commit of a run), T-102
(the make target) and T-101 (one implementation of
the backtest step, recipes that read no data, periods in one module)."""

import ast
import re
import subprocess
from pathlib import Path

from electricity_battery.backtest.engine import git_commit
from electricity_battery.backtest.periods import PERIODS

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
BACKTEST = SRC / "electricity_battery" / "backtest"
ENGINE = Path("src/electricity_battery/backtest/engine.py")
PERIODS_MODULE = Path("src/electricity_battery/backtest/periods.py")
# Modules that read data: a recipe must get its data only through fit and predict.
READERS = (
    "electricity_battery.clean",
    "electricity_battery.ingest",
    "electricity_battery.features.store",
    "electricity_battery.features.labels",
    "electricity_battery.store",
    "electricity_battery.backtest.engine",
)


def files_matching(pattern: str) -> set[Path]:
    found = re.compile(pattern)
    return {
        path.relative_to(ROOT)
        for path in SRC.rglob("*.py")
        if found.search(path.read_text(encoding="utf-8"))
    }


def imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
        elif isinstance(node, ast.Import):
            out.update(alias.name for alias in node.names)
    return out


# T-90
def test_t90_the_period_table_of_the_docs_is_the_code() -> None:
    text = (ROOT / "docs" / "backtest.md").read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| (\w+) \| (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d) \| ([\d,]+) \|", text, re.M
    )
    documented = {name: (first, last, int(n.replace(",", ""))) for name, first, last, n in rows}
    expected = {
        p.name: (p.first.isoformat(), p.last.isoformat(), len(p.days())) for p in PERIODS.values()
    }
    assert documented == expected


# T-101
def test_t101_one_step_and_only_the_engine_fits_and_predicts() -> None:
    assert files_matching(r"def forecast_day\b") == {ENGINE}
    assert files_matching(r"\brecipe\.fit\(") == {ENGINE}
    assert files_matching(r"\bmodel\.predict\(") == {ENGINE}


# T-101
def test_t101_recipes_read_no_data_on_their_own() -> None:
    recipe_modules = [
        p for p in BACKTEST.glob("*.py") if p.name not in {"engine.py", "__init__.py"}
    ]
    assert recipe_modules, "no recipe module found"
    for path in recipe_modules:
        bad = {m for m in imports(path) if m.startswith(READERS)}
        assert not bad, f"{path.name} imports {bad}"


# T-101
def test_t101_the_period_dates_live_in_one_module() -> None:
    for period in PERIODS.values():
        for day in (period.first, period.last):
            written = rf"date\({day.year}, {day.month}, {day.day}\)"
            assert files_matching(written) == {PERIODS_MODULE}, day


# T-91
def test_t91_the_commit_says_when_tracked_files_changed(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "a.txt").write_text("one")
    git("add", "a.txt")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "one")
    clean = git_commit(tmp_path)
    assert len(clean) == 40
    assert not clean.endswith("-dirty")
    (tmp_path / "a.txt").write_text("two")
    assert git_commit(tmp_path) == f"{clean}-dirty"
    assert git_commit(tmp_path / "nowhere") == "unknown"


# T-102
def test_t102_make_backtest_calls_the_command() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert "backtest: ##" in makefile
    assert "electricity-battery backtest --recipe $(RECIPE) --period $(PERIOD)" in makefile
