"""Problems of the daily flow, and warnings of its monitoring, as GitHub issues (D-074).

Each problem has a key, such as `plan-official` or `step-ingest`, and one issue titled
"[daily flow] <key>". A run that finds a problem opens its issue, or comments on it if it is
already open; a run that checks a key and finds it fine closes its issue. GitHub mails the
owner of the repository on each new issue and comment, at no cost. The warnings of the
monitoring (D-089, D-090) use the same issues, without a comment per run.

The repository is public: a message names steps, plans, days and error types, never a
token or a table of data (test T-253).
"""

import json
import re
import urllib.request
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

PREFIX = "[daily flow] "
FOOTER = "\n\nOpened by the daily flow (step 5.1, D-074); it closes on its own when fixed."
API = "https://api.github.com"
MAX_DETAIL = 300
MAX_LINES = 20
# Anything that looks like a credential is cut from a message before it leaves the run.
SECRETISH = re.compile(r"(?i)(token|authorization|secret|password|key)\s*[:=]\s*\S+")


def clean(text: str) -> str:
    """One line of at most MAX_DETAIL characters, without anything that looks like a
    credential."""
    line = " ".join(str(text).split())
    return SECRETISH.sub(r"\1=***", line)[:MAX_DETAIL]


def clean_lines(text: str) -> str:
    """The same for a text of several lines, each one cleaned."""
    return "\n".join(clean(line) for line in text.splitlines()[:MAX_LINES])


class Issues(Protocol):
    def open_issues(self) -> dict[str, int]:
        """Key -> number of every open issue of the flow."""
        ...

    def create(self, key: str, body: str) -> int: ...

    def comment(self, number: int, body: str) -> None: ...

    def close(self, number: int, body: str) -> None: ...


class GitHubIssues:
    """The issues of `repository` (owner/name) through GitHub's REST API, with the run's
    own token (permission `issues: write`)."""

    def __init__(self, repository: str, token: str) -> None:
        self.repository = repository
        self._token = token

    def _call(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> Any:
        request = urllib.request.Request(  # noqa: S310 (fixed https URL)
            f"{API}/repos/{self.repository}{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
            body = answer.read()
        return json.loads(body) if body else None

    def open_issues(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for page in range(1, 11):
            items = self._call("GET", f"/issues?state=open&per_page=100&page={page}")
            for item in items:
                title = str(item.get("title", ""))
                if title.startswith(PREFIX) and "pull_request" not in item:
                    found[title.removeprefix(PREFIX)] = int(item["number"])
            if len(items) < 100:
                break
        return found

    def create(self, key: str, body: str) -> int:
        made = self._call("POST", "/issues", {"title": PREFIX + key, "body": body})
        return int(made["number"])

    def comment(self, number: int, body: str) -> None:
        self._call("POST", f"/issues/{number}/comments", {"body": body})

    def close(self, number: int, body: str) -> None:
        self.comment(number, body)
        self._call("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": "completed"})


@dataclass
class AlertReport:
    opened: list[str] = field(default_factory=list)
    commented: list[str] = field(default_factory=list)
    closed: list[str] = field(default_factory=list)


def sync(
    issues: Issues,
    problems: Mapping[str, str],
    checked: Iterable[str],
    where: str,
    warnings: Mapping[str, str] | None = None,
) -> AlertReport:
    """Open or comment an issue for every problem, close the issues of the keys this run
    checked and found fine (test T-248). `where` names the run (its link). A warning of the
    monitoring opens its issue once: while it lasts nothing more is written, since each
    comment is an e-mail (test T-309)."""
    report = AlertReport()
    warned = warnings or {}
    open_now = issues.open_issues()
    for key, detail in sorted(problems.items()):
        text = f"{clean(detail)}\n\nRun: {where}"
        if key in open_now:
            issues.comment(open_now[key], f"Again: {text}")
            report.commented.append(key)
        else:
            issues.create(key, text + FOOTER)
            report.opened.append(key)
    for key, text in sorted(warned.items()):
        if key not in open_now:
            issues.create(key, f"{clean_lines(text)}\n\nRun: {where}{FOOTER}")
            report.opened.append(key)
    for key in sorted(set(checked) - set(problems) - set(warned)):
        if key in open_now:
            issues.close(open_now[key], f"Fixed: the check passed in {where}")
            report.closed.append(key)
    return report
