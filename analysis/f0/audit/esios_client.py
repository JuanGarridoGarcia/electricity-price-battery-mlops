"""Minimal, polite ESIOS client for the data audit (step 0.2).

The token is read from the ESIOS_API_TOKEN environment variable and is never
printed or written to disk. Every request is logged (time, indicator, HTTP
status, whether the response was the Imperva anti-bot page) so that the block
rate can be measured (E-002).
"""

from __future__ import annotations

import csv
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.esios.ree.es"
LOG = Path(os.environ.get("ESIOS_LOG", "esios_requests.csv"))


def _log(indicator: str, status: int, blocked: bool, attempt: int) -> None:
    new = not LOG.exists()
    with LOG.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["utc", "indicator", "status", "imperva_block", "attempt"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    indicator, status, int(blocked), attempt])


def get_indicator(indicator: int | str, start: str, end: str,
                  extra: dict | None = None, retries: int = 4,
                  wait_s: float = 30.0) -> dict | None:
    """Return the indicator JSON, or None if every attempt was blocked."""
    token = os.environ["ESIOS_API_TOKEN"]
    params = {"start_date": start, "end_date": end, **(extra or {})}
    url = f"{BASE}/indicators/{indicator}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "Accept": "application/json; application/vnd.esios-api-v1+json",
        "Content-Type": "application/json",
        "x-api-key": token,
    })
    for attempt in range(1, retries + 1):
        status, body = 0, b""
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            status = -1  # network error or timeout: retry like a block
        blocked = b"Incapsula" in body[:2000] or b"<html" in body[:50]
        _log(str(indicator), status, blocked, attempt)
        if status == 200 and not blocked:
            return json.loads(body)
        time.sleep(wait_s * attempt)
    return None
