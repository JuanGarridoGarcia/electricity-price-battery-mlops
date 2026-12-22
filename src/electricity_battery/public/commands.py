"""The `site` command: build the public page and its API, or remake the test year's file."""

import argparse
import sys
from pathlib import Path
from typing import Any

from electricity_battery.public import build as site
from electricity_battery.public import test_year as years


def add_parser(commands: Any) -> None:
    cmd = commands.add_parser("site", help="the public page and its API (step 5.2, D-079)")
    actions = cmd.add_subparsers(dest="action", required=True)
    make = actions.add_parser("build", help="build the static site from the saved results")
    make.add_argument("--out", type=Path, default=Path("_site"), help="folder of the site")
    make.add_argument(
        "--allow-empty",
        action="store_true",
        help="build even without any run of the flow (a local preview)",
    )
    year = actions.add_parser("test-year", help="remake the test year's file from step 4.5")
    year.add_argument("--days", type=Path, required=True, help="days.parquet of the final run")
    year.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).with_name(years.FILE),
        help="the file to write (default: the one in the package)",
    )


def main(args: argparse.Namespace, data_dir: Path) -> int:
    if args.action == "build":
        try:
            built = site.build(data_dir, args.out, args.allow_empty)
        except site.PublicSiteError as error:
            print(f"site build failed: {error}", file=sys.stderr)
            return 1
        print(
            f"site: {built.files} files, {built.bytes / 2**10:.0f} KB in {built.folder}; "
            f"{built.days} live days, {built.evaluated} evaluated"
        )
        return 0
    if args.action == "test-year":
        made = years.write(args.days, args.out)
        summary = years.summary(made)
        print(
            f"test year {summary['first']} to {summary['last']}: {summary['days']} days, "
            f"champion {summary['euros_per_day'][years.CHAMPION]} €/day in {args.out}"
        )
        return 0
    raise AssertionError(args.action)  # pragma: no cover (argparse allows only these actions)
