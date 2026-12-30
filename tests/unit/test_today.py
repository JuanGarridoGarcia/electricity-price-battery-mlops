"""T-379 and T-380: the picture of the day of the README (D-104).

It is drawn from the made-up state of `site_samples` (never real data, T-14), as the daily
flow draws it, and its words and shapes are read back and compared with the API. How it looks
in a browser is in tests/browser/test_readme_picture.py.
"""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from html import unescape
from pathlib import Path
from typing import Any

import pytest

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.public import build, charts, content, today
from tests.unit import site_samples as ss
from tests.unit.test_site import API, make_site, read_json

SHAPES = dict(zip(today.FILES, (today.COMPUTER, today.PHONE), strict=True))


def said(svg: str) -> list[str]:
    """Each line of text of the picture, in order, with ordinary signs."""
    lines = re.findall(r"<text[^>]*>(.*?)</text>", svg)
    return [unescape(re.sub(r"<[^>]+>", "", x)).replace(charts.MINUS, "-") for x in lines]


def painted(svg: str, colour: str, shape: today.Shape, count: int) -> list[int]:
    """The periods whose column has that colour."""
    found = re.search(rf'<path d="([^"]+)" fill="{colour}"/>', svg)
    step = shape.chart_width / count
    lefts = [float(x) for x in re.findall(r"M(-?[\d.]+) ", found[1])] if found else []
    return [round((x - shape.left) / step - 0.08) for x in lefts]


def fills(svg: str) -> list[float]:
    """What each battery holds, from 0 to 1."""
    return [float(h) / 104 for h in re.findall(r'width="36" height="([\d.]+)" rx="5"', svg)]


def problems_with(svg: str, shape: today.Shape, latest: Any, euros: Any) -> list[str]:
    """Where the picture and the API differ."""
    found = []
    lines = said(svg)
    whole = " ".join(lines)
    day = date.fromisoformat(latest["delivery_day"])
    if f"Its bet for {day:%A} {day.day} {day:%B}" not in whole:
        found.append("the day of the bet")
    charge, discharge = latest["periods"]["charge_mw"], latest["periods"]["discharge_mw"]
    count = len(charge)
    trades = any(charge) or any(discharge)
    expects = f"It expects to earn {latest['planned_euros'] or 0:,.2f} €."
    if trades != (expects in whole):
        found.append("the euros it expects")
    if count:
        buys = [i for i, power in enumerate(charge) if power]
        sells = [i for i, power in enumerate(discharge) if power]
        if painted(svg, "#fff", shape, count) != buys:
            found.append("the hours in which it buys")
        if painted(svg, today.YELLOW, shape, count) != sells:
            found.append("the hours in which it sells")
        rest = [i for i in range(count) if i not in buys + sells]
        if painted(svg, today.BLUE, shape, count) != rest:
            found.append("the hours in which it waits")
    paid = [d for d in euros["days"] if d["euros"]][-5:]
    rows = [line for line in lines if re.fullmatch(r"-?[\d,]+ €", line)]
    if rows != [f"{round(d['euros']['used']):,} €" for d in paid]:
        found.append("the euros of the days paid")
    days = [date.fromisoformat(d["delivery_day"]) for d in paid]
    if lines[len(lines) - 3 * len(days) :][2::3] != [f"{d.day} {d:%b}" for d in days]:
        found.append("the days paid")
    held = [max(0.0, min(1.0, d["capture_rate"] or 0.0)) for d in paid]
    if fills(svg) != pytest.approx(held, abs=1e-3):
        found.append("what the batteries hold")
    return found


FIRST = ss.FIRST
CASES = {
    "a usual week": ss.Layout(days=9, evaluated=8),
    "the change of year": ss.Layout(first=date(2026, 12, 28), days=6, evaluated=5),
    "the plan of last resort": ss.Layout(days=5, evaluated=4, safety={FIRST + timedelta(days=4)}),
    "no plan": ss.Layout(days=5, evaluated=4, idle={FIRST + timedelta(days=4)}),
    "a day paid without a plan": ss.Layout(days=5, evaluated=4, idle={FIRST + timedelta(days=2)}),
    "two days paid": ss.Layout(days=3, evaluated=2),
    "none paid yet": ss.Layout(days=1, evaluated=0),
    "a day of 23 hours": ss.Layout(first=date(2026, 3, 27), days=3, evaluated=2),
    "a day of 25 hours": ss.Layout(first=date(2026, 10, 23), days=3, evaluated=2),
}


# T-379
@pytest.mark.parametrize("case", CASES)
def test_t379_the_picture_of_the_day_says_what_the_api_says(tmp_path: Path, case: str) -> None:
    folder, site = make_site(tmp_path, CASES[case])
    latest = read_json(folder, f"{API}/latest.json")
    euros = read_json(folder, f"{API}/euros.json")
    for name, shape in SHAPES.items():
        svg = (folder / name).read_text()
        assert problems_with(svg, shape, latest, euros) == [], name
        whole = " ".join(said(svg))
        # A day that is not paid yet never shows 0 €, nor its battery.
        assert len(fills(svg)) == min(5, CASES[case].evaluated)
        assert ("No day paid yet" in whole) == (not site.evaluated)
        assert ("Plan C, made on" in whole) == (latest["plan_used"] == "safety")
        assert ("No plan was ready in time" in whole) == (latest["plan_used"] == "idle")
        # The same in words, for who cannot see it.
        described = re.search(r'<desc id="b">(.*?)</desc>', svg)
        assert described
        for d in site.evaluated[-5:]:
            assert f"{d.delivery_day.day} {d.delivery_day:%B}: " in described[1]


