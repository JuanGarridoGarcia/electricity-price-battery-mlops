"""T-55: unit tests cannot use the network; network tests are marked and kept apart."""

import tomllib
import urllib.request
from pathlib import Path

import pytest

from tests.unit.conftest import NetworkUsedError

ROOT = Path(__file__).resolve().parents[2]


# T-55
def test_unit_tests_cannot_reach_the_network() -> None:
    with pytest.raises(NetworkUsedError, match="must not use the network"):
        urllib.request.urlopen("https://www.omie.es/", timeout=5)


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
