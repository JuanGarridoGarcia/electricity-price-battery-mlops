"""T-348 to T-350: destroying a set of the project in AWS and rehearsing it (infra/bootstrap:
destroy.sh, sweep.sh and rehearse.sh, D-101), against an `aws` and a `terraform` made for the
test: a folder is the bucket and every call is written down. No AWS account is needed."""

import json
import os
import re
import shutil
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP = ROOT / "infra" / "bootstrap"
ACCOUNT = "123456789012"
REAL = "electricity-battery"
COPY = "electricity-battery-rehearsal"
ADDRESS = "someone@example.com"

# The `aws` of the test. LEFT is a JSON of <search>: <what it finds>; LOSE makes the copy of
# the bucket miss a file or a few bytes; BROKEN names a search that fails.
AWS = """#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as calls:
    calls.write("aws " + " ".join(args) + "\\n")
root = pathlib.Path(os.environ["CLOUD"])
def folder(url):
    return root / url.removeprefix("s3://").strip("/")
if args[:2] == ["sts", "get-caller-identity"]:
    print("123456789012")
elif args[:2] == ["s3api", "head-object"]:
    if os.environ.get("BROKEN") == "head-object":
        sys.exit("An error occurred (403) when calling the HeadObject operation: Forbidden")
    kept = root / args[args.index("--bucket") + 1] / args[args.index("--key") + 1]
    if not kept.is_file():
        sys.exit("An error occurred (404) when calling the HeadObject operation: Not Found")
elif args[:2] == ["s3", "sync"]:
    if os.environ.get("LOSE") == "all":
        sys.exit("fatal error: the connection was closed")
    if args[3].startswith("s3://"):  # from the real set to the copy
        if os.environ.get("BROKEN") == "copy":
            sys.exit("fatal error: the connection was closed")
        skip = shutil.ignore_patterns(args[args.index("--exclude") + 1].split("/")[0])
        shutil.copytree(folder(args[2]), folder(args[3]), dirs_exist_ok=True, ignore=skip)
        sys.exit()
    shutil.copytree(folder(args[2]), args[3], dirs_exist_ok=True)
    kept = pathlib.Path(args[3], "live", "registry.json")
    if os.environ.get("LOSE") == "file":
        kept.unlink()
    if os.environ.get("LOSE") == "bytes":
        kept.write_text("{")
elif args[:2] == ["s3", "ls"]:
    files = [f for f in folder(args[2]).rglob("*") if f.is_file()]
    print(f"Total Objects: {len(files)}")
    print(f"   Total Size: {sum(f.stat().st_size for f in files)}")
elif args[:2] == ["s3", "rm"]:
    for kept in folder(args[2]).iterdir():
        shutil.rmtree(kept)
else:
    if os.environ.get("BROKEN") == args[1]:
        sys.exit("An error occurred (AccessDenied)")
    print(json.loads(os.environ.get("LEFT", "{}")).get(args[1], ""))
"""
TERRAFORM = """#!/usr/bin/env bash
if [[ "$1" == version ]]; then echo '{ "terraform_version": "1.17.3" }'; exit; fi
echo "terraform $*" >> "$CALLS"
if [[ "$1" == "${TERRAFORM_FAILS:-}" ]]; then exit 1; fi
if [[ "$1" == plan && "$*" == *-detailed-exitcode* ]]; then
  seen="$(grep -c -- -detailed-exitcode "$CALLS")"
  if [[ "$seen" == "${CHANGES_IN_PLAN:-}" ]]; then exit 2; fi
fi
if [[ "$1" == init && "$*" =~ -migrate-state.*bucket=([a-z0-9-]+) ]]; then
  mkdir -p "$CLOUD/${BASH_REMATCH[1]}/terraform"
  echo '{"version": 4}' > "$CLOUD/${BASH_REMATCH[1]}/terraform/bootstrap.tfstate"
fi
"""
# The `accept.sh` of the test: what the real one checks is in tests/unit/test_acceptance.py.
ACCEPT = """#!/usr/bin/env bash
echo "accept $*" >> "$CALLS"
exit "${ACCEPT_CODE:-0}"
"""


