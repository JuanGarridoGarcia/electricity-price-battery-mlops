"""The published image and its versions (step 5.3, D-082, D-083).

Every merge into main publishes the application image to GHCR with two names that never
move, `sha-<7>` and `<YYYY-MM-DD>-<7>` (the commit's date in Madrid, D-083: in this project
the date matters), and moves `main` to it once it has passed Trivy and the smoke test. The
daily flow runs the image `main` points to. Inside the image, the version and the commit
come from the environment the build wrote (`ELECTRICITY_BATTERY_VERSION`,
`ELECTRICITY_BATTERY_REVISION`); outside it, from git.
"""

import argparse
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

IMAGE = "ghcr.io/juangarridogarcia/electricity-price-battery-mlops"
MOVING = "main"
MADRID = ZoneInfo("Europe/Madrid")
SHORT = 7
VERSION_ENV = "ELECTRICITY_BATTERY_VERSION"
REVISION_ENV = "ELECTRICITY_BATTERY_REVISION"
# A Docker tag: letters, digits, '_', '.' and '-', not starting with '.' or '-', 128 at most.
TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
COMMIT = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Tags:
    sha: str  # sha-<7>
    dated: str  # <YYYY-MM-DD>-<7>, also the version shown by the run records and the page
    created: str  # the commit's moment, ISO 8601 in UTC (label org.opencontainers.image.created)

    @property
    def version(self) -> str:
        return self.dated


def tags(commit: str, committed_at: datetime) -> Tags:
    """The names of the image of `commit`, committed at `committed_at` (with its zone)."""
    if not COMMIT.fullmatch(commit):
        raise ValueError(f"not a full commit: {commit!r}")
    if committed_at.tzinfo is None:
        raise ValueError(f"{committed_at} has no time zone")
    short = commit[:SHORT]
    day = committed_at.astimezone(MADRID).date()
    made = Tags(
        sha=f"sha-{short}",
        dated=f"{day.isoformat()}-{short}",
        created=committed_at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    for name in (made.sha, made.dated, MOVING):
        if not TAG.fullmatch(name):  # pragma: no cover (the formats above are always valid)
            raise ValueError(f"not a Docker tag: {name}")
    return made


def commit_of(version: str) -> str | None:
    """The short commit in a version (`2026-12-22-b2b4df2` or `uv b2b4df2`), if any."""
    found = re.search(r"([0-9a-f]{7,40})$", version)
    return found.group(1) if found else None


def running_version(commit: str) -> str:
    """The version this process runs: the image's, or `uv <7>` outside an image."""
    baked = os.environ.get(VERSION_ENV, "").strip()
    if baked:
        return baked
    return (
        f"uv {commit[:SHORT]}" if COMMIT.fullmatch(commit.removesuffix("-dirty")) else "uv unknown"
    )


# ---------------------------------------------------------------- command


def add_parser(commands: Any) -> None:
    cmd = commands.add_parser("release", help="the names of the published image (step 5.3)")
    actions = cmd.add_subparsers(dest="action", required=True)
    names = actions.add_parser("tags", help="print the tags of a commit as KEY=VALUE lines")
    names.add_argument("--commit", required=True, help="the full commit (40 characters)")
    names.add_argument(
        "--committed",
        required=True,
        type=datetime.fromisoformat,
        help="when it was committed, ISO 8601 with its zone (git show -s --format=%%cI)",
    )


def main(args: argparse.Namespace) -> int:
    if args.action == "tags":
        made = tags(args.commit, args.committed)
        print(f"image={IMAGE}")
        print(f"sha_tag={made.sha}")
        print(f"dated_tag={made.dated}")
        print(f"version={made.version}")
        print(f"created={made.created}")
        return 0
    raise AssertionError(args.action)  # pragma: no cover (argparse allows only this action)
