"""T-89: the exploration notebook (step 2.5) takes the battery's euros from the package
(D-037), so the maximum it reports is the one tested; it carries no second optimiser."""

import json
from pathlib import Path

NOTEBOOK = Path(__file__).resolve().parents[2] / "analysis" / "f2" / "exploration.ipynb"


# T-89
def test_t89_the_notebook_uses_the_package_maximum_and_no_other_optimiser() -> None:
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    source = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    assert "from electricity_battery.battery.perfect import daily_maximum" in source
    for other in ("linprog", "highspy", "scipy.optimize", "cvxpy", "pulp"):
        assert other not in source, other
