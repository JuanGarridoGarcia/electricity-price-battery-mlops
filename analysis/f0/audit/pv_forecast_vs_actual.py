"""Is the 2026 jump in REE's solar forecast a data break or a real change?

Compares, month by month, the D+1 solar PV forecast (ESIOS 1779, hourly
dumps 1779_{year}.json) with real-time PV generation (ESIOS 1295, monthly
averages in actual_1295_monthly.json). If the forecast jumps but the real
generation does not, the forecast changed method; if both jump, the system
changed.

Usage: python pv_forecast_vs_actual.py ESIOS_DIR
"""

import json
import sys
from pathlib import Path

import pandas as pd


def month(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, utc=True).dt.tz_convert("Europe/Madrid").dt.strftime("%Y-%m")


def main(esios_dir: str) -> None:
    d = Path(esios_dir)
    act = pd.DataFrame(json.loads((d / "actual_1295_monthly.json").read_text()))
    act = act.groupby(month(act["datetime_utc"]))["value"].mean()
    vals: list = []
    for y in (2024, 2025, 2026):
        vals += json.loads((d / f"1779_{y}.json").read_text())
    fc = pd.DataFrame(vals)
    fc = fc.groupby(month(fc["datetime_utc"]))["value"].mean()
    out = pd.DataFrame({"forecast_1779_MW": fc, "actual_1295_MW": act})
    out["ratio"] = out["forecast_1779_MW"] / out["actual_1295_MW"]
    print(out.round(2).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
