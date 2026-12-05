"""Record when next-day data appears in each source (step 0.2, D-004).

Run it several times on a given morning. Each run appends one row per source
to a CSV: the probe time, how many next-day (D+1, Madrid) periods are already
published, the source's own "last updated" stamp when it has one, and a hash
of the D+1 values (a changing hash means the forecast was revised after it was
first published, which matters for temporal leakage).

Usage: python publication_probe.py OUT_DIR
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from esios_client import get_indicator  # noqa: E402

MADRID = ZoneInfo("Europe/Madrid")
ESIOS_IDS = {
    600: "day-ahead price (ESIOS copy of OMIE)",
    1775: "D+1 demand forecast (fixed)",
    1777: "D+1 wind forecast (fixed)",
    1779: "D+1 solar PV forecast (fixed)",
    10358: "D+1 wind + PV forecast (fixed)",
    460: "daily demand forecast (rolling)",
    541: "wind forecast (rolling)",
    542: "solar PV forecast (rolling)",
}


def omie_rows(day: datetime) -> tuple[int, str, str]:
    """Return (periods, version, hash) of the OMIE day-ahead price file."""
    for v in range(1, 6):
        name = f"marginalpdbc_{day:%Y%m%d}.{v}"
        url = ("https://www.omie.es/es/file-download?parents=marginalpdbc"
               f"&filename={name}")
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read()
        except urllib.error.URLError:
            continue
        if body.startswith(b"MARGINALPDBC"):
            rows = [ln for ln in body.decode().splitlines()[1:] if ln.count(";") >= 5]
            return len(rows), str(v), hashlib.sha1(body).hexdigest()[:10]
    return 0, "", ""


def mibgas_latest(year: int) -> tuple[str, str]:
    """Return (file issue stamp, latest trading day with a D+1 gas price)."""
    url = (f"https://www.mibgas.es/es/file-access/MIBGAS_Data_{year}.csv"
           f"?path=AGNO_{year}/XLS")
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            text = r.read().decode("latin-1")
    except (urllib.error.URLError, TimeoutError):
        return "", "download failed"
    lines = text.splitlines()
    issued = lines[0].split(":", 1)[-1].strip(" ;") if lines else ""
    # A row for the current trading day appears early with an empty price.
    d1 = [ln.split(";")[0] for ln in lines
          if ";GDAES_D+1;" in ln and ln.split(";")[6].strip()]
    latest = max(d1, key=lambda d: d[6:10] + d[3:5] + d[0:2]) if d1 else ""
    return issued, latest


def main(out_dir: str) -> None:
    out = Path(out_dir)
    (out / "snapshots").mkdir(parents=True, exist_ok=True)
    now = datetime.now(MADRID)
    d1 = (now + timedelta(days=1)).date()
    start = datetime(d1.year, d1.month, d1.day, tzinfo=MADRID)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    log = out / "publication_log.csv"
    new = not log.exists()
    with log.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["probe_madrid", "target_day", "source", "periods_d1",
                        "source_updated_at", "hash_d1", "note"])
        n, ver, h = omie_rows(start)
        w.writerow([now.isoformat(timespec="seconds"), d1, "omie_marginalpdbc",
                    n, "", h, f"version .{ver}" if ver else "not published"])
        issued, latest = mibgas_latest(now.year)
        w.writerow([now.isoformat(timespec="seconds"), d1, "mibgas_gdaes_d+1",
                    "", issued, "", f"latest trading day {latest}"])
        for ind, label in ESIOS_IDS.items():
            time.sleep(10)
            d = get_indicator(ind, start.astimezone(timezone.utc).isoformat(),
                              end.astimezone(timezone.utc).isoformat())
            if d is None:
                w.writerow([now.isoformat(timespec="seconds"), d1, f"esios_{ind}",
                            "", "", "", "blocked (Imperva) after retries"])
                continue
            vals = d["indicator"]["values"]
            if ind == 600:
                vals = [x for x in vals if x.get("geo_name") == "España"]
            payload = json.dumps([(x["datetime_utc"], x["value"]) for x in vals])
            (out / "snapshots" / f"{now:%Y%m%dT%H%M}_{ind}.json").write_text(payload)
            w.writerow([now.isoformat(timespec="seconds"), d1, f"esios_{ind}",
                        len(vals), d["indicator"].get("values_updated_at"),
                        hashlib.sha1(payload.encode()).hexdigest()[:10], label])


if __name__ == "__main__":
    main(sys.argv[1])
