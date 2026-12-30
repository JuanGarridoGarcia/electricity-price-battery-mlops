"""Record when France's next-day data appears on the ENTSO-E API.

ENTSO-E does not say when each value was published: `createdDateTime` in a
response is the time of the response itself. So, as with REE in step 0.2,
it is asked several times a day and what is already there is logged.

Each run asks, for delivery days D+2, D+1 and D (Madrid calendar, D = today),
for every series in SERIES and appends one row per (series, day) to
`entsoe_publication_log.csv`: probe time, HTTP status, number of time series,
points present, expected points, a hash of the values (a new hash on a later
probe means a revision) and the API's reason when there is no data. Each new
version of a response is kept gzipped in `snapshots/` (private folder only:
not for the repository).

The token is read from ENTSOE_API_TOKEN, goes only in the request URL and is
removed from every message that is logged or printed.

Usage: python entsoe_probe.py OUT_DIR [--repeat N --every MINUTES]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")
API = "https://web-api.tp.entsoe.eu/api"
FR = "10YFR-RTE------C"
ES = "10YES-REE------0"

# name -> (query parameters, regulation article, publication deadline in the rule)
SERIES: dict[str, tuple[dict[str, str], str, str]] = {
    "fr_load_forecast_da": (
        {"documentType": "A65", "processType": "A01", "outBiddingZone_Domain": FR},
        "6.1.B",
        "2 h before day-ahead gate closure (10:00 Madrid on D)",
    ),
    "fr_wind_solar_forecast_da": (
        {"documentType": "A69", "processType": "A01", "in_Domain": FR},
        "14.1.D",
        "18:00 Brussels on D",
    ),
    "fr_generation_forecast_da": (
        {"documentType": "A71", "processType": "A01", "in_Domain": FR},
        "14.1.C",
        "18:00 Brussels on D",
    ),
    "cap_offered_fr_to_es_da": (
        {
            "documentType": "A31",
            "auction.Type": "A01",
            "contract_MarketAgreement.Type": "A01",
            "out_Domain": FR,
            "in_Domain": ES,
        },
        "11.1.A",
        "1 h before day-ahead gate closure (11:00 Madrid on D)",
    ),
    "cap_offered_es_to_fr_da": (
        {
            "documentType": "A31",
            "auction.Type": "A01",
            "contract_MarketAgreement.Type": "A01",
            "out_Domain": ES,
            "in_Domain": FR,
        },
        "11.1.A",
        "1 h before day-ahead gate closure (11:00 Madrid on D)",
    ),
    "cap_forecast_fr_to_es_da": (
        {
            "documentType": "A61",
            "contract_MarketAgreement.Type": "A01",
            "out_Domain": FR,
            "in_Domain": ES,
        },
        "11.1.A",
        "before allocation",
    ),
    "cap_forecast_es_to_fr_da": (
        {
            "documentType": "A61",
            "contract_MarketAgreement.Type": "A01",
            "out_Domain": ES,
            "in_Domain": FR,
        },
        "11.1.A",
        "before allocation",
    ),
    "fr_price_da": (
        {
            "documentType": "A44",
            "in_Domain": FR,
            "out_Domain": FR,
            "contract_MarketAgreement.type": "A01",
        },
        "12.1.D",
        "1 h after day-ahead gate closure (~13:00 Madrid on D)",
    ),
    "fr_load_actual": (
        {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": FR},
        "6.1.A",
        "1 h after the operating period",
    ),
    "fr_generation_actual": (
        {"documentType": "A75", "processType": "A16", "in_Domain": FR},
        "16.1.B",
        "1 h after the operating period",
    ),
}

# Realised data is asked for yesterday and today, forecasts for today and ahead.
ACTUALS = {"fr_load_actual", "fr_generation_actual"}

FIELDS = [
    "probe_madrid",
    "series",
    "delivery_day",
    "day_offset",
    "http",
    "n_timeseries",
    "points",
    "covered_hours",
    "expected_hours",
    "hash",
    "seconds",
    "note",
]


def _token() -> str:
    tok = os.environ.get("ENTSOE_API_TOKEN", "")
    if not tok:
        raise SystemExit("ENTSOE_API_TOKEN is not set")
    return tok


def redact(text: str) -> str:
    tok = os.environ.get("ENTSOE_API_TOKEN", "")
    return text.replace(tok, "***") if tok else text


def fetch(params: dict[str, str], tries: int = 4) -> tuple[int, bytes, float]:
    """GET the API with retries on network errors, 429 and 5xx."""
    query = dict(params, securityToken=_token())
    url = f"{API}?{urllib.parse.urlencode(query)}"
    t0 = time.monotonic()
    last = b""
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 (fixed https host)
                return r.status, r.read(), time.monotonic() - t0
        except urllib.error.HTTPError as e:
            code, last = e.code, e.read()
            if code != 429 and code < 500:
                return code, last, time.monotonic() - t0
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            code, last = -1, redact(repr(e)).encode()
        time.sleep(15 * (attempt + 1))
    return code, last, time.monotonic() - t0


def day_bounds_utc(day: date) -> tuple[str, str]:
    start = datetime(day.year, day.month, day.day, tzinfo=MADRID)
    end = start + timedelta(days=1)
    fmt = "%Y%m%d%H%M"
    return start.astimezone(UTC).strftime(fmt), end.astimezone(UTC).strftime(fmt)


def summarise(body: bytes, day: date) -> tuple[int, int, float, float, str, str]:
    """Return (time series, points, covered h, expected h, hash, note).

    Curve type A03 omits a point that repeats the previous value, so the
    number of points says little about completeness. Coverage is measured
    instead from each period's start and end: a complete answer covers the
    whole delivery day once per time series.
    """
    text = body.decode("utf-8", "replace")
    if "<TimeSeries>" not in text:
        reason = re.search(r"<text>(.*?)</text>", text, re.S)
        note = reason.group(1).strip()[:160] if reason else text[:160]
        return 0, 0, 0.0, 0.0, "", redact(note)
    start = datetime(day.year, day.month, day.day, tzinfo=MADRID)
    hours = (
        (start + timedelta(days=1)).astimezone(UTC) - start.astimezone(UTC)
    ).total_seconds() / 3600
    keyed, points, covered = [], 0, 0.0
    for ts in re.findall(r"<TimeSeries>(.*?)</TimeSeries>", text, re.S):
        head = re.sub(r"<Period>.*", "", ts, flags=re.S)
        key = repr(
            re.findall(
                r"<(psrType|businessType|in_Domain.mRID|"
                r"out_Domain.mRID)>([^<]+)<",
                head,
            )
        )
        for per in re.findall(r"<Period>(.*?)</Period>", ts, re.S):
            res = re.search(r"<resolution>PT(\d+)M</resolution>", per)
            step = int(res.group(1)) if res else 60
            p0 = re.search(r"<start>([^<]+)<", per)
            p1 = re.search(r"<end>([^<]+)<", per)
            if p0 and p1:
                covered += (_ts(p1.group(1)) - _ts(p0.group(1))).total_seconds() / 3600
            pts = re.findall(
                r"<position>(\d+)</position>\s*"
                r"<(?:quantity|price.amount)>([^<]+)<",
                per,
            )
            points += len(pts)
            keyed.append((key, p0.group(1) if p0 else "", step, pts))
    keyed.sort()
    n_ts = len({k[0] for k in keyed})
    digest = hashlib.sha256(repr(keyed).encode()).hexdigest()[:10]
    return n_ts, points, round(covered, 2), hours * n_ts, digest, ""


def _ts(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def probe_once(out: Path) -> list[dict[str, str]]:
    now = datetime.now(MADRID)
    today = now.date()
    jobs = []
    for name, (params, _art, _rule) in SERIES.items():
        for offset in (0, -1) if name in ACTUALS else (2, 1, 0):
            day = today + timedelta(days=offset)
            p0, p1 = day_bounds_utc(day)
            jobs.append((name, day, offset, dict(params, periodStart=p0, periodEnd=p1)))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda j: fetch(j[3]), jobs))
    seen = _known_hashes(out / "entsoe_publication_log.csv")
    rows = []
    for (name, day, offset, _p), (code, body, secs) in zip(jobs, results, strict=True):
        n_ts, pts, cov, exp, digest, note = summarise(body, day)
        if code != 200:
            note = f"HTTP {code}: {redact(body.decode('utf-8', 'replace'))[:160]}"
        if digest and (name, str(day), digest) not in seen:
            snap = out / "snapshots" / f"{now:%Y%m%dT%H%M}_{name}_{day:%Y%m%d}.xml.gz"
            snap.parent.mkdir(parents=True, exist_ok=True)
            snap.write_bytes(gzip.compress(body))
        rows.append(
            {
                "probe_madrid": now.isoformat(timespec="seconds"),
                "series": name,
                "delivery_day": str(day),
                "day_offset": f"D{offset:+d}",
                "http": str(code),
                "n_timeseries": str(n_ts),
                "points": str(pts),
                "covered_hours": f"{cov:g}",
                "expected_hours": f"{exp:g}",
                "hash": digest,
                "seconds": f"{secs:.1f}",
                "note": note,
            }
        )
    log = out / "entsoe_publication_log.csv"
    new = not log.exists()
    with log.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)
    return rows


def _known_hashes(log: Path) -> set[tuple[str, str, str]]:
    if not log.exists():
        return set()
    with log.open() as f:
        return {(r["series"], r["delivery_day"], r["hash"]) for r in csv.DictReader(f) if r["hash"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--every", type=float, default=5.0, help="minutes")
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(args.repeat):
        t0 = time.monotonic()
        for r in probe_once(out):
            status = (
                f"{r['covered_hours']}/{r['expected_hours']} h, {r['points']} pts {r['hash']}"
                if r["hash"]
                else f"none ({r['note'][:60]})"
            )
            print(
                f"{r['probe_madrid']} {r['day_offset']} {r['series']:28s} "
                f"http={r['http']} {status} {r['seconds']}s",
                flush=True,
            )
        if i < args.repeat - 1:
            time.sleep(max(0.0, args.every * 60 - (time.monotonic() - t0)))


if __name__ == "__main__":
    main()
