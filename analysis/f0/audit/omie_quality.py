"""Quality checks on OMIE day-ahead prices (step 0.2).

Reads a folder of daily marginalpdbc files and reports: days present and
missing, periods per day against the expected count (hours before
1 Oct 2025, quarter-hours after; clock-change days have one period less or
more), duplicates, price range, zero and negative prices and the
Spain-Portugal price gap (market splitting).

Usage: python omie_quality.py RAW_DIR OUT_CSV
"""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

MADRID = ZoneInfo("Europe/Madrid")
QH_START = date(2025, 10, 1)  # day-ahead market moved to 15-minute periods


def expected_periods(day: date) -> int:
    start = datetime(day.year, day.month, day.day, tzinfo=MADRID)
    nxt = day + timedelta(days=1)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=MADRID)
    # Subtract in UTC: same-tzinfo subtraction in Python ignores DST shifts.
    span = end.astimezone(ZoneInfo("UTC")) - start.astimezone(ZoneInfo("UTC"))
    hours = int(span.total_seconds() // 3600)  # 23, 24 or 25
    return hours * 4 if day >= QH_START else hours


def load(raw: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(raw.glob("marginalpdbc_*")):
        version = int(f.suffix[1:])
        for line in f.read_text(encoding="latin-1").splitlines()[1:]:
            parts = line.strip().split(";")
            if len(parts) < 6 or not parts[0].isdigit():
                continue
            y, m, d, p = (int(x) for x in parts[:4])
            rows.append((date(y, m, d), p, float(parts[4]), float(parts[5]),
                         version, f.name))
    return pd.DataFrame(rows, columns=["day", "period", "price_pt", "price_es",
                                       "version", "file"])


def main(raw_dir: str, out_csv: str) -> None:
    df = load(Path(raw_dir))
    dup = df.duplicated(["day", "period"], keep=False)
    print("rows", len(df), "| duplicate (day, period) rows", int(dup.sum()))
    if dup.any():
        print(df[dup].groupby("day")["file"].unique().head(10).to_string())
    # Keep the highest version when a day appears twice.
    df = df.sort_values("version").drop_duplicates(["day", "period"], keep="last")
    per_day = df.groupby("day").agg(n=("period", "size"),
                                    pmax=("period", "max"),
                                    version=("version", "max"))
    per_day["expected"] = [expected_periods(d) for d in per_day.index]
    bad = per_day[(per_day.n != per_day.expected) | (per_day.pmax != per_day.expected)]
    first, last = per_day.index.min(), per_day.index.max()
    all_days = pd.date_range(first, last, freq="D").date
    missing = sorted(set(all_days) - set(per_day.index))
    print(f"days {first} -> {last}: {len(per_day)} present, {len(missing)} missing")
    print("missing:", missing[:20])
    print("days with an unexpected number of periods:", len(bad))
    print(bad.head(20).to_string())
    print("versions used:", per_day.version.value_counts().to_dict())
    df["year"] = pd.to_datetime(df.day).dt.year
    y = df.groupby("year").agg(
        mean_es=("price_es", "mean"), min_es=("price_es", "min"),
        max_es=("price_es", "max"),
        share_negative=("price_es", lambda s: (s < 0).mean()),
        share_zero_or_less=("price_es", lambda s: (s <= 0).mean()),
        share_es_ne_pt=("price_es", lambda s: 0.0))
    gap = (df.price_es - df.price_pt).abs() > 0.005
    y["share_es_ne_pt"] = gap.groupby(df.year).mean()
    print(y.round(3).to_string())
    df.drop(columns=["year"]).to_csv(out_csv, index=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
