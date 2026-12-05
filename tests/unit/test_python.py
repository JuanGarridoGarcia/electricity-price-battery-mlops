"""T-18: the same Python version (3.14) everywhere it is fixed.

The places are the interpreter that runs the tests, `.python-version` (read by uv),
`requires-python` in `pyproject.toml` and the Python base image of the Dockerfile
(step 1.2).
"""

import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = "3.14"


def docker_python(dockerfile: str) -> str:
    """The minor version of the `python:` base image of a Dockerfile."""
    found = re.findall(r"^FROM python:(\d+\.\d+)\.\d+-", dockerfile, flags=re.MULTILINE)
    assert len(found) == 1, f"expected one python base image, found {found}"
    return str(found[0])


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
    found.add(docker_python((ROOT / "Dockerfile").read_text()))

    assert found == {EXPECTED}


def test_python_version_mismatch_is_detected() -> None:
    assert python_versions("3.13\n", ">=3.14,<3.15", "3.14") == {"3.13", "3.14"}
    with pytest.raises(AssertionError, match="several minors"):
        python_versions("3.14", ">=3.12,<3.15", "3.14")
    assert docker_python("FROM python:3.13.9-slim-trixie@sha256:ab AS base\n") == "3.13"
