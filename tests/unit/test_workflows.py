"""T-31 to T-35: the CI and the supply-chain rules of step 1.3 (D-020, D-021), in code.

Each test checks the real files and, on a small sample, that its rule can fail.
"""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$", flags=re.MULTILINE)
PINNED_ACTION = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"#\s*v\d+(\.\d+)*")
# A whole word that names a registry image: owner/name:tag, optionally @sha256:digest.
IMAGE = re.compile(r"^[a-z0-9][a-z0-9.-]*(/[a-z0-9._-]+)+:[\w.-]+(@sha256:[0-9a-f]{64})?$")
PINNED_IMAGE = re.compile(r"@sha256:[0-9a-f]{64}$")
# The jobs the ruleset of main requires, by their exact names (T-34).
REQUIRED_JOBS = {
    "quality (lint, format, types, lock)",
    "tests (unit, repository, hooks)",
    "secrets (gitleaks, full history)",
    "docker (image, store, compose)",
}
MAX_TIMEOUT_MINUTES = 15
MAX_EXCEPTION_DAYS = 60


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text())
    return data


def triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    """The `on:` block; PyYAML reads the bare key `on` as the boolean True."""
    found: dict[str, Any] = workflow.get("on", workflow.get(True, {}))
    return found


def unpinned(text: str) -> list[str]:
    """Actions not pinned to a full commit with a version comment, and unpinned images."""
    problems = []
    for action, rest in USES.findall(text):
        if action.startswith("./"):
            continue
        if not PINNED_ACTION.match(action) or not VERSION_COMMENT.search(rest):
            problems.append(action)
    for line in text.splitlines():
        if "uses:" in line or line.strip().startswith("#"):
            continue
        for word in line.split():
            if IMAGE.match(word) and not PINNED_IMAGE.search(word):
                problems.append(word)
    return problems


def privilege_problems(workflow: dict[Any, Any]) -> list[str]:
    problems = []
    if workflow.get("permissions") != {"contents": "read"}:
        problems.append("top-level permissions are not 'contents: read'")
    if "pull_request_target" in triggers(workflow):
        problems.append("uses pull_request_target")
    for name, job in workflow.get("jobs", {}).items():
        permissions = job.get("permissions", {})
        if permissions == "write-all" or (
            isinstance(permissions, dict) and "write" in permissions.values()
        ):
            problems.append(f"job {name} asks for write permissions")
    return problems


def exception_problems(entries: list[dict[str, Any]], today: date) -> list[str]:
    problems = []
    for entry in entries:
        vuln = entry.get("id", "?")
        if not str(entry.get("statement", "")).strip():
            problems.append(f"{vuln} has no reason")
        expiry = entry.get("expired_at")
        if not isinstance(expiry, date):
            problems.append(f"{vuln} has no expiry date")
        elif expiry > today + timedelta(days=MAX_EXCEPTION_DAYS):
            problems.append(f"{vuln} expires more than {MAX_EXCEPTION_DAYS} days ahead")
    return problems


def budget_problems(workflows: list[dict[str, Any]]) -> list[str]:
    problems = []
    names = set()
    for workflow in workflows:
        for key, job in workflow.get("jobs", {}).items():
            names.add(job.get("name", key))
            minutes = job.get("timeout-minutes")
            if not isinstance(minutes, int) or minutes > MAX_TIMEOUT_MINUTES:
                problems.append(f"job {key} has no timeout of at most {MAX_TIMEOUT_MINUTES}")
    for missing in sorted(REQUIRED_JOBS - names):
        problems.append(f"required job missing: {missing}")
    return problems


