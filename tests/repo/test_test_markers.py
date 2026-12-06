"""T-55: network tests are marked and kept out of `make test` (reads the Makefile, which
the test image does not hold)."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


# T-55
def test_network_tests_are_marked_and_left_out_of_make_test() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    markers = config["tool"]["pytest"]["ini_options"]["markers"]
    assert any(m.startswith("network:") for m in markers)
    makefile = (ROOT / "Makefile").read_text()
    test_line = next(
        line
        for line in makefile.splitlines()
        if line.strip().startswith('$(UV) pytest -m "not integration')
    )
    assert "not network" in test_line
    assert "test-network:" in makefile
