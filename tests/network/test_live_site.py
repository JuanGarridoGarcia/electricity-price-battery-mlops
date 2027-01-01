"""T-317: the monitoring of the live flow as the public page shows it (step 6.2); T-360: the
link of the public demo (step 7.3); T-394: the video of the README (D-107). They read what is
published, never the private state. Not run in the CI; run with
`make test-network`.
"""

import gzip
import json
import re
import struct
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from electricity_battery.ingest.sources import UrllibHttp
from electricity_battery.monitoring import notices
from electricity_battery.public import build, pages, today

pytestmark = pytest.mark.network
SITE = build.ADDRESS.rstrip("/")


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


# T-360
def test_t360_the_link_of_the_demo_works_is_fresh_and_light() -> None:
    # Someone who types the address without https ends on the secure page.
    plain = build.ADDRESS.replace("https://", "http://")
    with urllib.request.urlopen(plain, timeout=60) as answer:  # noqa: S310 (the project's own page)
        assert answer.status == 200
        assert answer.geturl() == build.ADDRESS
        html = answer.read().decode()
    # The flow writes it twice a day.
    updated = datetime.fromisoformat(read_api("index.json")["updated_at"])
    assert timedelta(0) <= datetime.now(UTC) - updated < timedelta(hours=30)
    # What LinkedIn shows of it (T-356), and what a visit weighs as it travels (T-358).
    assert f'<meta property="og:url" content="{build.ADDRESS}">' in html
    assert '<meta property="og:title" content="' in html
    assert '<meta property="og:description" content="' in html
    assert f'<meta property="og:image" content="{build.ADDRESS}assets/card.png">' in html
    assert published("assets/card.png").startswith(b"\x89PNG")
    # The content rule reaches the visitor (D-105, T-385), also on the page of a day.
    assert build.rule_problems(html) == []
    # The two pictures of the README (D-104), drawn from the last plan.
    latest = date.fromisoformat(read_api("latest.json")["delivery_day"])
    for name in today.FILES:
        drawn = published(name).decode()
        assert drawn.startswith("<svg")
        assert pages.week_day(latest) in drawn, name
    for name in (*dict(build.MENU), f"days/{latest}.html"):
        assert build.rule_problems(published(name).decode()) == [], name
    weight = sum(len(published(f"assets/fonts/{name}.woff2")) for name in build.FONTS)
    for name in ("", "assets/site.css", "assets/site.js"):
        sent = UrllibHttp().get(f"{SITE}/{name}", {"Accept-Encoding": "gzip"}).body
        assert gzip.decompress(sent)
        weight += len(sent)
    assert weight < 120_000


# T-394
def test_t394_the_video_of_the_readme_can_be_seen_from_outside() -> None:
    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text()
    link = re.findall(r"https://github\.com/user-attachments/assets/[\w-]+", readme)[0]
    with urllib.request.urlopen(link, timeout=120) as answer:  # noqa: S310 (GitHub, over https)
        assert answer.status == 200
        assert answer.headers["Content-Type"] == "video/mp4"
        video = answer.read(10_000_001)
    assert len(video) <= 10_000_000  # the most that GitHub takes
    # Its own description: a track of picture, one of sound, and how long it is.
    kinds = {video[m.end() + 8 : m.end() + 12] for m in re.finditer(b"hdlr", video)}
    assert {b"vide", b"soun"} <= kinds
    scale, length = struct.unpack(">II", video[(at := video.index(b"mvhd")) + 16 : at + 24])
    assert "in three and a half minutes" in readme
    assert length / scale == pytest.approx(210, abs=10)
