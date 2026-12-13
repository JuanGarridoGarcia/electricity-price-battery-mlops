"""T-194: the battery problem has one formulation in the package (D-062) and the battery's
figures live in one place (D-009)."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "electricity_battery"
OPTIMISER = SRC / "battery" / "optimiser.py"
MODEL = SRC / "battery" / "model.py"
OTHER_SOLVERS = ("linprog", "scipy.optimize", "cvxpy", "pulp", "pyomo", "a_matrix_", "HighsLp")
# Names the battery's figures had or could have; only model.py may give them a value.
FIGURES = {"POWER", "ENERGY", "ROUND_TRIP", "ETA", "DEGRADATION", "CYCLES", "SALES_TAX"}


def sources() -> dict[Path, str]:
    return {path: path.read_text(encoding="utf-8") for path in sorted(SRC.rglob("*.py"))}


# T-194
def test_t194_one_formulation_of_the_battery_problem() -> None:
    for path, text in sources().items():
        for other in OTHER_SOLVERS:
            assert other not in text, f"{path.name}: {other}"
        if path != OPTIMISER:
            assert "highspy" not in text, f"{path.name} solves the battery problem again"


# T-194
def test_t194_the_battery_figures_are_given_only_in_the_model() -> None:
    for path, text in sources().items():
        if path == MODEL:
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in FIGURES:
                        # an alias of the model's value is fine, a number is not
                        assert not isinstance(node.value, ast.Constant), f"{path.name}: {target.id}"
