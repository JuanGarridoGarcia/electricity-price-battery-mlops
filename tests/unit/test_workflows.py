"""T-31 to T-35: the CI and the supply-chain rules of step 1.3 (D-020, D-021), in code; and
T-249 (with the workflow side of T-246): the rules of the daily flow (step 5.1, D-070, D-073).

Each test checks the real files and, on a small sample, that its rule can fail.
"""

import importlib.util
import re
import tomllib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from electricity_battery.live import slots

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$", flags=re.MULTILINE)
PINNED_ACTION = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"#\s*v\d+(\.\d+)*")
# A whole word that names a registry image: owner/name:tag, optionally @sha256:digest.
IMAGE = re.compile(r"^[a-z0-9][a-z0-9.-]*(/[a-z0-9._-]+)+:[\w.-]+(@sha256:[0-9a-f]{64})?$")
PINNED_IMAGE = re.compile(r"@sha256:[0-9a-f]{64}$")
# T-31's one exception (step 5.3, D-083): the project's image goes by its tag and is pulled by the
# digest it resolves to when the daily flow runs.
OWN_IMAGE = "ghcr.io/juangarridogarcia/electricity-price-battery-mlops:"
# The jobs the ruleset of main requires, by their exact names (T-34).
REQUIRED_JOBS = {
    "quality (lint, format, types, lock)",
    "tests (unit, repository, hooks)",
    "secrets (gitleaks, full history)",
    "docker (image, store, compose)",
}
MAX_TIMEOUT_MINUTES = 15
MAX_EXCEPTION_DAYS = 60
DAILY = "Daily flow"
# The exceptions to T-32 and T-34 approved on 11 Dec 2026, by workflow and job:
# OIDC login to AWS and one issue per problem; the weekly keepalive enables the workflow;
# the morning waits from about 09:35 for the 11:00 plan and its retries until 11:30.
# Approved on 22 Dec 2026: the job that publishes the public page (step 5.2, D-079).
WRITE_EXCEPTIONS = {
    (DAILY, "morning"): {"id-token", "issues"},
    (DAILY, "evening"): {"id-token", "issues"},
    (DAILY, "keepalive"): {"actions"},
    (DAILY, "publish"): {"pages", "id-token"},
    # Step 5.3 (D-082), approved on 22 Dec 2026: the job that publishes the image. In its own
    # workflow since D-104 (30 Dec 2026).
    ("CD", "publish"): {"packages"},
}
TIMEOUT_EXCEPTIONS = {(DAILY, "morning"): 150, (DAILY, "evening"): 60}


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
            own = word.startswith(OWN_IMAGE)
            if IMAGE.match(word) and not PINNED_IMAGE.search(word) and not own:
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
        allowed = WRITE_EXCEPTIONS.get((str(workflow.get("name")), name), set())
        if permissions == "write-all" or (
            isinstance(permissions, dict)
            and {scope for scope, level in permissions.items() if level == "write"} - allowed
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
            limit = TIMEOUT_EXCEPTIONS.get((str(workflow.get("name")), key), MAX_TIMEOUT_MINUTES)
            minutes = job.get("timeout-minutes")
            if not isinstance(minutes, int) or minutes > limit:
                problems.append(f"job {key} has no timeout of at most {limit}")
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


CRON_IN_IF = re.compile(r"github\.event\.schedule == '([^']+)'")
KEEPALIVE_CALL = "actions/workflows/$file/enable"


def with_crons() -> list[str]:
    """The workflows GitHub would turn off after 60 days without activity."""
    return sorted(path.name for path in WORKFLOWS if "schedule" in triggers(load(path)))


def crons_of(job: dict[str, Any]) -> list[str]:
    """The schedules a job of the daily workflow runs on, read from its `if:`."""
    return CRON_IN_IF.findall(str(job.get("if", "")))


def daily_problems(workflow: dict[str, Any]) -> list[str]:
    """T-249: the shape the daily flow relies on (D-073, D-074)."""
    problems = []
    on = triggers(workflow)
    schedule = [entry["cron"] for entry in on.get("schedule", [])]
    jobs = workflow.get("jobs", {})
    if "workflow_dispatch" not in on:
        problems.append("no manual run")
    for cron in schedule:
        minute, hour, _, _, weekday = cron.split()
        if minute == "0":
            problems.append(f"{cron} runs at minute 0")
        hours = [int(h) for h in hour.split(",")]
        if weekday == "*" and (len(hours) != 2 or hours[1] - hours[0] != 1):
            problems.append(f"{cron} does not name both UTC hours of a Madrid hour")
    used = [cron for job in jobs.values() for cron in crons_of(job)]
    for cron in sorted(set(schedule) ^ set(used)):
        problems.append(f"{cron} is scheduled but runs no job, or the reverse")
    if crons_of(jobs.get("morning", {})):
        problems.append("a cron of GitHub starts the morning: none ever came in time (D-078)")
    groups = []
    for name in ("morning", "evening"):
        job = jobs.get(name, {})
        concurrency = job.get("concurrency", {})
        groups.append(concurrency.get("group"))
        if concurrency.get("cancel-in-progress") is not False:
            problems.append(f"job {name} may cancel a run that holds the state")
        if f"inputs.slot == '{name}'" not in str(job.get("if", "")):
            problems.append(f"job {name} cannot be run by hand")
        if not str(job.get("if", "")).startswith("vars.AWS_ACCOUNT_ID != '' && ("):
            problems.append(f"job {name} runs before AWS is set up")
    if None in groups or len(set(groups)) != 1:
        problems.append("morning and evening do not share one concurrency group")
    keepalive = jobs.get("keepalive", {})
    calls = [str(step.get("run", "")) for step in keepalive.get("steps", [])]
    loop = next((c for c in calls if KEEPALIVE_CALL in c), "")
    kept = re.search(r"for file in (.+?); do", loop)
    if kept is None:
        problems.append("no weekly keepalive")
    elif sorted(kept[1].split()) != with_crons():
        problems.append(f"the keepalive does not cover the workflows with crons {with_crons()}")
    if any(cron.split()[4] == "*" for cron in crons_of(keepalive)):
        problems.append("the keepalive is not weekly")
    for name, job in jobs.items():
        for step in job.get("steps", []):
            if "secrets." in str(step.get("run", "")):
                problems.append(f"job {name} puts a secret on a command line")
            if "aws-access-key-id" in step.get("with", {}):
                problems.append(f"job {name} uses a stored AWS key instead of OIDC")
            if "configure-aws-credentials" in str(step.get("uses", "")):
                seconds = step.get("with", {}).get("role-duration-seconds", 3600)
                if seconds < 60 * job.get("timeout-minutes", 360):
                    problems.append(f"job {name} may lose its AWS credentials before it ends")
    return problems


def fires(cron: str, day: date) -> list[datetime]:
    """The UTC moments a daily cron fires on `day`."""
    minute, hours, *_ = cron.split()
    return [
        datetime.combine(day, datetime.min.time(), tzinfo=UTC).replace(
            hour=int(h), minute=int(minute)
        )
        for h in hours.split(",")
    ]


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
        f"  - run: docker pull {OWN_IMAGE}main\n"
        "  - run: docker pull ghcr.io/someone/electricity-price-battery-mlops:main\n"
    )

    assert unpinned(sample) == [
        "actions/checkout@v7",
        f"astral-sh/setup-uv@{'b' * 40}",
        "zricethezav/gitleaks:v8.30.0",
        "ghcr.io/someone/electricity-price-battery-mlops:main",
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


# T-32
def test_only_the_daily_jobs_may_write_and_only_what_was_approved() -> None:
    sample: dict[str, Any] = {
        "name": DAILY,
        "permissions": {"contents": "read"},
        "jobs": {
            "morning": {"permissions": {"id-token": "write", "issues": "write"}},
            "evening": {"permissions": {"id-token": "write", "contents": "write"}},
            "keepalive": {"permissions": {"actions": "write", "issues": "write"}},
            "publish": {"permissions": {"pages": "write", "id-token": "write"}},
            "other": {"permissions": {"id-token": "write"}},
        },
    }

    assert privilege_problems(sample) == [
        "job evening asks for write permissions",
        "job keepalive asks for write permissions",
        "job other asks for write permissions",
    ]
    assert privilege_problems({**sample, "name": "CI"})[1:] == [
        "job evening asks for write permissions",
        "job keepalive asks for write permissions",
        "job publish asks for write permissions",
        "job other asks for write permissions",
    ]
    # Only the job that publishes the page may write pages (step 5.2).
    sample["jobs"]["morning"]["permissions"]["pages"] = "write"
    assert privilege_problems(sample)[0] == "job morning asks for write permissions"
    # Only the CD's job that publishes the image may write packages (step 5.3, D-104).
    cd = {"name": "CD", "permissions": {"contents": "read"}, "jobs": {
        "publish": {"permissions": {"contents": "read", "packages": "write"}},
        "docker": {"permissions": {"packages": "write"}},
    }}  # fmt: skip
    assert privilege_problems(cd) == ["job docker asks for write permissions"]
    assert "job publish asks for write permissions" in privilege_problems({**cd, "name": "CI"})
    sample["jobs"]["morning"]["permissions"] = {"packages": "write"}
    assert privilege_problems(sample)[0] == "job morning asks for write permissions"


# T-33
def test_trivy_exceptions_have_a_reason_and_a_near_expiry() -> None:
    today = datetime.now(UTC).date()
    for name in (".trivyignore.yaml", ".pip-audit-ignore.yaml"):  # D-085: both lists
        entries: list[dict[str, Any]] = load(ROOT / name)["vulnerabilities"]
        assert entries, name
        assert exception_problems(entries, today) == [], name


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


# T-34
def test_only_the_daily_slots_may_run_longer() -> None:
    sample = {
        "name": DAILY,
        "jobs": {
            "morning": {"timeout-minutes": 150},
            "evening": {"timeout-minutes": 90},
            "keepalive": {"timeout-minutes": 20},
        },
    }

    assert budget_problems([sample])[:2] == [
        "job evening has no timeout of at most 60",
        "job keepalive has no timeout of at most 15",
    ]


DAILY_WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"


# T-249
def test_the_daily_workflow_has_the_shape_the_flow_relies_on() -> None:
    assert daily_problems(load(DAILY_WORKFLOW)) == []


# T-249
def test_daily_problems_are_detected() -> None:
    sample: dict[str, Any] = {
        "on": {"schedule": [{"cron": "0 8 * * *"}, {"cron": "17 4 * * *"}]},
        "jobs": {
            "morning": {
                "if": "github.event.schedule == '0 8 * * *'",
                "concurrency": {"group": "a", "cancel-in-progress": True},
                "steps": [{"run": "echo ${{ secrets.ESIOS_API_TOKEN }}"}],
            },
            "evening": {
                "if": "inputs.slot == 'evening'",
                "concurrency": {"group": "b", "cancel-in-progress": False},
                "timeout-minutes": 60,
                "steps": [
                    {"with": {"aws-access-key-id": "x"}},
                    {"uses": "aws-actions/configure-aws-credentials@x", "with": {}},
                ],
            },
            "keepalive": {"if": "github.event.schedule == '17 4 * * *'", "steps": []},
        },
    }

    assert daily_problems(sample) == [
        "no manual run",
        "0 8 * * * runs at minute 0",
        "0 8 * * * does not name both UTC hours of a Madrid hour",
        "17 4 * * * does not name both UTC hours of a Madrid hour",
        "a cron of GitHub starts the morning: none ever came in time (D-078)",
        "job morning may cancel a run that holds the state",
        "job morning cannot be run by hand",
        "job morning runs before AWS is set up",
        "job evening runs before AWS is set up",
        "morning and evening do not share one concurrency group",
        "no weekly keepalive",
        "the keepalive is not weekly",
        "job morning puts a secret on a command line",
        "job evening uses a stored AWS key instead of OIDC",
    ]
    sample["jobs"]["evening"]["timeout-minutes"] = 61
    assert daily_problems(sample)[-1] == "job evening may lose its AWS credentials before it ends"


# T-246 (the workflow side): on winter, summer and clock-change days the evening's spare cron
# fires at least once inside its slot, before 17:00, and its other UTC hour falls in no slot
# or in the evening too, never in the morning. The morning's hours are the clock's (T-270).
def test_the_spare_evening_fires_in_its_slot_in_every_season() -> None:
    crons = crons_of(load(DAILY_WORKFLOW)["jobs"]["evening"])
    for day in (date(2026, 12, 16), date(2026, 7, 15), date(2026, 3, 29), date(2026, 10, 25)):
        moments = [m for cron in crons for m in fires(cron, day)]
        assert {slots.slot_at(moment) for moment in moments} <= {slots.EVENING, None}, day
        starts = [slots.madrid(m) for m in moments if slots.slot_at(m) == slots.EVENING]
        assert min(starts).hour < 17, day


# T-35
def test_dependabot_covers_what_we_use() -> None:
    assert dependabot_problems(load(ROOT / ".github" / "dependabot.yml")) == []


def test_dependabot_problems_are_detected() -> None:
    sample = {"updates": [{"package-ecosystem": "uv"}, {"package-ecosystem": "docker"}]}

    assert dependabot_problems(sample) == [
        "no updates for github-actions",
        "Dependabot may move Python to a new minor version",
    ]


# What the daily workflow passes as the trigger of a run (D-078): the clock's input, or
# GitHub's event (schedule, or workflow_dispatch for a run started by hand).
CLOCK_TRIGGER = "${{ inputs.trigger == 'clock' && 'clock' || github.event_name }}"


def clock_problems(workflow: dict[str, Any]) -> list[str]:
    """T-271: the clock in AWS can start the slot jobs and be told apart from a run by hand."""
    problems = []
    dispatch = triggers(workflow).get("workflow_dispatch") or {}
    trigger = (dispatch.get("inputs") or {}).get("trigger", {})
    if trigger.get("type") != "choice" or set(trigger.get("options", [])) != {"manual", "clock"}:
        problems.append("no input trigger with the choices manual and clock")
    if trigger.get("default") != "manual":
        problems.append("a run started from GitHub's page would not count as by hand")
    for name in ("morning", "evening"):
        steps = workflow.get("jobs", {}).get(name, {}).get("steps", [])
        passed = [s.get("env", {}).get("DAILY_TRIGGER") for s in steps if "daily run" in str(s)]
        if passed != [CLOCK_TRIGGER]:
            problems.append(f"job {name} does not pass the clock's trigger to the command")
    return problems


# T-271
def test_the_clock_can_start_the_daily_workflow_and_is_recorded() -> None:
    from electricity_battery.live import commands

    assert clock_problems(load(DAILY_WORKFLOW)) == []
    assert "clock" in commands.TRIGGERS
    assert set(commands.ON_SCHEDULE) == {"schedule", "clock"}


# T-271
def test_clock_problems_are_detected() -> None:
    run = {"run": "uv run electricity-battery daily run --issues"}
    sample: dict[str, Any] = {
        "on": {"workflow_dispatch": {"inputs": {"trigger": {"type": "choice",
               "options": ["manual", "clock"], "default": "clock"}}}},
        "jobs": {
            "morning": {"steps": [{**run, "env": {"DAILY_TRIGGER": CLOCK_TRIGGER}}]},
            "evening": {"steps": [{**run, "env": {"DAILY_TRIGGER": "${{ github.event_name }}"}}]},
        },
    }  # fmt: skip
    assert clock_problems(sample) == [
        "a run started from GitHub's page would not count as by hand",
        "job evening does not pass the clock's trigger to the command",
    ]
    del sample["on"]["workflow_dispatch"]["inputs"]
    assert clock_problems(sample)[0] == "no input trigger with the choices manual and clock"


# ---------------------------------------------------------------- T-280 (step 5.2)

UPLOAD = "actions/upload-pages-artifact@"
DEPLOY = "actions/deploy-pages@"
SITE_OUTPUT = "${{ steps.site.outputs.artifact_id }}"


def publish_problems(workflow: dict[str, Any]) -> list[str]:
    """T-280: each slot job builds the page after its run (the state is already in S3) and
    uploads it, even after a run with problems; only the job `publish` deploys it, with
    pinned actions, the environment github-pages and only the permissions it needs."""
    problems = []
    jobs = workflow.get("jobs", {})
    for name in ("morning", "evening"):
        job = jobs.get(name, {})
        steps = job.get("steps", [])
        text = [str(s.get("run", "")) + str(s.get("uses", "")) for s in steps]
        run = next((i for i, t in enumerate(text) if "daily run" in t), None)
        build = next((i for i, t in enumerate(text) if "site build" in t), None)
        upload = next((i for i, t in enumerate(text) if UPLOAD in t), None)
        if run is None or build is None or upload is None or not run < build < upload:
            problems.append(f"job {name} does not build and upload the page after its run")
            continue
        for i in (build, upload):
            if "!cancelled()" not in str(steps[i].get("if", "")):
                problems.append(f"job {name} skips the page after a run with problems")
        if steps[upload].get("id") != "site" or job.get("outputs", {}).get("site") != SITE_OUTPUT:
            problems.append(f"job {name} does not tell publish that it uploaded a page")
    publish = jobs.get("publish")
    if publish is None:
        return [*problems, "no job publish"]
    if set(publish.get("needs", [])) != {"morning", "evening"}:
        problems.append("publish does not wait for the slot jobs")
    condition = str(publish.get("if", ""))
    if not all(f"needs.{n}.outputs.site" in condition for n in ("morning", "evening")):
        problems.append("publish does not run only when a slot job uploaded a page")
    if (publish.get("environment") or {}).get("name") != "github-pages":
        problems.append("publish is not in the environment github-pages")
    if publish.get("permissions") != {"pages": "write", "id-token": "write"}:
        problems.append("publish has other permissions than pages and id-token")
    if not any(DEPLOY in str(s.get("uses", "")) for s in publish.get("steps", [])):
        problems.append("publish does not deploy the page")
    for name, job in jobs.items():
        if name != "publish" and any(
            DEPLOY in str(s.get("uses", "")) for s in job.get("steps", [])
        ):
            problems.append(f"job {name} deploys the page")
    return problems


# T-280
def test_the_daily_workflow_publishes_the_page_after_each_slot() -> None:
    workflow = load(DAILY_WORKFLOW)
    assert publish_problems(workflow) == []
    # The actions are pinned to a commit (T-31 checks the whole file too).
    text = DAILY_WORKFLOW.read_text()
    assert re.search(r"actions/upload-pages-artifact@[0-9a-f]{40} # v\d", text)
    assert re.search(r"actions/deploy-pages@[0-9a-f]{40} # v\d", text)
    assert privilege_problems(workflow) == []


# T-280
def test_publish_problems_are_detected() -> None:
    workflow = load(DAILY_WORKFLOW)
    jobs = workflow["jobs"]
    # The page built before the run (the state would not be in S3 yet).
    steps = jobs["morning"]["steps"]
    run = next(i for i, s in enumerate(steps) if "daily run" in str(s.get("run", "")))
    build = next(i for i, s in enumerate(steps) if "site build" in str(s.get("run", "")))
    steps[run], steps[build] = steps[build], steps[run]
    # No page after a run with problems; publish with too much; a second deployer.
    del jobs["evening"]["steps"][-1]["if"]
    jobs["publish"]["permissions"]["contents"] = "write"
    jobs["publish"]["environment"] = {"name": "production"}
    jobs["evening"]["steps"].append({"uses": DEPLOY + "0" * 40})
    jobs["publish"]["if"] = "!cancelled()"
    assert publish_problems(workflow) == [
        "job morning does not build and upload the page after its run",
        "job evening skips the page after a run with problems",
        "publish does not run only when a slot job uploaded a page",
        "publish is not in the environment github-pages",
        "publish has other permissions than pages and id-token",
        "job evening deploys the page",
    ]
    del jobs["publish"]
    assert publish_problems(workflow)[-1] == "no job publish"


# ---------------------------------------------------------------- step 5.3 (D-082, D-083)

CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
CD_WORKFLOW = ROOT / ".github" / "workflows" / "cd.yml"
SECURITY_WORKFLOW = ROOT / ".github" / "workflows" / "security.yml"
DAILY_COMMAND = ROOT / ".github" / "scripts" / "daily-command.sh"
# What only a merge has, when the CI ends (T-381, D-104): GitHub gives the CD the permissions of
# main whoever started the CI, a stranger's pull request from a branch called main included.
AFTER_THE_CI = {"workflows": ["CI"], "types": ["completed"], "branches": ["main"]}
ONLY_WHAT_THE_CI_PASSED = (
    "github.event.workflow_run.conclusion == 'success' && "
    "github.event.workflow_run.event == 'push' && "
    "github.event.workflow_run.head_branch == 'main' && "
    "github.event.workflow_run.head_repository.full_name == github.repository"
)
CHECKED = "${{ github.event.workflow_run.head_sha }}"
PUSHES = ("docker push", "push: true", "imagetools create")


def _index(steps: list[dict[str, Any]], *words: str) -> int | None:
    for i, step in enumerate(steps):
        text = " ".join(str(step.get(k, "")) for k in ("name", "run", "uses", "with", "env"))
        if all(w in text for w in words):
            return i
    return None


def _condition(job: dict[str, Any]) -> str:
    return " ".join(str(job.get("if", "")).split())


def image_publish_problems(cd: dict[Any, Any], others: dict[str, str]) -> list[str]:
    """T-284: after a merge, once the whole CI passed, the job `publish` pushes `sha-<7>`,
    checks the published image (pulled by its digest) and only then names the version and
    moves `main`, never to an older commit; no other place pushes an image."""
    problems = []
    job = cd.get("jobs", {}).get("publish")
    if job is None:
        return ["no job publish"]
    if _condition(job) != ONLY_WHAT_THE_CI_PASSED:
        problems.append("publish does not run only after a merge into main that passed the CI")
    if triggers(cd) != {"workflow_run": AFTER_THE_CI}:
        problems.append("publish does not wait for the whole CI")
    if job.get("permissions") != {"contents": "read", "packages": "write"}:
        problems.append("publish has other permissions than reading and writing packages")
    if (job.get("concurrency") or {}).get("cancel-in-progress") is not False:
        problems.append("publish may be cancelled halfway or run twice at once")
    steps = job.get("steps", [])
    build = _index(steps, "build-push-action")
    pull = _index(steps, "docker pull", "steps.build.outputs.digest")
    trivy = _index(steps, "--ignore-unfixed", "--exit-code 1")
    smoke = _index(steps, "test_smoke.py", "steps.build.outputs.digest")
    move = _index(steps, ":main", "imagetools create")
    found = [build, pull, trivy, smoke, move]
    if None in found or found != sorted(found):  # type: ignore[type-var]
        problems.append("publish does not push, pull, scan, smoke-test and then move main")
    if build is not None:
        tags = str(steps[build].get("with", {}).get("tags", ""))
        if "sha_tag" not in tags or ":main" in tags or "dated_tag" in tags:
            problems.append("publish names the version before checking it")
    if move is not None and "git ls-remote origin refs/heads/main" not in str(
        steps[move].get("run", "")
    ):
        problems.append("publish may move main back to an older commit")
    for name, other in cd.get("jobs", {}).items():
        if name != "publish" and any(p in str(other) for p in PUSHES):
            problems.append(f"job {name} pushes an image")
    for where, text in others.items():
        if any(p in text for p in PUSHES):
            problems.append(f"{where} pushes an image")
    return problems


def _others() -> dict[str, str]:
    found = {p.name: p.read_text() for p in WORKFLOWS if p != CD_WORKFLOW}
    found["Makefile"] = (ROOT / "Makefile").read_text()
    return found


# T-284
def test_each_merge_publishes_a_checked_image() -> None:
    assert image_publish_problems(load(CD_WORKFLOW), _others()) == []


# T-284
def test_image_publish_problems_are_detected() -> None:
    cd = load(CD_WORKFLOW)
    job = cd["jobs"]["publish"]
    job["if"] = "github.event.workflow_run.head_branch == 'main'"
    triggers(cd)["workflow_run"]["types"] = ["requested"]
    job["concurrency"]["cancel-in-progress"] = True
    steps = job["steps"]
    smoke = next(i for i, s in enumerate(steps) if "test_smoke.py" in str(s.get("run", "")))
    move = next(i for i, s in enumerate(steps) if ":main" in str(s.get("run", "")))
    steps[smoke], steps[move] = steps[move], steps[smoke]
    steps[smoke]["run"] = steps[smoke]["run"].replace("git ls-remote origin refs/heads/main", "")
    build = next(i for i, s in enumerate(steps) if "build-push-action" in str(s.get("uses", "")))
    steps[build]["with"]["tags"] += ",x:main"
    cd["jobs"]["other"] = {"steps": [{"run": "docker push electricity-battery:latest"}]}
    assert image_publish_problems(cd, {"Makefile": "push:\n\tdocker push x"}) == [
        "publish does not run only after a merge into main that passed the CI",
        "publish does not wait for the whole CI",
        "publish may be cancelled halfway or run twice at once",
        "publish does not push, pull, scan, smoke-test and then move main",
        "publish names the version before checking it",
        "publish may move main back to an older commit",
        "job other pushes an image",
        "Makefile pushes an image",
    ]


TRIVY_IMAGE = "aquasec/trivy:"


def trivy_cd_problems(cd: dict[str, Any], security: dict[str, Any]) -> list[str]:
    """T-289 (22 Dec 2026): Trivy stops the delivery only for HIGH or CRITICAL
    findings that have a fix (and no dated exception); every finding is still reported, and
    the weekly scan still fails on any that is not excepted."""
    problems = []
    job = cd.get("jobs", {}).get("publish", {})
    steps = job.get("steps", [])
    runs = [" ".join(str(s.get("run", "")).split()) for s in steps]
    stops = [
        i for i, r in enumerate(runs)
        if "TRIVY" in r and "--exit-code 1" in r and "--severity HIGH,CRITICAL" in r
    ]  # fmt: skip
    reports = [i for i, r in enumerate(runs) if "TRIVY" in r and "--exit-code 0" in r]
    if not stops or any(
        "--ignore-unfixed" not in runs[i] or "--ignorefile" not in runs[i] for i in stops
    ):
        problems.append("the delivery is not stopped only by findings that have a fix")
    if not reports:
        problems.append("the findings without a fix are not reported")
    for i in reports:
        if "--ignore-unfixed" in runs[i] or "GITHUB_STEP_SUMMARY" not in runs[i]:
            problems.append("the report hides the findings without a fix")
        if "!cancelled()" not in str(steps[i].get("if", "")):
            problems.append("the report is skipped when the delivery stops")
    if TRIVY_IMAGE not in str(job.get("env", {}).get("TRIVY", "")):
        problems.append("publish does not say which Trivy it runs")
    weekly = " ".join(
        " ".join(str(s.get("run", "")).split())
        for s in security.get("jobs", {}).get("image", {}).get("steps", [])
    )
    if "--exit-code 1" not in weekly or "--ignore-unfixed" in weekly:
        problems.append("the weekly scan no longer fails on findings without a fix")
    return problems


# T-289
def test_trivy_stops_the_delivery_only_for_findings_with_a_fix() -> None:
    assert trivy_cd_problems(load(CD_WORKFLOW), load(SECURITY_WORKFLOW)) == []


# T-289
def test_trivy_cd_problems_are_detected() -> None:
    cd, security = load(CD_WORKFLOW), load(SECURITY_WORKFLOW)
    steps = cd["jobs"]["publish"]["steps"]
    for step in steps:
        run = str(step.get("run", ""))
        if "--exit-code 1" in run:
            step["run"] = run.replace("--ignore-unfixed", "")
        if "--exit-code 0" in run:
            step["run"] = run.replace("--exit-code 0", "--ignore-unfixed --exit-code 0")
            del step["if"]
    for step in security["jobs"]["image"]["steps"]:
        if "trivy" in str(step.get("run", "")):
            step["run"] += " --ignore-unfixed"
    assert trivy_cd_problems(cd, security) == [
        "the delivery is not stopped only by findings that have a fix",
        "the report hides the findings without a fix",
        "the report is skipped when the delivery stops",
        "the weekly scan no longer fails on findings without a fix",
    ]
    for step in steps:
        if "--exit-code 0" in str(step.get("run", "")):
            step["run"] = ""
    assert "the findings without a fix are not reported" in trivy_cd_problems(cd, security)


WANTED_IMAGE = "${{ vars.DAILY_IMAGE || 'main' }}"
PULLED = "${{ steps.image.outcome == 'success' && 'ok' || 'failed' }}"
SECRET_NAMES = ("ESIOS_API_TOKEN", "ENTSOE_API_TOKEN", "GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY")


def daily_image_problems(workflow: dict[str, Any], script: str) -> list[str]:
    """T-287: the slot jobs pull the image (`main` or DAILY_IMAGE) and run both commands in
    it, falling back to uv only when the pull failed; the script lends the AWS CLI read-only,
    runs as the runner's user and passes secrets by name only."""
    problems = []
    for name in ("morning", "evening"):
        job = workflow.get("jobs", {}).get(name, {})
        steps = job.get("steps", [])
        pull = next((s for s in steps if s.get("id") == "image"), None)
        if (
            pull is None
            or pull.get("continue-on-error") is not True
            or OWN_IMAGE + WANTED_IMAGE not in str(pull.get("env", {}).get("WANTED", ""))
            or "docker pull" not in str(pull.get("run", ""))
        ):
            problems.append(f"job {name} does not pull the published image")
        for step in steps:
            text = str(step.get("uses", "")) + str(step.get("run", ""))
            only_if_failed = "steps.image.outcome != 'success'" in str(step.get("if", ""))
            if ("setup-uv" in text or "uv sync" in text) and not only_if_failed:
                problems.append(f"job {name} sets up uv even when the image was pulled")
            if "daily run" in text or "site build" in text:
                env = step.get("env", {})
                in_image = (
                    text.startswith(".github/scripts/daily-command.sh")
                    and env.get("DAILY_IMAGE_PULL") == PULLED
                    and "steps.image.outputs.digest" in str(env.get("DAILY_IMAGE_DIGEST"))
                )
                if not in_image:
                    problems.append(f"job {name} does not run its commands in the image")
        if (job.get("permissions") or {}).get("packages") != "read":
            problems.append(f"job {name} cannot read the package")
    lines = [line for line in script.splitlines() if not line.lstrip().startswith("#")]
    body = "\n".join(lines)
    if '--user "$(id -u):$(id -g)"' not in body:
        problems.append("the image does not run as the runner's user")
    if '--volume "${aws_dir}:${aws_dir}:ro"' not in body:
        problems.append("the AWS CLI is not lent read-only")
    if 'DAILY_IMAGE_PULL:-}" != "ok"' not in body or "uv run --frozen --no-dev" not in body:
        problems.append("the script has no way back to uv")
    for secret in SECRET_NAMES:
        if f"--env {secret}" not in body:
            problems.append(f"the image does not get {secret}")
        if re.search(rf"{secret}=", body):
            problems.append(f"{secret} is written on the command line")
    return problems


# T-287
def test_the_daily_flow_runs_in_the_published_image() -> None:
    assert daily_image_problems(load(DAILY_WORKFLOW), DAILY_COMMAND.read_text()) == []
    assert DAILY_COMMAND.stat().st_mode & 0o111, "the script is not executable"


# T-287
def test_daily_image_problems_are_detected() -> None:
    workflow = load(DAILY_WORKFLOW)
    morning = workflow["jobs"]["morning"]
    pull = next(s for s in morning["steps"] if s.get("id") == "image")
    del pull["continue-on-error"]
    for step in morning["steps"]:
        if "uv sync" in str(step.get("run", "")):
            del step["if"]
    evening = workflow["jobs"]["evening"]
    for step in evening["steps"]:
        if "site build" in str(step.get("run", "")):
            step["run"] = "uv run electricity-battery site build --out _site"
    del evening["permissions"]["packages"]
    script = (
        DAILY_COMMAND.read_text()
        .replace('--user "$(id -u):$(id -g)"', "")
        .replace("--env ENTSOE_API_TOKEN", '--env ENTSOE_API_TOKEN="$ENTSOE_API_TOKEN"')
        .replace(":${aws_dir}:ro", ":${aws_dir}")
    )
    assert daily_image_problems(workflow, script) == [
        "job morning does not pull the published image",
        "job morning sets up uv even when the image was pulled",
        "job evening does not run its commands in the image",
        "job evening cannot read the package",
        "the image does not run as the runner's user",
        "the AWS CLI is not lent read-only",
        "ENTSOE_API_TOKEN is written on the command line",
    ]


# ---------------------------------------------------------------- T-291 (D-085)


def audit_ignores() -> Any:
    """The script that turns the pip-audit exceptions into arguments (not a package)."""
    path = ROOT / ".github" / "scripts" / "audit_ignores.py"
    spec = importlib.util.spec_from_file_location("audit_ignores", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def locked_versions() -> dict[str, set[str]]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    versions: dict[str, set[str]] = {}
    for package in lock["package"]:
        versions.setdefault(package["name"].lower(), set()).add(str(package.get("version")))
    return versions


def library_exception_problems(
    audit: list[dict[str, Any]], trivy: list[dict[str, Any]], locked: dict[str, set[str]]
) -> list[str]:
    """Each library exception names a locked package and version; a Trivy exception for a
    library is limited to its package by purl."""
    problems = []
    named = [(e.get("id", "?"), e.get("package"), e.get("version")) for e in audit]
    for entry in trivy:
        for purl in entry.get("purls", []):
            found = re.fullmatch(r"pkg:pypi/([^@]+)@(.+)", str(purl))
            if found is None:
                problems.append(f"{entry.get('id', '?')} has a purl that is not a PyPI package")
            else:
                named.append((entry.get("id", "?"), found[1], found[2]))
    for vuln, package, version in named:
        if not package or not version:
            problems.append(f"{vuln} names no package and version")
        elif str(version) not in locked.get(str(package).lower(), set()):
            problems.append(f"{vuln} is stale: {package} {version} is not in uv.lock")
    library = {str(e["id"]) for e in audit}
    for entry in trivy:
        if str(entry.get("id")) in library and not entry.get("purls"):
            problems.append(f"{entry['id']} is a library's but not limited to its package")
    return problems


# T-291
def test_library_exceptions_name_a_locked_version_and_only_live_ones_apply(
    tmp_path: Path,
) -> None:
    audit = load(ROOT / ".pip-audit-ignore.yaml")["vulnerabilities"]
    trivy = load(ROOT / ".trivyignore.yaml")["vulnerabilities"]
    assert library_exception_problems(audit, trivy, locked_versions()) == []
    # make audit hands pip-audit only the exceptions in force.
    assert "audit_ignores.py" in (ROOT / "Makefile").read_text()
    script = audit_ignores()
    sample = tmp_path / "ignore.yaml"
    sample.write_text(
        "vulnerabilities:\n"
        "  - {id: CVE-1, package: a, version: '1', statement: r, expired_at: 2026-12-19}\n"
        "  - {id: CVE-2, package: b, version: '2', statement: r, expired_at: 2026-12-31}\n"
        "  - {id: CVE-3, package: c, version: '3', statement: r}\n"
    )
    assert script.arguments(sample, date(2026, 12, 19)) == [
        "--ignore-vuln", "CVE-1", "--ignore-vuln", "CVE-2",
    ]  # fmt: skip
    assert script.arguments(sample, date(2026, 12, 20)) == ["--ignore-vuln", "CVE-2"]
    assert script.arguments(sample, date(2027, 1, 1)) == []
    assert script.main([str(sample), "--today", "2026-12-20"]) == 0


def test_library_exception_problems_are_detected() -> None:
    locked = {"lightgbm": {"4.8.0"}, "pillow": {"13.0.0"}}
    audit: list[dict[str, Any]] = [
        {"id": "CVE-1", "package": "lightgbm", "version": "4.7.0"},  # fixed and upgraded
        {"id": "CVE-2", "package": "Pillow", "version": "13.0.0"},
        {"id": "CVE-3"},
    ]
    trivy: list[dict[str, Any]] = [
        {"id": "CVE-1", "purls": ["pkg:pypi/lightgbm@4.7.0"]},
        {"id": "CVE-2"},  # would hide the same id anywhere in the image
        {"id": "CVE-9", "purls": ["pkg:deb/debian/zlib@1"]},
    ]
    assert library_exception_problems(audit, trivy, locked) == [
        "CVE-9 has a purl that is not a PyPI package",
        "CVE-1 is stale: lightgbm 4.7.0 is not in uv.lock",
        "CVE-3 names no package and version",
        "CVE-1 is stale: lightgbm 4.7.0 is not in uv.lock",
        "CVE-2 is a library's but not limited to its package",
    ]


# ---------------------------------------------------------------- T-359

# What only the owner or the clock can do: GitHub asks for write access to the repository to
# start a workflow by hand and to push to main.
OWNERS_EVENTS = {"schedule", "workflow_dispatch"}
ONLY_AFTER_A_MERGE = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


def stranger_problems(workflow: dict[Any, Any]) -> list[str]:
    """Jobs with keys, AWS or write access that someone from outside could start (D-102)."""
    events = triggers(workflow)
    owners = set(events) <= OWNERS_EVENTS | {"push"} and (
        "push" not in events or events["push"] == {"branches": ["main"]}
    )
    jobs = workflow.get("jobs", {})
    # D-104: the end of another workflow, only with the conditions of T-381 in every job.
    after_ci = events.get("workflow_run") == AFTER_THE_CI and all(
        _condition(job) == ONLY_WHAT_THE_CI_PASSED for job in jobs.values()
    )
    known = OWNERS_EVENTS | {"push", "pull_request"} | ({"workflow_run"} if after_ci else set())
    problems = [f"{event} starts it" for event in set(events) - known]
    everywhere = {key: value for key, value in workflow.items() if key not in ("jobs", "on", True)}
    for name, job in jobs.items():
        permissions = job.get("permissions", {})
        writes = permissions == "write-all" or "write" in dict(permissions or {}).values()
        text = yaml.safe_dump([everywhere, job])
        keys = re.search(r"\bsecrets(\.|\[|: inherit)|\bvars\.AWS_|configure-aws-credentials", text)
        guarded = after_ci or _condition(job) == ONLY_AFTER_A_MERGE
        if (writes or keys) and not owners and not guarded:
            problems.append(f"job {name} has keys or write access and a stranger can start it")
    return problems


# T-359
def test_t359_no_stranger_can_start_what_has_keys_or_costs() -> None:
    with_keys = [path for path in WORKFLOWS if "secrets." in path.read_text()]
    assert [path.name for path in with_keys] == ["daily.yml"]  # they are found
    for path in WORKFLOWS:
        assert stranger_problems(load(path)) == [], path.name


# T-359
def test_t359_a_job_that_a_stranger_could_start_is_detected() -> None:
    key = {"steps": [{"env": {"TOKEN": "${{ secrets.ESIOS_API_TOKEN }}"}}]}
    aws = {"steps": [{"uses": "aws-actions/configure-aws-credentials@abc"}]}
    writer = {"permissions": {"packages": "write"}, "steps": []}
    owners: dict[str, Any] = {"schedule": [], "workflow_dispatch": None}
    for job in (key, aws, writer):
        assert stranger_problems({"on": owners, "jobs": {"a": job}}) == []
        for event in ("pull_request", "issues", "issue_comment", "repository_dispatch", "fork"):
            assert stranger_problems({"on": {**owners, event: None}, "jobs": {"a": job}}), event
        assert stranger_problems({"on": {"push": None}, "jobs": {"a": job}})  # any branch
        both = {"push": {"branches": ["main"]}, "pull_request": None}
        assert stranger_problems({"on": both, "jobs": {"a": job}})
        merged = {**job, "if": ONLY_AFTER_A_MERGE}
        assert stranger_problems({"on": both, "jobs": {"a": merged}}) == []
        # When the CI ends, only with the four conditions of the CD (T-381).
        ended = {"workflow_run": AFTER_THE_CI}
        assert stranger_problems({"on": ended, "jobs": {"a": job}})
        assert stranger_problems({"on": ended, "jobs": {"a": merged}})
        passed = {**job, "if": ONLY_WHAT_THE_CI_PASSED}
        assert stranger_problems({"on": ended, "jobs": {"a": passed}}) == []
        assert stranger_problems({"on": ended, "jobs": {"a": passed, "b": job}})
    # A key given to the whole workflow reaches the jobs of a pull request too.
    shared = {"on": {"pull_request": None}, "env": key["steps"][0]["env"], "jobs": {"a": {}}}
    assert stranger_problems(shared)


# ---------------------------------------------------------------- T-381 (D-104)


def starts(condition: str, event: dict[str, Any], repository: str) -> bool:
    """Whether a job whose `if` joins comparisons with && starts for this event."""

    def value(word: str) -> Any:
        if word.startswith("'"):
            return word.strip("'")
        if word == "github.repository":
            return repository
        found: Any = {"github": {"event": event}}
        for key in word.split("."):
            found = found[key]
        return found

    parts = [part.split(" == ") for part in condition.split(" && ")]
    return all(value(left) == value(right) for left, right in parts)


# T-381
def test_t381_the_cd_delivers_only_what_the_ci_passed_on_main() -> None:
    condition = _condition(load(CD_WORKFLOW)["jobs"]["publish"])
    ours = "JuanGarridoGarcia/electricity-price-battery-mlops"
    merged = {
        "conclusion": "success", "event": "push", "head_branch": "main",
        "head_repository": {"full_name": ours},
    }  # fmt: skip
    assert starts(condition, {"workflow_run": merged}, ours)
    not_delivered: dict[str, dict[str, Any]] = {
        "the CI failed": {"conclusion": "failure"},
        "the CI was cancelled": {"conclusion": "cancelled"},
        "a pull request": {"event": "pull_request", "head_branch": "main"},
        "another branch": {"head_branch": "claude/x"},
        "run by hand": {"event": "workflow_dispatch"},
        "a stranger whose branch is also called main": {
            "event": "pull_request", "head_repository": {"full_name": "stranger/fork"},
        },
        "a push to the main of a fork": {"head_repository": {"full_name": "stranger/fork"}},
    }  # fmt: skip
    for why, change in not_delivered.items():
        assert not starts(condition, {"workflow_run": {**merged, **change}}, ours), why


def commit_problems(cd: dict[str, Any], text: str) -> list[str]:
    """The CD builds and names the commit the CI checked: in a workflow started by another
    one, GITHUB_SHA and a plain checkout are the last commit of main."""
    problems = []
    if cd.get("env", {}).get("CHECKED") != CHECKED:
        problems.append("CHECKED is not the commit the CI checked")
    steps = cd["jobs"]["publish"]["steps"]
    checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout")]
    if not checkouts or any(
        s.get("with", {}).get("ref") != "${{ env.CHECKED }}" for s in checkouts
    ):
        problems.append("it builds another commit")
    if re.search(r"\$\{?GITHUB_SHA|github\.sha", text):
        problems.append("it names another commit")
    return problems


# T-381
def test_t381_the_cd_builds_exactly_the_commit_that_was_checked() -> None:
    text = CD_WORKFLOW.read_text()
    assert commit_problems(load(CD_WORKFLOW), text) == []
    wrong = load(CD_WORKFLOW)
    wrong["env"]["CHECKED"] = "${{ github.event.workflow_run.head_branch }}"
    del wrong["jobs"]["publish"]["steps"][0]["with"]
    assert commit_problems(wrong, text.replace('"$CHECKED"', '"$GITHUB_SHA"')) == [
        "CHECKED is not the commit the CI checked",
        "it builds another commit",
        "it names another commit",
    ]


# T-381
def test_t381_the_workflow_the_cd_waits_for_is_the_ci() -> None:
    # `workflow_run` finds the other workflow by its name, and says nothing if there is none.
    ci = load(CI_WORKFLOW)
    assert [ci["name"]] == AFTER_THE_CI["workflows"]
    assert triggers(ci)["push"] == {"branches": ["main"]}
    assert {job["name"] for job in ci["jobs"].values()} == REQUIRED_JOBS


# ---------------------------------------------------------------- T-382 (D-104)

SITE_WORKFLOW = ROOT / ".github" / "workflows" / "site.yml"
# Minutes of the day in Madrid with a publication near: the morning run and its relief, and
# the evening run, which GitHub's spare cron may start two hours late (docs/daily.md).
BUSY = [(9 * 60, 12 * 60), (16 * 60, 18 * 60)]


def site_workflow_problems(workflow: dict[str, Any], makefile: str) -> list[str]:
    problems = []
    on = triggers(workflow)
    if set(on) != {"schedule", "workflow_dispatch"}:
        problems.append("it does not run only by the clock or by hand")
    crons = [entry["cron"] for entry in on.get("schedule", [])]
    if len(crons) != 1 or not re.fullmatch(r"\d+ \d+ \* \* \*", crons[0]):
        return [*problems, "it does not run once a day"]
    if crons[0].startswith("0 "):
        problems.append("it runs at minute 0")
    for day in (date(2027, 1, 15), date(2027, 7, 15)):
        moment = slots.madrid(fires(crons[0], day)[0])
        minute = moment.hour * 60 + moment.minute
        if any(start <= minute <= end for start, end in BUSY):
            problems.append(f"it runs at {moment:%H:%M}, near a publication")
    text = yaml.safe_dump(workflow)
    if "write" in text or "secrets" in text or "vars." in text:
        problems.append("it has keys or can write")
    runs = [str(s.get("run", "")) for s in workflow["jobs"]["website"]["steps"]]
    retry = r"make test-site \|\| \{ sleep (\d+); make test-site; \}"
    found = next((m for r in runs if (m := re.fullmatch(retry, r.strip()))), None)
    if found is None or not 300 <= int(found[1]) <= 720:
        problems.append("it does not look twice before the warning")
    if "tests/network/test_live_site.py -m network" not in makefile:
        problems.append("make test-site does not check the published site")
    return problems


# T-382
def test_t382_the_website_workflow_looks_at_the_site_once_a_day() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert site_workflow_problems(load(SITE_WORKFLOW), makefile) == []
    wrong = load(SITE_WORKFLOW)
    triggers(wrong).update({"schedule": [{"cron": "0 15 * * *"}], "push": None})
    wrong["jobs"]["website"]["permissions"] = {"issues": "write"}
    wrong["jobs"]["website"]["steps"][-1]["run"] = "make test-site"
    assert site_workflow_problems(wrong, "") == [
        "it does not run only by the clock or by hand",
        "it runs at minute 0",
        "it runs at 16:00, near a publication",
        "it runs at 17:00, near a publication",
        "it has keys or can write",
        "it does not look twice before the warning",
        "make test-site does not check the published site",
    ]
    triggers(wrong)["schedule"] = [{"cron": "40 17 * * 1"}]
    assert "it does not run once a day" in site_workflow_problems(wrong, makefile)
