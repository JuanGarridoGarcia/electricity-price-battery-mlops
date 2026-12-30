"""The clock of the daily flow (D-078): asks GitHub to run the daily workflow at its hour.

GitHub's own crons are delayed by hours or dropped (E-074), but a run asked through GitHub's
API (`workflow_dispatch`) starts within seconds. So EventBridge Scheduler, in the project's
AWS account and in Madrid time, starts an AWS Lambda function made of this one file at the
hours of the slots (09:35, 10:20 and 16:05) and once a week (to keep the workflow enabled,
in place of the keepalive cron). The function reads a fine-grained GitHub token, limited to
this repository and to Actions, from SSM Parameter Store, where it is stored by hand; the token is
never written anywhere else, never logged and never part of an error (test T-269).

Only the standard library: the Lambda gets this file alone. boto3, to read the parameter,
comes with Lambda's Python runtime and is loaded only there.
"""

import importlib
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

API = "https://api.github.com"
REPOSITORY = "JuanGarridoGarcia/electricity-price-battery-mlops"
WORKFLOW = "daily.yml"
BRANCH = "main"
PARAMETER = "/electricity-battery/github-token"
SLOTS = ("morning", "evening")
# Three tries a few seconds apart, inside the function's 30 seconds; after that the error
# goes to Lambda, which tries again later (up to 20 minutes) and to the alarm (D-078).
ATTEMPTS = 3
WAITS_S = (2.0, 5.0)
TIMEOUT_S = 6.0
# Refusals that a new try cannot fix: a token revoked or expired, a missing permission, a
# wrong name or input.
PERMANENT = frozenset({400, 401, 403, 404, 422})


class ClockError(RuntimeError):
    """GitHub did not take the request; the message never holds the token."""


@dataclass(frozen=True)
class Call:
    method: str
    path: str
    body: dict[str, Any] | None


# (method, url, headers, body, timeout) -> HTTP status; raises OSError when nothing answers.
Http = Callable[[str, str, Mapping[str, str], bytes | None, float], int]


def call_for(event: Mapping[str, Any], repository: str = REPOSITORY) -> Call:
    """What one event of a schedule asks GitHub: run a slot, or keep the workflow enabled."""
    action = event.get("action")
    workflow = f"/repos/{repository}/actions/workflows/{WORKFLOW}"
    if action == "dispatch" and event.get("slot") in SLOTS:
        inputs = {"slot": event["slot"], "trigger": "clock"}
        return Call("POST", f"{workflow}/dispatches", {"ref": BRANCH, "inputs": inputs})
    if action == "enable":
        return Call("PUT", f"{workflow}/enable", None)
    raise ClockError(f"unknown event {json.dumps(dict(event), sort_keys=True)}")


def _scrub(text: str, token: str) -> str:
    return text.replace(token, "***") if token else text


def send(call: Call, token: str, http: Http, sleep: Callable[[float], None] = time.sleep) -> int:
    """Send `call` with up to ATTEMPTS tries; return GitHub's status or raise ClockError."""
    body = json.dumps(call.body).encode() if call.body is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "electricity-battery-clock",
    }
    last = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            sleep(WAITS_S[attempt - 1])
        try:
            status = http(call.method, API + call.path, headers, body, TIMEOUT_S)
        except OSError as error:  # no answer: timeout, DNS, connection reset
            last = f"no answer ({type(error).__name__}: {_scrub(str(error), token)})"
            continue
        if 200 <= status < 300:
            return status
        last = f"HTTP {status}"
        if status in PERMANENT:
            break
    raise ClockError(f"GitHub did not take {call.method} {call.path}: {last}")


def urllib_http(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
) -> int:
    request = urllib.request.Request(  # noqa: S310 (fixed https URL of GitHub's API)
        url, data=body, headers=dict(headers), method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310
            return int(answer.status)
    except urllib.error.HTTPError as error:  # GitHub answered: a status for `send`
        error.close()
        return int(error.code)


def ssm_token(name: str) -> str:  # pragma: no cover (boto3: Lambda only)
    ssm = importlib.import_module("boto3").client("ssm")
    return str(ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"])


def run(
    event: Mapping[str, Any],
    read_token: Callable[[str], str],
    http: Http,
    sleep: Callable[[float], None] = time.sleep,
    environ: Mapping[str, str] = os.environ,
) -> dict[str, Any]:
    """One event of a schedule, with what touches the world passed in (for the tests)."""
    call = call_for(event, environ.get("GITHUB_REPOSITORY", REPOSITORY))
    token = read_token(environ.get("TOKEN_PARAMETER", PARAMETER)).strip()
    if not token:
        raise ClockError("the token parameter is empty")
    status = send(call, token, http, sleep)
    done = {"method": call.method, "path": call.path, "status": status}
    print(json.dumps(done))  # the function's log: never the token
    return done


def handler(  # pragma: no cover (Lambda)
    event: Mapping[str, Any], context: object
) -> dict[str, Any]:
    """Lambda's entry point (handler `dispatch.handler`); `run` holds everything tested."""
    return run(event, ssm_token, urllib_http)
