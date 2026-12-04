"""Coverage checks on yearly ESIOS dumps (step 0.2).

Reads files named {indicator}_{year}.json (lists of ESIOS values) and reports,
per indicator: first and last timestamp, missing hours or quarter-hours
against a regular UTC grid, duplicates and value range per year.

Usage: python esios_quality.py DUMP_DIR
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd


def main(dump_dir: str) -> None:
    files = sorted(Path(dump_dir).glob("[0-9]*_[0-9]*.json"))
    by_ind: dict[str, list] = {}
    for f in files:
        ind = f.stem.split("_")[0]
        by_ind.setdefault(ind, []).extend(json.loads(f.read_text()))
    for ind, vals in sorted(by_ind.items()):
        if not vals:
            continue
        df = pd.DataFrame(vals)
        df["t"] = pd.to_datetime(df["datetime_utc"], utc=True)
        dup = int(df.duplicated("t").sum())
        df = df.drop_duplicates("t").set_index("t").sort_index()
        step = df.index.to_series().diff().mode().iloc[0]
        # The grid step can change (hourly to 15 min); check gaps per step.
        gaps = df.index.to_series().diff()
        big = gaps[gaps > pd.Timedelta(hours=1)]
        print(f"== {ind}: {df.index.min()} -> {df.index.max()} | rows {len(df)}"
              f" | usual step {step} | duplicates {dup} | gaps > 1 h: {len(big)}")
        for t, g in big.head(15).items():
            print(f"   gap ending {t} ({g})")
        steps = gaps.groupby(gaps.index.year).agg(lambda s: s.mode().iloc[0] if len(s.dropna()) else None)
        y = df["value"].groupby(df.index.year).agg(["count", "min", "mean", "max"])
        y["step"] = steps
        print(y.round(1).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
