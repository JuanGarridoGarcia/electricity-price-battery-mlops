"""T-17: the test catalogue (docs/tests.md) and the test code say the same thing.

Adapted from credit-risk-mlops (commit 78df326), tests/unit/test_catalogue.py (B6 there).

A test is marked in the code by a comment ``# T-NN`` just before its first function; the
functions that follow belong to it until the next marker. Each written row of the catalogue
names its functions as ``file::function`` in its last column; a row that names none must be
approved but not written yet ("to write"), and then no code may carry its marker. Every
test function of ``tests/`` is named in a row.
"""

import ast
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "docs" / "tests.md"
TEST_ID = r"T-\d{2,}"
MARKER = re.compile(rf"^# ({TEST_ID})\b", flags=re.MULTILINE)
ROW = re.compile(rf"^\| ({TEST_ID}) \|(.*)$", flags=re.MULTILINE)
REF = re.compile(r"`(tests/[\w/]+\.py)::(\w+)`")


def _markers(files: dict[str, str]) -> dict[str, set[str]]:
    """Test ID -> files where its marker is."""
    found: dict[str, set[str]] = defaultdict(set)
    for file, text in files.items():
        for test_id in MARKER.findall(text):
            found[test_id].add(file)
    return found


def _functions(text: str) -> set[str]:
    tree = ast.parse(text)
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def problems(catalogue: str, files: dict[str, str]) -> list[str]:
    """Every disagreement between the catalogue and the test files (file -> source)."""
    found: list[str] = []
    rows: dict[str, tuple[set[tuple[str, str]], str]] = {}
    for test_id, rest in ROW.findall(catalogue):
        if test_id in rows:
            found.append(f"{test_id} has two rows")
        rows[test_id] = (set(REF.findall(rest)), rest)
    markers = _markers(files)
    for test_id, (refs, rest) in rows.items():
        if not refs:
            if "to write" not in rest:
                found.append(f"{test_id} names no function and is not 'to write'")
            if test_id in markers:
                found.append(f"{test_id} is 'to write' but the code carries its marker")
            continue
        if markers.get(test_id, set()) != {file for file, _ in refs}:
            found.append(f"{test_id}: marker missing or in another file")
        for file, function in refs:
            if file not in files:
                found.append(f"{test_id} names {file}, which does not exist")
            elif function not in _functions(files[file]):
                found.append(f"{test_id} names {file}::{function}, which does not exist")
    for test_id in sorted(set(markers) - set(rows)):
        found.append(f"{test_id} is marked in the code but has no row")
    named = {f"{file}::{function}" for refs, _ in rows.values() for file, function in refs}
    for file, text in sorted(files.items()):
        for function in sorted(_functions(text)):
            if function.startswith("test_") and f"{file}::{function}" not in named:
                found.append(f"{file}::{function} is not in the catalogue")
    return found


# T-17
def test_catalogue_and_code_agree() -> None:
    files = {
        path.relative_to(ROOT).as_posix(): path.read_text()
        for path in sorted((ROOT / "tests").rglob("test_*.py"))
    }

    assert problems(CATALOGUE.read_text(), files) == []


def test_disagreements_are_detected() -> None:
    files = {
        "tests/unit/test_a.py": (
            "# T-01\ndef test_one():\n    pass\n\n\ndef test_orphan():\n    pass\n"
        ),
        "tests/unit/test_b.py": "# T-09\ndef test_two():\n    pass\n",
    }
    catalogue = (
        "| T-01 | One | Code | 1.1 | Written | `tests/unit/test_a.py::test_one` |\n"
        "| T-02 | Missing | Code | 1.1 | Written | `tests/unit/test_a.py::test_gone` |\n"
        "| T-03 | Later | Data | 2.1 | Approved, to write | |\n"
        "| T-04 | No function | Data | 2.1 | Written | |\n"
    )

    assert problems(catalogue, files) == [
        "T-02: marker missing or in another file",
        "T-02 names tests/unit/test_a.py::test_gone, which does not exist",
        "T-04 names no function and is not 'to write'",
        "T-09 is marked in the code but has no row",
        "tests/unit/test_a.py::test_orphan is not in the catalogue",
        "tests/unit/test_b.py::test_two is not in the catalogue",
    ]
