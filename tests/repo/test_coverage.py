"""Coverage of the tests (D-049): two floors, the total and the lines each pull request
changes (T-125, T-126), and every exception explained (T-127)."""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
MINIMUM = 90  # both floors; lowering either is a reviewed decision (like T-26)
PRAGMA = re.compile(r"#\s*pragma:\s*no cover(.*)$")


def make_variable(makefile: str, name: str) -> str:
    line = next(line for line in makefile.splitlines() if re.match(rf"{name}\s*[:?]?=", line))
    return line.split("=", 1)[1].strip()


def target_lines(makefile: str, target: str) -> list[str]:
    lines = makefile.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{target}:"))
    body = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        body.append(line.strip())
    return [lines[start], *body]


# T-125
def test_t125_the_total_floor_counts_branches_and_is_90() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]
    assert config["run"]["branch"] is True
    assert config["run"]["source"] == ["electricity_battery"]
    assert config["report"]["fail_under"] == MINIMUM
    makefile = (ROOT / "Makefile").read_text()
    test = " ".join(target_lines(makefile, "test"))
    assert "--cov " in test
    assert "--cov-report=xml" in test


# T-125
def test_t125_the_new_code_floor_is_90_against_main() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert make_variable(makefile, "NEW_CODE_MINIMUM") == str(MINIMUM)
    assert make_variable(makefile, "COMPARE_BRANCH") == "origin/main"
    command = " ".join(target_lines(makefile, "coverage-new"))
    assert "diff-cover coverage.xml" in command
    assert "--compare-branch=$(COMPARE_BRANCH)" in command
    assert "--fail-under=$(NEW_CODE_MINIMUM)" in command
    check = target_lines(makefile, "check")[0]
    assert check.split("##")[0].split(":")[1].split() == ["lint", "test", "coverage-new"]


# T-125
def test_t125_the_ci_applies_both_floors_and_shows_them() -> None:
    workflow: dict[str, Any] = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    steps = workflow["jobs"]["tests"]["steps"]
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == 0  # diff-cover needs main in the clone
    runs = [str(s.get("run", "")) for s in steps]
    assert runs.index("make test") < runs.index("make coverage-new")
    summary = next(r for r in runs if "GITHUB_STEP_SUMMARY" in r)
    assert "coverage report --format=total" in summary
    assert "coverage-new.md" in summary


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)


def _coverage_new(folder: Path) -> subprocess.CompletedProcess[str]:
    """`make coverage-new` of this repository, run in `folder` against its branch main."""
    bin_dir = Path(sys.executable).parent
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(
        ["make", "-f", str(ROOT / "Makefile"), "coverage-new", "COMPARE_BRANCH=main", "UV="],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _measure(folder: Path, script: str) -> None:
    (folder / "use.py").write_text(script)
    for command in (["run", "--branch", "--source=pkg", "use.py"], ["xml", "-q"]):
        subprocess.run(
            [sys.executable, "-m", "coverage", *command],
            cwd=folder,
            check=True,
            capture_output=True,
        )


# T-126
def test_t126_a_change_with_half_its_lines_tested_fails_the_new_code_floor(
    tmp_path: Path,
) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/__init__.py").write_text("")
    (tmp_path / ".gitignore").write_text(".coverage\ncoverage.xml\ncoverage-new.md\nuse.py\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "change")
    # Six new lines: f (2) is tested, g (4) only has its def line run at import.
    (tmp_path / "pkg/mod.py").write_text(
        "def f(x):\n    return x + 1\n\n\ndef g(x):\n    y = x * 2\n    y = y - 1\n    return y\n"
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "change")

    _measure(tmp_path, "from pkg.mod import f\nf(1)\n")
    half = _coverage_new(tmp_path)
    assert half.returncode != 0, half.stdout + half.stderr
    assert "Coverage: 50%" in half.stdout
    assert "Missing lines 6-8" in half.stdout

    _measure(tmp_path, "from pkg.mod import f, g\nf(1)\ng(1)\n")
    full = _coverage_new(tmp_path)
    assert full.returncode == 0, full.stdout + full.stderr
    assert "Coverage: 100%" in full.stdout
    assert (tmp_path / "coverage-new.md").exists()


def pragma_problems(root: Path) -> list[str]:
    """Every `# pragma: no cover` must give its reason in brackets on the same line."""
    problems = []
    for path in sorted(root.rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            found = PRAGMA.search(line)
            if found and not re.match(r"\s*\(\s*\S.*\)\s*$", found.group(1)):
                problems.append(f"{path.relative_to(root)}:{number}")
    return problems


# T-127
def test_t127_every_coverage_exception_gives_its_reason() -> None:
    assert pragma_problems(SRC) == []
    exclusions = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]["report"][
        "exclude_also"
    ]
    stub = "    def name(self) -> str: ..."
    assert any(re.search(pattern, stub) for pattern in exclusions)
    assert any(re.search(pattern, "        ...") for pattern in exclusions)


# T-127
def test_t127_a_bare_pragma_is_detected(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(
        "x = 1  # pragma: no cover\n"
        "y = 2  # pragma: no cover ()\n"
        "z = 3  # pragma: no cover (a damaged file)\n"
    )
    assert pragma_problems(tmp_path) == ["a.py:1", "a.py:2"]
