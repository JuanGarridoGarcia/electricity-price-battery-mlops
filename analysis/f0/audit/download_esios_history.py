"""Download the ESIOS history used by the data audit (step 0.2).

Saves one JSON file per indicator and year (a list of ESIOS values) into
OUT_DIR, plus the monthly real PV generation used by pv_forecast_vs_actual.py.
Requests are sequential, spaced and retried (E-002). The price (600) is
requested for Spain only (geo_ids[]=3, E-005).

Usage: python download_esios_history.py OUT_DIR
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from esios_client import get_indicator  # noqa: E402

FORECASTS = (1775, 1777, 1779)  # D+1 demand, wind, PV: exist from 2019
PRICE = 600


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(i, y) for i in FORECASTS for y in range(2019, 2027)]
    jobs += [(PRICE, y) for y in range(2014, 2027)]
    for ind, year in jobs:
        target = out / f"{ind}_{year}.json"
        if target.exists():
            continue
        extra = {"geo_ids[]": 3} if ind == PRICE else None
        d = get_indicator(ind, f"{year - 1}-12-31T23:00:00Z",
                          f"{year}-12-31T22:59:59Z", extra, retries=6)
        if d is None:
            print(ind, year, "FAILED after retries")
            continue
        target.write_text(json.dumps(d["indicator"]["values"]))
        print(ind, year, len(d["indicator"]["values"]))
        time.sleep(15)
    target = out / "actual_1295_monthly.json"
    if not target.exists():
        d = get_indicator(1295, "2023-12-31T23:00:00Z", "2026-12-31T22:59:59Z",
                          {"time_trunc": "month", "time_agg": "average"}, retries=6)
        if d is not None:
            target.write_text(json.dumps(d["indicator"]["values"]))


if __name__ == "__main__":
    main(sys.argv[1])
