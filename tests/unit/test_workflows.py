"""T-31 to T-35: the CI and the supply-chain rules of step 1.3 (D-020, D-021), in code; and
T-249 (with the workflow side of T-246): the rules of the daily flow (step 5.1, D-070, D-073).

Each test checks the real files and, on a small sample, that its rule can fail.
"""

import re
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
# The exceptions to T-32 and T-34 that Juan approved on 11 Dec 2026, by workflow and job:
# OIDC login to AWS and one issue per problem; the weekly keepalive enables the workflow;
# the morning waits from about 09:35 for the 11:00 plan and its retries until 11:30.
# On 22 Dec 2026 Juan approved the job that publishes the public page (step 5.2, D-079).
WRITE_EXCEPTIONS = {
    (DAILY, "morning"): {"id-token", "issues"},
    (DAILY, "evening"): {"id-token", "issues"},
    (DAILY, "keepalive"): {"actions"},
    (DAILY, "publish"): {"pages", "id-token"},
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
KEEPALIVE_CALL = "actions/workflows/daily.yml/enable"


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
    if not any(KEEPALIVE_CALL in str(step.get("run", "")) for step in keepalive.get("steps", [])):
        problems.append("no weekly keepalive")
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


# T-246 (the workflow side): on winter, summer and clock-change days each slot job fires at
# least once inside its slot, early enough, and its other UTC hour falls in no slot (the
# command drops it), never in the other slot.
def test_every_slot_job_fires_in_its_slot_in_every_season() -> None:
    jobs = load(DAILY_WORKFLOW)["jobs"]
    latest_start = {slots.MORNING: (10, 0), slots.EVENING: (17, 0)}
    for day in (date(2026, 12, 16), date(2026, 7, 15), date(2026, 3, 29), date(2026, 10, 25)):
        for slot in slots.SLOTS:
            moments = [m for cron in crons_of(jobs[slot]) for m in fires(cron, day)]
            found = {slots.slot_at(moment) for moment in moments}
            assert found <= {slot, None}, (day, slot)
            starts = [slots.madrid(m) for m in moments if slots.slot_at(m) == slot]
            assert min(starts).time() < datetime.min.time().replace(
                hour=latest_start[slot][0], minute=latest_start[slot][1]
            ), (day, slot)
        # The relief run of the morning comes after 10:00, while the official plan is due.
        relief = [slots.madrid(m) for m in fires("20 8,9 * * *", day) if slots.slot_at(m)]
        assert any(10 <= moment.hour < 11 for moment in relief), day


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
