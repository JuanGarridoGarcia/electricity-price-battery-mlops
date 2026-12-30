"""T-111: guard of D-016. The system works in polars; pandas is only a dependency of other
libraries (MLflow, scikit-learn), never imported by the project's code, except the one
future function that hands data to a model (listed here when it exists)."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
# Modules allowed to import pandas: the model-input function of D-016, once written.
ALLOWED: set[str] = set()


def pandas_importers(root: Path) -> set[str]:
    found = set()
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n == "pandas" or n.startswith("pandas.") for n in names):
                found.add(str(path.relative_to(root)))
    return found


# T-111
def test_t111_no_module_of_src_imports_pandas() -> None:
    assert pandas_importers(SRC) == ALLOWED


# T-111
def test_t111_the_guard_sees_every_way_of_importing_pandas(tmp_path: Path) -> None:
    for name, line in {
        "a.py": "import pandas as pd\n",
        "b.py": "from pandas import DataFrame\n",
        "c.py": "def f():\n    import pandas.api.types\n",
        "d.py": "import polars as pl\n",
    }.items():
        (tmp_path / name).write_text(line)
    assert pandas_importers(tmp_path) == {"a.py", "b.py", "c.py"}