@dataclass
class Cloud:
    """A folder playing the account, with the state of `name` in its bucket."""

    home: Path
    env: dict[str, str]

    def bucket(self, name: str) -> Path:
        return self.home / "cloud" / f"{name}-state-{ACCOUNT}"

    def files(self, name: str) -> int:
        return sum(1 for path in self.bucket(name).rglob("*") if path.is_file())

    def calls(self) -> list[str]:
        path = self.home / "calls"
        return path.read_text().splitlines() if path.is_file() else []

    def backups(self) -> list[Path]:
        return sorted((self.home / "backups").glob("*.tar.gz"))

    def run(
        self, script: str, *arguments: str, typed: str = "", **extra: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.home / "bootstrap" / script), *arguments],
            input=typed,
            capture_output=True,
            text=True,
            env={**self.env, **extra},
            timeout=60,
            check=False,
        )

    def deleted(self) -> list[str]:
        """The calls that delete something."""
        return [c for c in self.calls() if c.startswith(("aws s3 rm", "terraform apply"))]


@pytest.fixture
def cloud(tmp_path: Path) -> Cloud:
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, text in (("aws", AWS), ("terraform", TERRAFORM)):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    # A copy of the scripts: they write Terraform's `backend.tf` next to them.
    (tmp_path / "bootstrap").mkdir()
    for script in BOOTSTRAP.glob("*.sh"):
        (tmp_path / "bootstrap" / script.name).write_text(script.read_text())
        (tmp_path / "bootstrap" / script.name).chmod(0o755)
    (tmp_path / "backups").mkdir()
    env = {
        "PATH": f"{tools}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "CALLS": str(tmp_path / "calls"),
        "CLOUD": str(tmp_path / "cloud"),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "TF_DATA_DIR": str(tmp_path / "tfdata"),
    }
    made = Cloud(tmp_path, env)
    for name in (REAL, COPY):
        for path, text in (
            ("terraform/bootstrap.tfstate", '{"version": 4}'),
            ("live/registry.json", '{"champion": 3}'),
            ("raw/prices of the day/año.csv", "hour,price\n"),
        ):
            (made.bucket(name) / path).parent.mkdir(parents=True, exist_ok=True)
            (made.bucket(name) / path).write_text(text)
    return made


# T-348
def test_t348_a_copy_is_saved_and_checked_before_anything_is_deleted(cloud: Cloud) -> None:
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.files(COPY) == 0
    assert cloud.files(REAL) == 3  # the live system is not touched
    (backup,) = cloud.backups()
    with tarfile.open(backup) as archive:
        kept = {m.name.removeprefix("./") for m in archive.getmembers() if m.isfile()}
        registry = archive.extractfile("./live/registry.json")
        assert registry is not None
        assert registry.read() == b'{"champion": 3}'
    assert kept == {
        "terraform/bootstrap.tfstate",
        "live/registry.json",
        "raw/prices of the day/año.csv",
    }
    # In this order: the copy, Terraform's state out of the bucket, the plan, the emptying,
    # the destruction of what was planned, the sweep.
    order = [
        next(i for i, call in enumerate(cloud.calls()) if call.startswith(start))
        for start in (
            "aws s3 sync",
            "aws s3 ls",
            "terraform init -input=false -migrate-state",
            "terraform plan -destroy",
            "aws s3 rm",
            "terraform apply",
            "aws resourcegroupstaggingapi",
        )
    ]
    assert order == sorted(order)
    plan = next(call for call in cloud.calls() if call.startswith("terraform plan"))
    assert "-var copy=rehearsal" in plan


# T-348
@pytest.mark.parametrize("lose", ["all", "file", "bytes"])
def test_t348_a_bad_copy_deletes_nothing(cloud: Cloud, lose: str) -> None:
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n", LOSE=lose)
    assert done.returncode != 0
    assert cloud.deleted() == []
    assert cloud.files(COPY) == 3


# T-348
def test_t348_a_copy_that_cannot_be_written_deletes_nothing(cloud: Cloud) -> None:
    done = cloud.run(
        "destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n", BACKUP_DIR=str(cloud.home / "missing")
    )
    assert done.returncode != 0
    assert "Nothing was deleted" in done.stdout
    assert cloud.deleted() == []


# T-348
@pytest.mark.parametrize("typed", ["", "yes\n", "rehearsal\n", f"{REAL}\n", f"{COPY}x\n"])
def test_t348_only_the_exact_name_goes_on(cloud: Cloud, typed: str) -> None:
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=typed)
    assert done.returncode != 0
    assert "Stopped: nothing was deleted" in done.stdout
    assert cloud.deleted() == []
    assert cloud.files(COPY) == 3


