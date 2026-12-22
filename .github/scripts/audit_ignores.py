"""The pip-audit exceptions still in force (D-085), as arguments for pip-audit.

Reads `.pip-audit-ignore.yaml` and prints `--ignore-vuln <id>` for every entry whose
`expired_at` has not passed; an expired entry is left out, so its finding counts again.
Usage: python .github/scripts/audit_ignores.py [FILE] [--today YYYY-MM-DD]
"""

import argparse
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

DEFAULT = Path(__file__).resolve().parents[2] / ".pip-audit-ignore.yaml"


def live(entries: list[dict[str, Any]], today: date) -> list[str]:
    """The ids of the entries that have not expired (an entry with no date never counts)."""
    return [
        str(e["id"])
        for e in entries
        if isinstance(e.get("expired_at"), date) and e["expired_at"] >= today
    ]


def arguments(path: Path, today: date) -> list[str]:
    entries = (yaml.safe_load(path.read_text()) or {}).get("vulnerabilities") or []
    return [part for vuln in live(entries, today) for part in ("--ignore-vuln", vuln)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(UTC).date())
    args = parser.parse_args(argv)
    print(" ".join(arguments(args.file, args.today)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
