"""T-355: the real `accept.sh` prepares itself from nothing (E-104).

What its commands check is in tests/unit/test_acceptance.py. This one needs the network (uv and
Python come from it), so `make test` leaves it out; the CI runs it in the job of Terraform.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = ("snapshot", "fence", "state", "cost")
WRONG_UV = '#!/bin/sh\necho "this uv belongs to the machine, not to the project" >&2\nexit 1\n'


class Clone:
    """A copy of the repository on a machine with another uv, and an empty folder to prepare."""

    def __init__(self, folder: Path) -> None:
        self.root = folder / "clone"
        self.place = folder / "accept"
        self.machine = folder / "bin"
        for name in ("infra/bootstrap", "src"):
            shutil.copytree(
                ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__")
            )
        for name in ("pyproject.toml", ".python-version", "README.md", "LICENSE"):
            shutil.copy(ROOT / name, self.root / name)
        self.machine.mkdir()
        (self.machine / "uv").write_text(WRONG_UV)
        (self.machine / "uv").chmod(0o755)

    def accept(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH")}
        env |= {"ACCEPT_DIR": str(self.place), "PATH": f"{self.machine}:{env['PATH']}"}
        return subprocess.run(
            [self.root / "infra" / "bootstrap" / "accept.sh", *arguments],
            capture_output=True,
            text=True,
            env=env,
            timeout=300,
            check=False,
        )


# T-355
@pytest.mark.network
def test_t355_accept_prepares_itself_from_nothing(tmp_path: Path) -> None:
    clone = Clone(tmp_path)
    for command in COMMANDS:
        done = clone.accept(command, "--help")
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"acceptance {command}" in done.stdout

    # A preparation cut half-way: Python is there and the package is not.
    package = next((clone.place / "env" / "lib").glob("python*/site-packages"))
    left_out = list(package.glob("electricity_battery*"))
    assert left_out
    for path in left_out:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    done = clone.accept("cost", "--help")
    assert done.returncode == 0, done.stdout + done.stderr

    # A `git pull` that changes the code counts at once.
    code = clone.root / "src" / "electricity_battery" / "live" / "acceptance.py"
    code.write_text('print("the new code")\n')
    done = clone.accept("cost", "--help")
    assert done.stdout.strip() == "the new code", done.stdout + done.stderr
