"""T-250: the AWS bootstrap of the daily flow (infra/bootstrap, D-075) passes its Terraform
tests with a mock provider: nothing is created and no AWS account is needed.

The assertions themselves are in infra/bootstrap/tests/bootstrap.tftest.hcl. This runs them
where Terraform is installed (the CI job `infra (terraform)`, or `make infra-test`) and is
skipped elsewhere.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP = ROOT / "infra" / "bootstrap"
RUNS = 5  # the `run` blocks of the test file


def _terraform(*arguments: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CHECKPOINT_DISABLE": "1", "TF_IN_AUTOMATION": "1"}
    return subprocess.run(
        ["terraform", *arguments, "-no-color"],
        cwd=BOOTSTRAP,
        capture_output=True,
        text=True,
        env=env,
        timeout=600,
        check=False,
    )


# T-250
@pytest.mark.skipif(shutil.which("terraform") is None, reason="terraform is not installed")
def test_t250_the_bootstrap_passes_its_terraform_tests() -> None:
    for step in (("fmt", "-check", "-recursive"), ("init", "-backend=false", "-input=false")):
        done = _terraform(*step)
        assert done.returncode == 0, done.stdout + done.stderr
    done = _terraform("validate")
    assert done.returncode == 0, done.stdout + done.stderr
    done = _terraform("test")
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(rf"\b{RUNS} passed, 0 failed\b", done.stdout), done.stdout


def test_t250_every_promise_of_d075_has_a_terraform_test() -> None:
    text = (BOOTSTRAP / "tests" / "bootstrap.tftest.hcl").read_text()
    runs = re.findall(r'^run "(\w+)"', text, flags=re.MULTILINE)
    assert len(runs) == RUNS
    for promise in (
        "block_public_acls",
        "AES256",
        '"Disabled"',
        "days_after_initiation == 1",
        "aws:SecureTransport",
        "ref:refs/heads/main",
        "93251195",
        "1482778982",
        "max_session_duration",
        "s3:DeleteObject",
        "include_credit",
        "FORECASTED 100",
        "expect_failures",
    ):
        assert promise in text, promise
