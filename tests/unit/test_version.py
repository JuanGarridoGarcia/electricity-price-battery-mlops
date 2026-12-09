"""T-16: the package imports and its version has a single source of truth.

Adapted from credit-risk-mlops (commit 78df326), tests/unit/test_version.py (B1 there).
"""

import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

import electricity_battery

PYPROJECT = Path(__file__).parents[2] / "pyproject.toml"


# T-16
@pytest.mark.image
def test_package_version_matches_pyproject() -> None:
    declared = tomllib.loads(PYPROJECT.read_text())["project"]["version"]

    assert electricity_battery.__version__ == declared
    assert version("electricity-battery") == declared
