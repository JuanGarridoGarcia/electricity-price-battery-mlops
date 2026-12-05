"""T-18: the same Python version (3.14) everywhere it is fixed.

The places are the interpreter that runs the tests, `.python-version` (read by uv) and
`requires-python` in `pyproject.toml`. The Docker base image joins them in step 1.2.
"""

import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = "3.14"


def python_versions(python_version_file: str, requires_python: str, running: str) -> set[str]:
    """The minor version each place allows, e.g. {"3.14"} when they agree."""
    pinned = python_version_file.strip()
    match = re.fullmatch(r">=(\d+\.\d+),<(\d+)\.(\d+)", requires_python.replace(" ", ""))
    assert match, f"requires-python should be a single minor version, got {requires_python!r}"
    lower, major, upper_minor = match.groups()
    assert f"{major}.{int(upper_minor) - 1}" == lower, f"{requires_python!r} spans several minors"
    return {pinned, lower, running}


# T-18
def test_python_version_is_the_same_everywhere() -> None:
    requires = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["requires-python"]
    running = f"{sys.version_info.major}.{sys.version_info.minor}"

    found = python_versions((ROOT / ".python-version").read_text(), requires, running)

    assert found == {EXPECTED}


def test_python_version_mismatch_is_detected() -> None:
    assert python_versions("3.13\n", ">=3.14,<3.15", "3.14") == {"3.13", "3.14"}
    with pytest.raises(AssertionError, match="several minors"):
        python_versions("3.14", ">=3.12,<3.15", "3.14")
