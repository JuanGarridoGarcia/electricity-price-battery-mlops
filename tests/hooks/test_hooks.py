"""T-20 and T-21: pre-commit blocks bad code and secrets.

Each case runs the real hooks of `.pre-commit-config.yaml` in a throwaway copy of the
repository (git files only, on a work branch), with one file staged. The copy uses the
project's environment as it is (UV_NO_SYNC), so nothing is installed and the real
environment is never changed. The first run takes about 30 s (pre-commit builds gitleaks
once per machine); later runs take seconds.

Fake secrets are made when the test runs, never written in the repository: written here,
gitleaks would block the commit of this very file.
"""

import os
import re
import secrets
import shutil
import string
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.hooks

# Hook names as pre-commit prints them.
RUFF_CHECK = "ruff check"
RUFF_FORMAT = "ruff format"
MYPY = "mypy"
LARGE_FILE = "check for added large files"
GITLEAKS = "Detect hardcoded secrets"

CLEAN_MODULE = '"""A clean module."""\n\nVALUE = 1\n'


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture(scope="session")
def mypy_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One mypy cache for every case: without it each case re-reads torch's types (~12 s)."""
    return tmp_path_factory.mktemp("mypy_cache")


@pytest.fixture(autouse=True)
def _shared_mypy_cache(mypy_cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MYPY_CACHE_DIR", str(mypy_cache))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A copy of the repository's git files in a new repository, on a work branch."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    copy = tmp_path / "repo"
    for name in listed:
        source = ROOT / name
        if source.is_file():
            target = copy / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    _git(copy, "init", "--quiet", "--initial-branch", "work")
    _git(copy, "config", "user.email", "test@example.invalid")
    _git(copy, "config", "user.name", "test")
    _git(copy, "add", "--all")
    _git(copy, "commit", "--quiet", "--no-verify", "--message", "base")
    return copy


def run_hooks(repo: Path, relative: str, content: str | bytes) -> tuple[int, dict[str, str]]:
    """Write and stage one file, run every hook on it; returns the exit code and each
    hook's result ("Passed", "Failed" or "Skipped")."""
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)
    _git(repo, "add", relative)
    env = {
        **os.environ,
        "UV_PROJECT_ENVIRONMENT": str(ROOT / ".venv"),
        "UV_NO_SYNC": "1",
        "NO_COLOR": "1",
    }
    result = subprocess.run(
        ["uv", "run", "--frozen", "pre-commit", "run", "--color", "never", "--files", relative],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    status = dict(re.findall(r"^(.+?)\.{3,}(?:\(.*?\))?(Passed|Failed|Skipped)$", output, re.M))
    return result.returncode, {name.strip(): value for name, value in status.items()}


# T-20
def test_a_clean_file_passes(repo: Path) -> None:
    code, status = run_hooks(repo, "src/electricity_battery/clean.py", CLEAN_MODULE)

    assert code == 0, status
    assert status[RUFF_CHECK] == status[RUFF_FORMAT] == status[MYPY] == "Passed"
    assert status[GITLEAKS] == "Passed"


def test_a_badly_formatted_file_is_blocked(repo: Path) -> None:
    code, status = run_hooks(repo, "src/electricity_battery/bad.py", '"""Bad."""\n\nVALUE=1\n')

    assert code != 0
    assert status[RUFF_FORMAT] == "Failed"


def test_a_lint_error_is_blocked(repo: Path) -> None:
    code, status = run_hooks(
        repo, "src/electricity_battery/bad.py", '"""Bad."""\n\nimport os\n\nVALUE = 1\n'
    )

    assert code != 0
    assert status[RUFF_CHECK] == "Failed"


def test_a_type_error_is_blocked(repo: Path) -> None:
    bad = '"""Bad."""\n\n\ndef half(x: int) -> int:\n    return x / 2\n'
    code, status = run_hooks(repo, "src/electricity_battery/bad.py", bad)

    assert code != 0
    assert status[MYPY] == "Failed"


def test_a_file_over_1_mb_is_blocked(repo: Path) -> None:
    code, status = run_hooks(repo, "notes/big.bin", bytes(1100 * 1024))

    assert code != 0
    assert status[LARGE_FILE] == "Failed"


# T-21
def test_an_env_example_with_empty_values_passes(repo: Path) -> None:
    code, status = run_hooks(repo, ".env.example", "ESIOS_API_TOKEN=\nENTSOE_API_TOKEN=\n")

    assert code == 0, status
    assert status[GITLEAKS] == "Passed"


def test_an_esios_shaped_token_is_blocked(repo: Path) -> None:
    content = f"ESIOS_API_TOKEN={secrets.token_hex(32)}\nENTSOE_API_TOKEN=\n"
    code, status = run_hooks(repo, ".env.example", content)

    assert code != 0
    assert status[GITLEAKS] == "Failed"


def test_an_entsoe_shaped_token_is_blocked(repo: Path) -> None:
    content = f"ESIOS_API_TOKEN=\nENTSOE_API_TOKEN={uuid.uuid4()}\n"
    code, status = run_hooks(repo, ".env.example", content)

    assert code != 0
    assert status[GITLEAKS] == "Failed"


def test_an_aws_key_is_blocked(repo: Path) -> None:
    body = "".join(secrets.choice(string.ascii_uppercase + "234567") for _ in range(16))
    content = f'"""Settings."""\n\nAWS_KEY = "AKIA{body}"\n'
    code, status = run_hooks(repo, "src/electricity_battery/settings.py", content)

    assert code != 0
    assert status[GITLEAKS] == "Failed"