def dependabot_problems(config: dict[str, Any]) -> list[str]:
    updates = config.get("updates", [])
    problems = [
        f"no updates for {ecosystem}"
        for ecosystem in ("uv", "docker", "github-actions")
        if ecosystem not in {u.get("package-ecosystem") for u in updates}
    ]
    docker: dict[str, Any] = next(
        (u for u in updates if u.get("package-ecosystem") == "docker"), {}
    )
    python = [i for i in docker.get("ignore", []) if i.get("dependency-name") == "python"]
    blocked = {t for i in python for t in i.get("update-types", [])}
    if "version-update:semver-minor" not in blocked:
        problems.append("Dependabot may move Python to a new minor version")
    return problems


# T-31
def test_actions_and_images_are_pinned() -> None:
    assert WORKFLOWS
    for path in WORKFLOWS:
        assert unpinned(path.read_text()) == [], path.name


def test_unpinned_actions_and_images_are_detected() -> None:
    sample = (
        "steps:\n"
        f"  - uses: actions/checkout@{'a' * 40} # v7.0.1\n"
        "  - uses: actions/checkout@v7\n"
        f"  - uses: astral-sh/setup-uv@{'b' * 40}\n"
        "  - run: docker run --rm zricethezav/gitleaks:v8.30.0 git /repo\n"
    )

    assert unpinned(sample) == [
        "actions/checkout@v7",
        f"astral-sh/setup-uv@{'b' * 40}",
        "zricethezav/gitleaks:v8.30.0",
    ]


# T-32
def test_workflows_only_read_the_repository() -> None:
    for path in WORKFLOWS:
        assert privilege_problems(load(path)) == [], path.name


def test_privilege_problems_are_detected() -> None:
    sample = {
        "on": {"pull_request_target": None},
        "permissions": {"contents": "write"},
        "jobs": {"publish": {"permissions": {"packages": "write"}}},
    }

    assert privilege_problems(sample) == [
        "top-level permissions are not 'contents: read'",
        "uses pull_request_target",
        "job publish asks for write permissions",
    ]


# T-33
def test_trivy_exceptions_have_a_reason_and_a_near_expiry() -> None:
    entries: list[dict[str, Any]] = load(ROOT / ".trivyignore.yaml")["vulnerabilities"]
    today = datetime.now(UTC).date()

    assert entries
    assert exception_problems(entries, today) == []


def test_exception_problems_are_detected() -> None:
    today = date(2026, 12, 5)
    entries: list[dict[str, Any]] = [
        {"id": "CVE-1", "statement": "reason", "expired_at": date(2026, 12, 19)},
        {"id": "CVE-2", "statement": " ", "expired_at": date(2026, 12, 19)},
        {"id": "CVE-3", "statement": "reason"},
        {"id": "CVE-4", "statement": "reason", "expired_at": date(2027, 6, 1)},
    ]

    assert exception_problems(entries, today) == [
        "CVE-2 has no reason",
        "CVE-3 has no expiry date",
        "CVE-4 expires more than 60 days ahead",
    ]


# T-34
def test_jobs_have_a_timeout_and_the_required_names() -> None:
    assert budget_problems([load(path) for path in WORKFLOWS]) == []


def test_budget_problems_are_detected() -> None:
    sample = {
        "jobs": {
            "quality": {"name": "quality (lint, format, types, lock)", "timeout-minutes": 10},
            "tests": {"name": "tests (renamed)", "timeout-minutes": 30},
            "secrets": {"name": "secrets (gitleaks, full history)"},
            "docker": {"name": "docker (image, store, compose)", "timeout-minutes": 15},
        }
    }

    assert budget_problems([sample]) == [
        "job tests has no timeout of at most 15",
        "job secrets has no timeout of at most 15",
        "required job missing: tests (unit, repository, hooks)",
    ]


# T-35
def test_dependabot_covers_what_we_use() -> None:
    assert dependabot_problems(load(ROOT / ".github" / "dependabot.yml")) == []


def test_dependabot_problems_are_detected() -> None:
    sample = {"updates": [{"package-ecosystem": "uv"}, {"package-ecosystem": "docker"}]}

    assert dependabot_problems(sample) == [
        "no updates for github-actions",
        "Dependabot may move Python to a new minor version",
    ]
