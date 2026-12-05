"""Command line of the system: `electricity-battery <command>`."""

import argparse
import os  # deliberate lint error (F401) to show the CI blocking it (step 1.3)
import sys
from collections.abc import Sequence

from electricity_battery import __version__
from electricity_battery.store import StoreError, check_store, data_dir


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="electricity-battery")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("version", help="print the package version")
    commands.add_parser("check-store", help="write and read back a table in the data store")
    args = parser.parse_args(argv)

    if args.command == "check-store":
        folder = data_dir()
        try:
            rows = check_store(folder)
        except StoreError as error:
            print(f"store check failed: {error}", file=sys.stderr)
            return 1
        print(f"store ok: {rows} rows written and read back in {folder}")
        return 0
    print(__version__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
