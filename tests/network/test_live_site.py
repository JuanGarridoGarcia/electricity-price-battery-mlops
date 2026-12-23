"""T-317: the monitoring of the live flow as the public page shows it (step 6.2). It reads
the published site and its API, never the private state. Not run in the CI; run with
`make test-network`.
"""

import json
from typing import Any

import pytest

from electricity_battery.ingest.sources import UrllibHttp
from electricity_battery.monitoring import notices

pytestmark = pytest.mark.network
SITE = "https://juangarridogarcia.github.io/electricity-price-battery-mlops"


def published(path: str) -> bytes:
    answer = UrllibHttp().get(f"{SITE}/{path}", {})
    assert answer.status == 200, path
    return answer.body


def read_api(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(published(f"api/v1/{name}"))
    return found


# T-317
def test_t317_the_published_monitoring_watches_every_live_day_and_warns_only_with_enough() -> None:
    watch, euros = read_api("monitoring.json"), read_api("euros.json")
    evaluated = [d["delivery_day"] for d in euros["days"] if d["euros"]]
    assert evaluated
    page = published("monitoring.html").decode()
    # Every evaluated day has its two means, for the plan used and for each model's plan.
    assert watch["last_paid_day"] == evaluated[-1]
    assert set(evaluated) <= {h["delivery_day"] for h in watch["health"]}
    for subject in ("used", "official", "fallback"):
        for window in ("window_7", "window_28"):
            assert watch["means"][subject][window]["delivery_day"] == evaluated
    # A mean over too few days says nothing, and a warning needs enough judged days.
    week = watch["means"][notices.PLAN]["window_7"]
    for counted, outside, margin in zip(
        week["days_counted"], week["outside"], week["margin"], strict=True
    ):
        if counted < notices.DAYS_NEEDED:
            assert outside is None
            assert margin is None
    assert len(watch["warnings"]) == 2
    still_early = any(w["judged_days"] == 0 for w in watch["warnings"])
    assert ("Not enough days yet" in page) == still_early
    for warning in watch["warnings"]:
        if warning["judged_days"] < notices.IN_A_ROW:
            assert not warning["active"]
