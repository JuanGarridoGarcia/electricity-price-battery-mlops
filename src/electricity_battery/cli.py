"""Command line of the system: `electricity-battery <command>`."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

from electricity_battery import __version__
from electricity_battery.ingest import datacopy, pipeline
from electricity_battery.ingest.landing import LandingError
from electricity_battery.ingest.readers import ReaderError
from electricity_battery.ingest.sources import (
    EsiosClient,
    MibgasClient,
    OmieClient,
    SourceError,
    UrllibHttp,
)
from electricity_battery.ingest.tables import RawStore, StoreBusyError
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.quality import validate as quality
from electricity_battery.store import StoreError, check_store, data_dir


def _day(text: str) -> date:
    """A day as YYYY-MM-DD, at most tomorrow (Madrid): tomorrow's prices are published today."""
    try:
        day = date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2026-12-05") from error
    tomorrow = datetime.now(MADRID).date() + timedelta(days=1)
    if day > tomorrow:
        raise argparse.ArgumentTypeError(f"{day} is in the future (the latest is {tomorrow})")
    return day


def _clients(sources: tuple[str, ...]) -> pipeline.Clients:
    http = UrllibHttp()
    return pipeline.Clients(
        omie=OmieClient(http) if "omie" in sources else None,
        esios=EsiosClient(http, os.environ.get("ESIOS_API_TOKEN", ""))
        if "esios" in sources
        else None,
        mibgas=MibgasClient(http) if "mibgas" in sources else None,
    )


def _print_load(report: pipeline.LoadReport) -> int:
    print(f"downloads: {report.downloads}, new rows: {report.new_rows}")
    for item in report.missing:
        print(f"missing: {item}", file=sys.stderr)
    for item in report.failures:
        print(f"failed: {item}", file=sys.stderr)
    return 0 if report.ok else 1


def _print_validation(result: quality.Result, *, every_warning: bool = True) -> None:
    for finding in result.critical:
        print(finding.line(), file=sys.stderr)
    if every_warning:
        for finding in result.warnings:
            print(finding.line())
    print(
        f"validation {result.first} to {result.last}: {len(result.critical)} critical, "
        f"{len(result.warnings)} warnings; report {result.report}"
    )


def _print_copy(report: datacopy.CopyReport, verb: str) -> int:
    print(f"{verb}: {len(report.copied)} files, already there: {report.already_there}")
    for item in report.rejected:
        print(f"rejected: {item}", file=sys.stderr)
    if report.only_here:
        print(
            f"warning: {len(report.only_here)} local downloads are not in the copy yet; "
            "run `make data-push` before the machine goes",
            file=sys.stderr,
        )
    return 0 if report.ok else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="electricity-battery")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("version", help="print the package version")
    commands.add_parser("check-store", help="write and read back a table in the data store")
    source_help = "sources to load (default: all)"

    ingest = commands.add_parser("ingest", help="load one day from every source")
    ingest.add_argument("--date", type=_day, required=True, help="the day, YYYY-MM-DD")
    ingest.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    backfill = commands.add_parser("backfill", help="load a range of days (same code as ingest)")
    backfill.add_argument("--from", dest="first", type=_day, required=True)
    backfill.add_argument("--to", dest="last", type=_day, required=True)
    backfill.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    delete = commands.add_parser("delete-day", help="remove a day from the raw tables")
    delete.add_argument("--date", type=_day, required=True)

    commands.add_parser("rebuild-raw", help="regenerate the raw tables from the landing files")

    check = commands.add_parser("validate", help="check a range of days against the rules")
    check.add_argument("--from", dest="first", type=_day, required=True)
    check.add_argument("--to", dest="last", type=_day, required=True)
    check.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    push = commands.add_parser("data-push", help="copy new landing files to a lasting folder")
    push.add_argument("--to", dest="copy", type=Path, required=True)
    pull = commands.add_parser("data-pull", help="take the landing files of a lasting folder")
    pull.add_argument("--from", dest="copy", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.command == "check-store":
        folder = data_dir()
        try:
            rows = check_store(folder)
        except StoreError as error:
            print(f"store check failed: {error}", file=sys.stderr)
            return 1
        print(f"store ok: {rows} rows written and read back in {folder}")
        return 0
    if args.command is None or args.command == "version":
        print(__version__)
        return 0

    store = RawStore(data_dir())
    try:
        if args.command in ("ingest", "backfill"):
            first, last = (
                (args.date, args.date) if args.command == "ingest" else (args.first, args.last)
            )
            if first > last:
                parser.error(f"--from {first} is after --to {last}")
            sources = tuple(args.source or pipeline.SOURCES)
            loaded = _print_load(pipeline.load(store, _clients(sources), first, last, sources))
            result = quality.validate(store, first, last, sources)
            _print_validation(result)
            # The daily load stops on a critical finding; a backfill puts the day in
            # quarantine and goes on (D-029).
            if args.command == "ingest" and not result.ok:
                return 1
            return loaded
        if args.command == "validate":
            if args.first > args.last:
                parser.error(f"--from {args.first} is after --to {args.last}")
            sources = tuple(args.source or pipeline.SOURCES)
            result = quality.validate(store, args.first, args.last, sources)
            _print_validation(result)
            return 0 if result.ok else 1
        if args.command == "delete-day":
            with store.lock():
                print(f"rows removed: {store.delete_day(args.date)}")
            return 0
        if args.command == "rebuild-raw":
            for name, rows in pipeline.rebuild(store).items():
                print(f"{name}: {rows} rows")
            return 0
        if args.command == "data-push":
            return _print_copy(datacopy.push(store.landing.root, args.copy), "pushed")
        if args.command == "data-pull":
            return _print_copy(datacopy.pull(args.copy, store.landing.root), "pulled")
    except (StoreBusyError, SourceError, ReaderError, LandingError) as error:
        print(f"{args.command} failed: {error}", file=sys.stderr)
        return 1
    parser.error(f"unknown command {args.command}")  # pragma: no cover (argparse rejects first)


if __name__ == "__main__":
    sys.exit(main())
