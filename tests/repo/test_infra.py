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
RUNS = 5  # the `run` blocks of tests/bootstrap.tftest.hcl
CLOCK_RUNS = 3  # the `run` blocks of tests/clock.tftest.hcl (T-270)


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
    done = _terraform("test", "-filter=tests/bootstrap.tftest.hcl")
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(rf"\b{RUNS} passed, 0 failed\b", done.stdout), done.stdout


def test_t250_every_promise_of_d075_has_a_terraform_test() -> None:
    text = (BOOTSTRAP / "tests" / "bootstrap.tftest.hcl").read_text()  # T-250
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


# What AWS accepts in a tag key or value (IAM, S3 and Budgets agree): letters, numbers,
# spaces and _ . : / = + - @. The mock provider of the Terraform tests accepts anything
# (E-072).
TAG_TEXT = re.compile(r"[A-Za-z0-9 _.:/=+\-@]*")
TAG_BLOCK = re.compile(r"\btags\s*=\s*\{(?P<body>[^}]*)\}")
TAG_PAIR = re.compile(r'^\s*"?(?P<key>[^"=\s]+)"?\s*=\s*"(?P<value>[^"]*)"', re.MULTILINE)


def bad_tags(text: str) -> list[str]:
    """Tag keys and values in a Terraform file that AWS would refuse."""
    bad = []
    for block in TAG_BLOCK.finditer(text):
        for pair in TAG_PAIR.finditer(block["body"]):
            bad += [t for t in (pair["key"], pair["value"]) if not TAG_TEXT.fullmatch(t)]
    return bad


# T-250
def test_t250_every_tag_uses_only_what_aws_accepts() -> None:
    files = sorted(BOOTSTRAP.glob("*.tf"))
    tagged = [path for path in files if TAG_BLOCK.search(path.read_text())]
    assert tagged, "the bootstrap has no tags to check"
    for path in files:
        assert bad_tags(path.read_text()) == [], path.name
    # The rule on samples: the tag of E-072 is refused, its fix is accepted.
    assert bad_tags('tags = {\n  managed-by = "terraform (infra/bootstrap)"\n}') == [
        "terraform (infra/bootstrap)"
    ]
    assert bad_tags('tags = {\n  managed-by = "terraform infra/bootstrap"\n}') == []


# T-270
@pytest.mark.skipif(shutil.which("terraform") is None, reason="terraform is not installed")
def test_t270_the_clock_passes_its_terraform_tests() -> None:
    done = _terraform("init", "-backend=false", "-input=false")
    assert done.returncode == 0, done.stdout + done.stderr
    done = _terraform("test", "-filter=tests/clock.tftest.hcl")
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(rf"\b{CLOCK_RUNS} passed, 0 failed\b", done.stdout), done.stdout


def madrid_hours(text: str) -> dict[str, tuple[int, int]]:
    """The daily schedules of clock.tf: name -> (hour, minute) in Madrid time."""
    found = re.findall(
        r'^\s*"?([\w-]+)"?\s*=\s*\{ cron = "cron\((\d+) (\d+) \* \* \? \*\)"', text, re.M
    )
    return {name: (int(hour), int(minute)) for name, minute, hour in found}


# T-270
def test_t270_the_clock_fires_inside_the_slots_of_the_flow() -> None:
    from datetime import UTC, date, datetime, time
    from zoneinfo import ZoneInfo

    from electricity_battery.live import slots

    hours = madrid_hours((BOOTSTRAP / "clock.tf").read_text())
    assert set(hours) == {"morning", "morning-relief", "evening"}
    madrid = ZoneInfo("Europe/Madrid")
    # A winter day, a summer day and both clock-change days of 2027.
    for day in (date(2027, 1, 15), date(2027, 3, 28), date(2027, 7, 15), date(2027, 10, 31)):
        for name, (hour, minute) in hours.items():
            moment = datetime.combine(day, time(hour, minute), madrid).astimezone(UTC)
            want = slots.EVENING if name == "evening" else slots.MORNING
            assert slots.slot_at(moment) == want, (name, day)
    # Early enough: the morning before its first plan (10:00), the relief before the fallback's
    # last try, the evening once OMIE's prices are known.
    assert time(*hours["morning"]) < time(10, 0)
    assert time(*hours["morning-relief"]) < slots.FALLBACK_LAST_TRY
    assert time(*hours["evening"]) >= slots.EVENING_OPENS


# T-270
def test_t270_the_token_never_passes_through_terraform() -> None:
    text = "\n".join(path.read_text() for path in sorted(BOOTSTRAP.glob("*.tf")))
    assert "aws_ssm_parameter" not in text  # the parameter and its value are Juan's
    assert "github_pat_" not in text
    assert not re.search(r"variable\s+\"[^\"]*token", text)
    test = (BOOTSTRAP / "tests" / "clock.tftest.hcl").read_text()
    assert len(re.findall(r'^run "(\w+)"', test, flags=re.MULTILINE)) == CLOCK_RUNS