# T-348
def test_t348_the_live_system_needs_its_own_option(cloud: Cloud) -> None:
    done = cloud.run("destroy.sh", REAL, ADDRESS, typed=f"{REAL}\n")
    assert done.returncode != 0
    assert "--real" in done.stdout
    assert cloud.calls() == []  # it did not even look
    # With it, the name is still asked for, with a warning.
    done = cloud.run("destroy.sh", REAL, ADDRESS, "--real", typed="yes\n")
    assert done.returncode != 0
    assert "LIVE SYSTEM" in done.stdout
    assert cloud.deleted() == []
    done = cloud.run("destroy.sh", REAL, ADDRESS, "--real", typed=f"{REAL}\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.files(REAL) == 0
    assert cloud.files(COPY) == 3


# T-348
@pytest.mark.parametrize(
    "arguments", [(), (COPY,), ("other-project", ADDRESS), (f"{REAL}-*", ADDRESS)]
)
def test_t348_a_name_that_is_not_of_the_project_is_refused(
    cloud: Cloud, arguments: tuple[str, ...]
) -> None:
    done = cloud.run("destroy.sh", *arguments, typed="x\n")
    assert done.returncode == 2
    assert cloud.calls() == []


# T-348
def test_t348_a_plan_that_fails_deletes_nothing(cloud: Cloud) -> None:
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n", TERRAFORM_FAILS="plan")
    assert done.returncode != 0
    assert cloud.deleted() == []
    assert cloud.files(COPY) == 3


# T-348
@pytest.mark.parametrize("script", ["destroy.sh", "bootstrap.sh"])
def test_t348_a_bucket_that_cannot_be_read_is_not_a_missing_one(cloud: Cloud, script: str) -> None:
    """E-102: creating on top of a set that is there would be as bad as deleting it."""
    first = (COPY, ADDRESS) if script == "destroy.sh" else (ADDRESS, "rehearsal")
    done = cloud.run(script, *first, typed=f"yes\n{COPY}\n", BROKEN="head-object")
    assert done.returncode != 0
    assert "(403)" in done.stderr
    assert not [call for call in cloud.calls() if call.startswith("terraform")]


# T-348
def test_t348_stopping_half_way_says_how_to_go_on(cloud: Cloud) -> None:
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n", TERRAFORM_FAILS="apply")
    assert done.returncode != 0
    assert "terraform destroy" in done.stdout
    assert len(cloud.backups()) == 1
    # The file that says what is left is still used: the folder keeps pointing at it.
    backend = (cloud.home / "bootstrap" / "backend.tf").read_text()
    assert f"{COPY}.tfstate" in backend


# T-349. One search for each kind of thing the bootstrap makes, by the operation it uses.
SEARCHES = {
    "get-resources": f"arn:aws:logs:eu-north-1:{ACCOUNT}:log-group:x",
    "list-buckets": f"{COPY}-state-{ACCOUNT}",
    "list-roles": f"{COPY}-daily",
    "list-functions": f"{COPY}-clock",
    "describe-log-groups": f"/aws/lambda/{COPY}-clock",
    "list-schedule-groups": COPY,
    "list-topics": f"arn:aws:sns:eu-north-1:{ACCOUNT}:{COPY}-alerts",
    "describe-alarms": f"{COPY}-clock-failed",
    "describe-budgets": f"{COPY}-monthly",
    "describe-parameters": f"/{COPY}/github-token",
}


# T-349
def test_t349_nothing_left_passes(cloud: Cloud) -> None:
    done = cloud.run("sweep.sh", COPY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Nothing left" in done.stdout
    asked = {call.split()[2] for call in cloud.calls()} - {"get-caller-identity"}
    assert asked == set(SEARCHES)


# T-349
@pytest.mark.parametrize("search", sorted(SEARCHES))
def test_t349_a_leftover_is_named_and_fails(cloud: Cloud, search: str) -> None:
    done = cloud.run("sweep.sh", COPY, LEFT=json.dumps({search: SEARCHES[search]}))
    assert done.returncode == 1
    assert SEARCHES[search] in done.stdout


# T-349
@pytest.mark.parametrize("search", sorted(SEARCHES))
def test_t349_a_search_that_fails_is_not_nothing_left(cloud: Cloud, search: str) -> None:
    done = cloud.run("sweep.sh", COPY, BROKEN=search)
    assert done.returncode not in (0, 1)
    assert "Nothing left" not in done.stdout


# T-349
def test_t349_destroying_ends_with_the_sweep(cloud: Cloud) -> None:
    left = json.dumps({"list-topics": SEARCHES["list-topics"]})
    done = cloud.run("destroy.sh", COPY, ADDRESS, typed=f"{COPY}\n", LEFT=left)
    assert done.returncode == 1
    assert SEARCHES["list-topics"] in done.stdout


# T-349
def test_t349_every_name_of_the_bootstrap_is_searched() -> None:
    """The names Terraform gives (`${local.name}-...`) are the ones the sweep looks for."""
    named = set()
    for path in BOOTSTRAP.glob("*.tf"):
        named |= set(re.findall(r'"[^"\n]*\$\{local\.name\}-([a-z-]+?)-?["$]', path.read_text()))
    assert {"state", "daily", "clock", "scheduler", "alerts", "monthly"} <= named
    sweep = (BOOTSTRAP / "sweep.sh").read_text()
    assert [name for name in sorted(named) if f"${{name}}-{name}" not in sweep] == []


@pytest.fixture
def only_real(cloud: Cloud) -> Cloud:
    """The account as it is before the rehearsal: only the real set."""
    shutil.rmtree(cloud.bucket(COPY))
    (cloud.home / "bootstrap" / "accept.sh").write_text(ACCEPT)
    return cloud


ANSWERS = f"yes\n{COPY}\n"


# T-350
def test_t350_the_rehearsal_creates_reads_destroys_and_leaves_the_real_set(
    only_real: Cloud,
) -> None:
    done = only_real.run("rehearse.sh", ADDRESS, typed=ANSWERS)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "The rehearsal passed" in done.stdout
    assert only_real.files(COPY) == 0
    assert only_real.files(REAL) == 3
    calls = only_real.calls()
    marks = [
        "-detailed-exitcode",  # the real set needs no change
        "-var copy=rehearsal",  # the copy is created
        f"s3://{COPY}-state-{ACCOUNT}/ --exclude terraform/*",  # with the state
        f"accept state --state s3://{COPY}-state-{ACCOUNT} --real s3://{REAL}-state-{ACCOUNT}",
        "plan -destroy",
        f"s3 rm s3://{COPY}-state-{ACCOUNT}/",
        "resourcegroupstaggingapi",  # the sweep
        "-detailed-exitcode",  # and the real set still needs none
    ]
    at = -1
    for mark in marks:
        at = next(i for i, call in enumerate(calls) if i > at and mark in call)
    # Nothing is ever applied to the real set, nor deleted from it.
    assert not [c for c in calls if c.startswith("aws s3 rm") and f"{REAL}-state" in c]
    assert [c for c in calls if c.startswith("terraform apply") and c.endswith("copy=")] == []


# T-350
def test_t350_a_real_set_that_needs_changes_is_not_rehearsed(only_real: Cloud) -> None:
    done = only_real.run("rehearse.sh", ADDRESS, typed=ANSWERS, CHANGES_IN_PLAN="1")
    assert done.returncode != 0
    assert not only_real.bucket(COPY).exists()
    assert only_real.deleted() == []


# T-350
@pytest.mark.parametrize(
    ("wrong", "said"),
    [
        ({"ACCEPT_CODE": "1"}, "reading the state"),
        ({"BROKEN": "copy"}, "copying the state"),
        ({"BROKEN": "list-topics"}, "destroying the copy"),
        ({"CHANGES_IN_PLAN": "2"}, "the real set needs changes"),
    ],
)
def test_t350_a_rehearsal_that_fails_says_why_and_still_destroys_the_copy(
    only_real: Cloud, wrong: dict[str, str], said: str
) -> None:
    done = only_real.run("rehearse.sh", ADDRESS, typed=ANSWERS, **wrong)
    assert done.returncode == 1, done.stdout + done.stderr
    assert f"  - {said}" in done.stdout
    assert "The rehearsal passed" not in done.stdout
    assert only_real.files(COPY) == 0
    assert only_real.files(REAL) == 3
