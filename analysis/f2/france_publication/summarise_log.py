"""Summarise the probe log: first time each (series, delivery day) was
complete, and every later change of its hash (a revision).

Usage: python summarise_log.py LOG_CSV [DELIVERY_DAY ...]
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path


def main(path: str, days: list[str]) -> None:
    with Path(path).open() as f:
        rows = list(csv.DictReader(f))
    by_key: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if not days or r["delivery_day"] in days:
            by_key[(r["delivery_day"], r["series"])].append(r)
    for (day, series), rs in sorted(by_key.items()):
        rs.sort(key=lambda r: r["probe_madrid"])
        absent = [r["probe_madrid"][5:16] for r in rs if not r["hash"] and r["http"] == "200"]
        last_absent = absent[-1] if absent else "-"
        events, prev = [], None
        for r in rs:
            if r["hash"] and r["hash"] != prev:
                tag = "first" if prev is None else "CHANGED"
                cov = f"{r['covered_hours']}/{r['expected_hours']}h"
                events.append(f"{tag} {r['probe_madrid'][5:16]} {cov}")
                prev = r["hash"]
        errors = sum(1 for r in rs if r["http"] != "200")
        print(
            f"{day} {series:27s} last absent {last_absent:12s} "
            f"| {'; '.join(events) or 'never seen'}"
            f"{f' | {errors} errors' if errors else ''} | {len(rs)} probes"
        )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
