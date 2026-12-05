"""Price regimes and OMIE-versus-ESIOS consistency (step 0.2).

1. Checks that OMIE's day-ahead price for Spain (marginalpdbc files) equals
   ESIOS indicator 600 (geo "España") period by period.
2. Summarises each year: mean price, mean and 90th percentile of the daily
   spread (most expensive minus cheapest hour, the battery's raw material)
   and the number of days with a price at or below zero. Quarter-hours after
   1 Oct 2025 are averaged to hours so that every year is comparable.

Inputs: OMIE_CSV from omie_quality.py and ESIOS_DIR with 600_{year}.json.
Usage: python regimes_and_consistency.py OMIE_CSV ESIOS_DIR
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def esios_prices(esios_dir: str) -> pd.Series:
    vals: list = []
    for f in sorted(Path(esios_dir).glob("600_*.json")):
        vals += [v for v in json.loads(f.read_text()) if v.get("geo_name") == "España"]
    e = pd.DataFrame(vals)
    e["t"] = pd.to_datetime(e["datetime_utc"], utc=True)
    return e.drop_duplicates("t").set_index("t")["value"].sort_index()


def omie_prices(omie_csv: str) -> pd.Series:
    o = pd.read_csv(omie_csv, parse_dates=["day"])
    step = np.where(o["day"] >= pd.Timestamp("2025-10-01"), 15, 60)
    midnight = o["day"].dt.tz_localize("Europe/Madrid").dt.tz_convert("UTC")
    o["t"] = midnight + pd.to_timedelta((o["period"] - 1) * step, unit="m")
    return o.set_index("t")["price_es"].sort_index()


def spain_portugal(omie_csv: str) -> None:
    o = pd.read_csv(omie_csv, parse_dates=["day"])
    differ = (o["price_es"] - o["price_pt"]).abs() > 0.005
    share = differ.groupby(o["day"].dt.year).mean().mul(100).round(1)
    print("Share of periods where Spain and Portugal differ (%):", share.to_dict())


def main(omie_csv: str, esios_dir: str) -> None:
    e, o = esios_prices(esios_dir), omie_prices(omie_csv)
    spain_portugal(omie_csv)
    j = pd.concat([o.rename("omie"), e.rename("esios")], axis=1, join="inner")
    diff = (j["omie"] - j["esios"]).abs()
    print(f"OMIE periods {len(o)}, matched in ESIOS {len(j)}, "
          f"differences > 0.01 EUR/MWh: {(diff > 0.01).sum()}, max {diff.max():.2f}")
    # Clock-change days: matching is done in UTC, so the repeated October hour
    # and the missing March hour must line up too.
    local_day = pd.Series(j.index.tz_convert("Europe/Madrid").date, index=j.index)
    counts = local_day.value_counts()
    dst_days = sorted(d for d, n in counts.items() if n in (23, 25, 92, 100))
    on_dst = local_day.isin(dst_days)
    print(f"Clock-change days matched: {len(dst_days)}, periods {int(on_dst.sum())}, "
          f"max difference {diff[on_dst].max():.2f}")
    # Trap: ESIOS can serve hourly prices before 1 Oct 2025 as four equal
    # quarter-hours. Count hours split in four with a single distinct value.
    pre = e[: "2025-09-30 21:45"]
    per_hour = pre.groupby(pre.index.floor("h")).agg(["size", "nunique"])
    fake = per_hour[(per_hour["size"] == 4) & (per_hour["nunique"] == 1)]
    print(f"Hours before Oct 2025 that ESIOS serves as 4 identical quarter-hours: {len(fake)}"
          f" (from {fake.index.min()} to {fake.index.max()})" if len(fake) else
          "No repeated quarter-hours before Oct 2025")
    h = e.tz_convert("Europe/Madrid").resample("h").mean().dropna()
    d = h.groupby(h.index.date).agg(["mean", "min", "max"])
    d.index = pd.to_datetime(d.index)
    d["spread"] = d["max"] - d["min"]
    s = d.groupby(d.index.year).agg(
        mean_price=("mean", "mean"), spread_mean=("spread", "mean"),
        spread_p90=("spread", lambda x: x.quantile(0.9)))
    s["days_min_below_0"] = (d["min"] < 0).groupby(d.index.year).sum()
    s["days_min_at_or_below_0"] = (d["min"] <= 0).groupby(d.index.year).sum()
    s["days"] = d.groupby(d.index.year).size()
    print("Yearly summary (ESIOS 600, Spain, hourly averages, EUR/MWh):")
    print(s.round(1).to_string())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