# T-379
@pytest.mark.parametrize(("first", "periods"), [(date(2026, 3, 27), 92), (date(2026, 10, 23), 100)])
def test_t379_each_hour_is_under_its_column_when_the_clock_changes(
    tmp_path: Path, first: date, periods: int
) -> None:
    folder, site = make_site(tmp_path, ss.Layout(first=first, days=3, evaluated=2))
    latest = site.latest
    assert latest is not None
    assert len(latest.periods) == periods
    svg = (folder / today.FILES[0]).read_text()
    shape = today.COMPUTER
    for word in ("06:00", "12:00", "18:00"):
        found = re.search(rf'<text x="([\d.]+)"[^>]*>{word}</text>', svg)
        assert found
        at = latest.periods[round((float(found[1]) - shape.left) / shape.chart_width * periods)]
        assert f"{at.start.astimezone(MADRID):%H:%M}" == word


def edge_cases(site: content.Site) -> dict[str, content.Site]:
    """Days that the made-up state does not have: losses, no trades and the longest words."""
    assert site.latest is not None
    *before, last = site.days
    wednesday = date(2026, 9, 30)  # the longest day in words
    lost = replace(before[-2], euros={"used": -1234.56}, capture_rate=-0.12)
    nothing = replace(before[-1], euros={"used": 0.0}, capture_rate=None)
    still = [replace(p, charge_mw=0.0, discharge_mw=0.0) for p in last.periods]
    long = [
        replace(d, delivery_day=wednesday - timedelta(days=5 - k), euros={"used": -1234.56},
                capture_rate=-1.12)
        for k, d in enumerate([last] * 5)
    ]  # fmt: skip
    made = datetime(2026, 9, 29, 9, 40, tzinfo=UTC)
    dear = replace(last, delivery_day=wednesday, used="safety", made_at=made, planned_euros=1234.56)
    below = [replace(p, forecast=p.forecast - 60.0) for p in last.periods]
    return {
        "a day with losses": replace(site, days=[*before[:-2], lost, nothing, last]),
        "a day without trades": replace(
            site, days=[*before, replace(last, periods=still, planned_euros=0.0)]
        ),
        "the longest words": replace(site, days=[*long, dear]),
        "the longest words without trades": replace(
            site, days=[*long, replace(dear, periods=still, planned_euros=0.0)]
        ),
        "prices below zero": replace(site, days=[*long, replace(dear, periods=below)]),
    }


# T-379
def test_t379_losses_and_days_without_trades_are_told_as_they_are(tmp_path: Path) -> None:
    _, site = make_site(tmp_path, ss.Layout(days=7, evaluated=6))
    cases = edge_cases(site)
    for name, shape in SHAPES.items():
        drawn = {case: today.pictures(s)[name] for case, s in cases.items()}
        losses = drawn["a day with losses"]
        assert said(losses)[-6:-3] == ["-12%", "-1,235 €", said(losses)[-4]]
        # A day paid whose maximum is 0 € has no share: nothing is made up.
        assert said(losses)[-3:-1] == [charts.MISSING, "0 €"]
        assert fills(losses)[-2:] == [0.0, 0.0]
        still = drawn["a day without trades"]
        assert "The prices are too flat to trade." in " ".join(said(still))
        assert "It expects" not in " ".join(said(still))
        assert "buys" not in said(still)
        assert painted(still, today.YELLOW, shape, 96) == []
        # The check can fail: another plan, another payment and another day.
        folder, _ = make_site(tmp_path / f"other{shape.width}", ss.Layout(days=9, evaluated=8))
        latest = read_json(folder, f"{API}/latest.json")
        euros = read_json(folder, f"{API}/euros.json")
        wrong = problems_with(losses, shape, latest, euros)
        assert {"the day of the bet", "the euros of the days paid"} <= set(wrong)
        assert "the hours in which it buys" in problems_with(still, shape, latest, euros)


# T-380
def test_t380_the_picture_carries_all_it_needs_and_is_only_a_drawing(tmp_path: Path) -> None:
    folder, _ = make_site(tmp_path)
    for name in today.FILES:
        svg = (folder / name).read_text()
        assert build.picture_problems(svg) == []
        assert len(svg.encode()) < 150 * 1024
        assert svg.count("url(data:font/woff2;base64,") == 3
        for bad, why in {
            "<script>x()</script>": "holds more than a drawing",
            '<rect onclick="x()"/>': "holds more than a drawing",
            '<image href="data:image/png;base64,AA"/>': "holds more than a drawing",
            '<rect fill="url(https://example.org/a.svg)"/>': "asks for another file "
            "['https://example.org/a.svg']",
            "<style>@import 'x.css'</style>": "asks for another file []",
            f"<desc>{'x' * 150 * 1024}</desc>": "over 153600",
        }.items():
            found = build.picture_problems(svg.replace("</svg>", f"{bad}</svg>"))
            assert any(why in problem for problem in found), bad
