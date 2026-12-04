"""Download OMIE day-ahead marginal price files (marginalpdbc) for a date range.

OMIE sometimes republishes a day with a higher version number and the lower
version disappears (E-003), so each day tries versions 1 to 5 and keeps the
first one that exists. Requests are sequential and spaced to be gentle with
OMIE's public server.

Usage: python download_omie.py OUT_DIR 2025-10-01 2026-12-04
"""

import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

URL = "https://www.omie.es/es/file-download?parents=marginalpdbc&filename={name}"


def fetch(name: str) -> bytes | None:
    try:
        with urllib.request.urlopen(URL.format(name=name), timeout=30) as resp:
            body = resp.read()
    except urllib.error.HTTPError as err:
        if err.code == 404:  # this version of the file does not exist
            return None
        raise
    return body if body.startswith(b"MARGINALPDBC") else None


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    day, end = date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])
    missing = []
    while day <= end:
        stem = f"marginalpdbc_{day:%Y%m%d}"
        if not list(out.glob(stem + ".*")):
            for version in range(1, 6):
                body = fetch(f"{stem}.{version}")
                time.sleep(0.5)
                if body is not None:
                    (out / f"{stem}.{version}").write_bytes(body)
                    break
            else:
                missing.append(day.isoformat())
        day += timedelta(days=1)
    print("missing days:", missing or "none")


if __name__ == "__main__":
    main()
