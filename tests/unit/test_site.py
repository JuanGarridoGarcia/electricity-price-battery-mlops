"""T-272 to T-279 and T-281 to T-283: the public page and its read-only API (step 5.2,
D-079 to D-081). T-280 (the workflow that publishes it) is in test_workflows.py.

The state is the made-up one of `site_samples` (never real data, T-14); the page is built
from it as the daily workflow builds it from the state pulled from S3.
"""

import hashlib
import json
import re
import struct
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery.clean.table import build_clean, clean_path
from electricity_battery.cli import main as cli_main
from electricity_battery.ingest.tables import OMIE_PRICES, RawStore
from electricity_battery.live.state import LiveStore
from electricity_battery.public import build, charts, content, today
from electricity_battery.public import test_year as years
from tests.unit import site_samples as ss
from tests.unit.quality_samples import omie_rows, price_at

FIRST = ss.FIRST
API = "api/v1"
PAGES = {
    "index.html", "how-it-works.html", "day-by-day.html", "monitoring.html", "beat-the-model.html",
}  # fmt: skip


def make_site(tmp_path: Path, layout: ss.Layout | None = None) -> tuple[Path, content.Site]:
    data = tmp_path / "data"
    prices = ss.make_state(data, layout)
    site = content.collect(LiveStore(data), prices, years.load())
    folder = tmp_path / "site"
    build.write_site(site, folder)
    return folder, site


def read_json(folder: Path, relative: str) -> Any:
    return json.loads((folder / relative).read_text())


def fingerprints(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def svg_data(html: str, chart_id: str) -> dict[str, Any]:
    """The hover data of one chart of a page."""

    class Finder(HTMLParser):
        found: dict[str, Any] | None = None

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            values = dict(attrs)
            if tag == "svg" and values.get("id") == chart_id:
                self.found = {
                    k.removeprefix("data-"): json.loads(v or "null")
                    for k, v in values.items()
                    if k in ("data-labels", "data-names", "data-rows", "data-units", "data-slots")
                }

    finder = Finder()
    finder.feed(html)
    assert finder.found is not None, chart_id
    return finder.found


def svg_of(html: str, chart_id: str) -> str:
    match = re.search(rf'<svg class="chart" id="{chart_id}".*?</svg>', html, re.DOTALL)
    assert match, chart_id
    return match.group(0)


# ---------------------------------------------------------------- T-272


# T-272
def test_the_site_is_made_only_from_the_saved_results_and_is_reproducible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = ss.Layout(days=5, evaluated=3)
    folder, site = make_site(tmp_path, layout)
    days = [d.isoformat() for d in layout.all_days()]
    files = set(fingerprints(folder))
    expected = {
        *PAGES,
        "assets/site.css",
        "assets/site.js",
        "assets/game.js",
        *build.FIXED,
        *today.FILES,
        *(f"assets/fonts/{name}-OFL.txt" for name in build.FONTS),
        f"{API}/index.json",
        f"{API}/latest.json",
        f"{API}/euros.json",
        f"{API}/monitoring.json",
        f"{API}/test_year.json",
        build.MARKER,
    }
    expected |= {f"days/{d}.html" for d in days} | {f"{API}/days/{d}.json" for d in days}
    assert files == expected
    # The same results give the same bytes: no time of the build anywhere.
    again = tmp_path / "again"
    build.write_site(site, again)
    assert fingerprints(again) == fingerprints(folder)
    # The command builds from DATA_DIR and refuses a state without any run (an empty page
    # must never replace the published one).
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    assert cli_main(["site", "build", "--out", str(tmp_path / "cmd")]) == 0
    assert (tmp_path / "cmd" / "index.html").exists()
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "nothing"))
    assert cli_main(["site", "build", "--out", str(tmp_path / "empty")]) == 1
    assert not (tmp_path / "empty").exists()
    # It only empties a folder it wrote itself.
    stranger = tmp_path / "stranger"
    stranger.mkdir()
    (stranger / "notes.txt").write_text("mine")
    with pytest.raises(build.PublicSiteError, match="not written by this command"):
        build.write_site(site, stranger)
    assert (stranger / "notes.txt").exists()


# ---------------------------------------------------------------- T-273


# T-273
def test_every_endpoint_has_its_fields_and_the_saved_values(tmp_path: Path) -> None:
    layout = ss.Layout(days=4, evaluated=3)
    folder, _ = make_site(tmp_path, layout)
    live = LiveStore(tmp_path / "data")
    index = read_json(folder, f"{API}/index.json")
    days = [d.isoformat() for d in layout.all_days()]
    assert index["version"] == "v1"
    assert [d["delivery_day"] for d in index["days"]] == days
    assert index["latest"] == days[-1]
    assert index["first_live_day"] == days[0]
    for entry in index["days"]:
        assert (folder / API / entry["api"]).exists()
        assert (folder / API / entry["page"]).resolve().exists()
    assert read_json(folder, f"{API}/latest.json") == read_json(
        folder, f"{API}/days/{days[-1]}.json"
    )
    for day in layout.all_days():
        found = read_json(folder, f"{API}/days/{day.isoformat()}.json")
        plan = live.plan("official", day)
        forecast = live.forecast("official", day)
        assert plan is not None
        assert forecast is not None
        rows = plan.rows.sort("delivery_start")
        periods = found["periods"]
        assert found["resolution_min"] == 15
        assert len(periods["start"]) == rows.height == 96
        assert periods["forecast"] == pytest.approx(rows["forecast_price"].to_list(), abs=0.006)
        assert periods["low"] == pytest.approx(forecast["calibrated_q10"].to_list(), abs=0.006)
        assert periods["high"] == pytest.approx(forecast["calibrated_q90"].to_list(), abs=0.006)
        for column in ("charge_mw", "discharge_mw", "stored_mwh"):
            assert periods[column] == pytest.approx(rows[column].to_list(), abs=0.0006)
        assert found["planned_euros"] == pytest.approx(rows["planned_euros"][0], abs=0.006)
        assert found["plan_used"] == "official"
        evaluation = live.evaluation(day)
        if evaluation is None:
            assert found["euros"] is None
            assert periods["price"] == [None] * 96
            continue
        euros = dict(zip(evaluation["strategy"], evaluation["euros"], strict=True))
        assert found["euros"] == pytest.approx(euros, abs=0.006)
        assert found["max_euros"] == pytest.approx(evaluation["max_euros"][0], abs=0.006)
        real = ss.made_up_prices(day)["price"].to_list()
        assert periods["price"] == pytest.approx(real, abs=0.006)
    euros_api = read_json(folder, f"{API}/euros.json")
    assert euros_api["evaluated_days"] == 3
    assert euros_api["pending_days"] == [days[-1]]
    test = read_json(folder, f"{API}/test_year.json")
    assert test["simulated"] is True
    assert len(test["days"]) == 365


# ---------------------------------------------------------------- T-274


# T-274
def test_the_charts_carry_the_numbers_of_the_api(tmp_path: Path) -> None:
    layout = ss.Layout(days=2, evaluated=1)
    folder, _ = make_site(tmp_path, layout)
    columns = ("forecast", "low", "high", "price", "charge_mw", "discharge_mw", "stored_mwh")
    for day, evaluated in ((FIRST, True), (FIRST + timedelta(days=1), False)):
        html = (folder / "days" / f"{day.isoformat()}.html").read_text()
        api = read_json(folder, f"{API}/days/{day.isoformat()}.json")["periods"]
        shown = svg_data(html, "day-prices")
        assert len(shown["rows"]) == len(shown["labels"]) == 96
        for k, name in enumerate(columns):
            assert [row[k] for row in shown["rows"]] == api[name], name
        svg = svg_of(html, "day-prices")
        assert 'class="range"' in svg
        assert 'class="line forecast"' in svg
        # The real price is drawn only once the day is evaluated.
        assert ('class="line real"' in svg) is evaluated
        # The marks under the chart cover the quarter-hours in which the battery works, and
        # join those with a pause of up to two between them.
        for lane, name in (("buys", "charge_mw"), ("sells", "discharge_mw")):
            marks = re.findall(rf'<i class="{lane}" style="left:([\d.]+)%;width:([\d.]+)%"', html)
            covered = set()
            for left, width in marks:
                first = round(float(left) * 0.96)
                covered |= set(range(first, first + round(float(width) * 0.96)))
            works = {i for i, power in enumerate(api[name]) if power}
            assert works
            assert works <= covered
            assert all({i - 1, i - 2} & works or {i + 1, i + 2} & works for i in covered - works)
    # The axis covers negative prices.
    negative = content.Day(
        delivery_day=FIRST,
        used="official",
        reason="",
        made_at=None,
        planned_euros=None,
        periods=[
            content.Period(start, 15, -30.0 if i == 50 else 40.0, None, None,
                           -55.0 if i == 50 else 41.0, 0.0, 0.0, 0.0)
            for i, start in enumerate(ss.made_up_prices(FIRST)["delivery_start"])
        ],
        plans_made={},
        euros={"used": 1.0},
        max_euros=2.0,
        capture_rate=0.5,
    )  # fmt: skip
    drawn = charts.prices([negative], "neg", "A day with a negative price")
    marks = re.findall(r'<span class="y"[^>]*>([^<]+)<', drawn)
    assert min(float(m.replace(charts.MINUS, "-")) for m in marks) <= -55.0


# ---------------------------------------------------------------- T-275


# T-275
def test_euros_add_up_pending_days_are_not_zero_and_each_day_says_its_plan(tmp_path: Path) -> None:
    idle = FIRST + timedelta(days=1)
    safety = FIRST + timedelta(days=2)
    layout = ss.Layout(days=5, evaluated=4, idle={idle}, safety={safety})
    folder, site = make_site(tmp_path, layout)
    live = LiveStore(tmp_path / "data")
    euros = read_json(folder, f"{API}/euros.json")
    evaluated = layout.all_days()[:4]
    for strategy in content.COMPARED:
        expected = 0.0
        for d in evaluated:
            frame = live.evaluation(d)
            assert frame is not None
            expected += float(frame.filter(pl.col("strategy") == strategy)["euros"][0])
        assert euros["totals"][strategy] == pytest.approx(expected, abs=0.01)
    total = euros["totals"]
    assert euros["capture_rate"] == pytest.approx(
        total["used"] / total["perfect_foresight"], abs=1e-4
    )
    for row in euros["days"]:
        assert row["capture_rate"] == pytest.approx(
            row["euros"]["used"] / row["euros"]["perfect_foresight"], abs=1e-4
        )
    # The idle day earns nothing; the safety day is paid as the safety plan.
    by_day = {r["delivery_day"]: r for r in euros["days"]}
    assert by_day[idle.isoformat()]["plan_used"] == "idle"
    assert by_day[idle.isoformat()]["euros"]["used"] == 0.0
    assert by_day[safety.isoformat()]["plan_used"] == "safety"
    # The day not evaluated is pending, never 0, and stays out of the totals.
    pending = layout.all_days()[4].isoformat()
    assert euros["pending_days"] == [pending]
    assert pending not in by_day
    diary = (folder / "day-by-day.html").read_text()
    place = re.search(rf'<a href="days/{pending}\.html" class="pending">(.*?)</a>', diary)
    assert place
    assert "next" in place.group(1)
    assert "%" not in place.group(1)
    page = (folder / "days" / f"{pending}.html").read_text()
    assert "This day is not paid yet" in page
    assert "It earned" not in page
    assert "Who won" not in page
    assert "the battery stays idle" in (folder / "days" / f"{idle.isoformat()}.html").read_text()
    safety_page = (folder / "days" / f"{safety.isoformat()}.html").read_text()
    assert "Plan C: no forecast was ready in time" in safety_page
    assert [d.used for d in site.days] == ["official", "idle", "safety", "official", "official"]


# ---------------------------------------------------------------- T-276


# T-276
def test_the_test_year_is_that_of_step_4_5_without_prices_and_marked_as_simulated(
    tmp_path: Path,
) -> None:
    path = Path(years.__file__).with_name(years.FILE)
    assert path.stat().st_size < 100 * 1024
    found = years.load()
    summary = years.summary(found)
    # docs/promotion.md (D-069): 203.60 € a day, 94.0 % of 216.59, +8.56 over the 7-day mean.
    assert summary["days"] == 365
    assert (summary["first"], summary["last"]) == ("2025-12-01", "2026-11-30")
    assert summary["euros_per_day"][years.CHAMPION] == pytest.approx(203.60, abs=0.01)
    assert summary["euros_per_day"]["perfect_foresight"] == pytest.approx(216.59, abs=0.01)
    assert summary["capture_rate"] * 100 == pytest.approx(94.0, abs=0.1)
    assert summary["gain_over_mean7"] == pytest.approx(8.56, abs=0.01)
    # Only euros per day and strategy: no price, nothing per period.
    for day in found["days"]:
        assert set(day) == {"delivery_day", *years.STRATEGIES}
    assert "price" not in path.read_text()
    folder, _ = make_site(tmp_path)
    assert "a simulation with the real prices" in (folder / "day-by-day.html").read_text()
    assert "the battery is simulated" in (folder / "index.html").read_text()
    # The extraction refuses results that lack a strategy.
    rows = pl.DataFrame(
        {
            "battery": ["reference"] * 2,
            "strategy": [years.CHAMPION, "mean7"],
            "delivery_day": [date(2025, 12, 1)] * 2,
            "euros": [1.0, 2.0],
        }
    )
    with pytest.raises(years.TestYearError, match="lacks"):
        years.extract(rows)


# ---------------------------------------------------------------- T-277


# T-277
def test_no_secret_nor_forbidden_data_reaches_the_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = {
        "ESIOS_API_TOKEN": "esios-made-up-token-0123456789",
        "ENTSOE_API_TOKEN": "entsoe-made-up-token-0123456789",
        "GITHUB_TOKEN": "ghs_madeupmadeupmadeupmadeup01",
    }
    for name, value in fake.items():
        monkeypatch.setenv(name, value)
    data = tmp_path / "data"
    ss.make_state(data)
    live = LiveStore(data)
    # A run record that holds what must never be published.
    live.save_run(
        "r5",
        {
            "run_id": "r5",
            "started_at": "2026-12-21T08:35:00+00:00",
            "ended_at": "2026-12-21T09:35:00+00:00",
            "where": f"s3://electricity-battery-state-123456789012 {fake['ESIOS_API_TOKEN']}",
            "problems": {"x": "arn:aws:iam::123456789012:role/electricity-battery-daily"},
        },
    )
    folder = tmp_path / "site"
    build.build(data, folder)
    text = "".join(p.read_bytes().decode(errors="ignore") for p in folder.rglob("*") if p.is_file())
    for value in fake.values():
        assert value not in text
    assert "123456789012" not in text
    assert "arn:aws" not in text
    assert "s3://" not in text
    assert build.check(folder, list(fake.values())) == []
    # The check finds each kind of problem.
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "index.html").write_text(f"<p>{fake['ENTSOE_API_TOKEN']} 123456789012</p>")
    (bad / "data.parquet").write_bytes(b"PAR1")
    (bad / "extra.json").write_text(json.dumps({"version": "v1", "demand_forecast": [1, 2]}))
    # Built at run time so that the secrets hook (gitleaks) does not take it for a real key.
    (bad / "keys.js").write_text(f"var key = '{'AKIA' + 'ABCDEFGHIJKLMNOP'}';")
    # Of the files that are not text, only the project's own, and unchanged.
    (bad / "photo.png").write_bytes(b"\x89PNG")
    (bad / "notes.txt").write_text("mine")
    # Of the drawings, only the two pictures of the day (D-104), and they are checked too.
    (bad / "logo.svg").write_text("<svg></svg>")
    (bad / "assets" / "fonts").mkdir(parents=True)
    fonts = folder / "assets" / "fonts"
    (bad / "assets" / "fonts" / "inter.woff2").write_bytes((fonts / "inter.woff2").read_bytes())
    (bad / "assets" / "fonts" / "caveat.woff2").write_bytes(b"another font")
    (bad / "assets" / "today.svg").write_text(f"<svg>{fake['ESIOS_API_TOKEN']}</svg>")
    problems = build.check(bad, list(fake.values()))
    assert problems == [
        "assets/fonts/caveat.woff2: is not the one of the project",
        "assets/today.svg: holds a secret of the environment",
        "data.parquet: a .parquet file is not allowed",
        "extra.json: fields not on the list ['demand_forecast']",
        "index.html: holds a secret of the environment",
        "index.html: holds an AWS account number",
        "index.html: does not carry the content rule",
        "keys.js: holds an AWS key",
        f"keys.js: {(bad / 'keys.js').stat().st_size} bytes, over 0",
        "logo.svg: a .svg file is not allowed",
        "notes.txt: a .txt file is not allowed",
        "photo.png: a .png file is not allowed",
    ]
    # A site that fails the check is never left to publish.
    monkeypatch.setattr(build, "check", lambda folder, secrets: ["made-up problem"])
    with pytest.raises(build.PublicSiteError, match="made-up problem"):
        build.build(data, tmp_path / "refused")
    assert not (tmp_path / "refused").exists()


# ---------------------------------------------------------------- T-278


# T-278
def test_every_page_cites_the_sources_and_says_the_battery_is_simulated(tmp_path: Path) -> None:
    folder, site = make_site(tmp_path)
    pages = sorted(folder.rglob("*.html"))
    assert len(pages) == len(PAGES) + len(site.days)
    assert site.updated_at is not None
    updated = build.updated_at(site.updated_at)
    for page in pages:
        html = page.read_text()
        for source, link in (
            ("OMIE", "https://www.omie.es/"),
            ("Red Eléctrica de España (REE), ESIOS", "https://www.esios.ree.es/"),
            ("MIBGAS", "https://www.mibgas.es/"),
            ("ENTSO-E Transparency Platform", "https://transparency.entsoe.eu/"),
        ):
            assert f'<a href="{link}">{source}</a>' in html, (page.name, source)
        assert f"last updated {updated}" in html
        assert "The battery is simulated" in html
        assert "not investment advice" in html


# ---------------------------------------------------------------- T-279


# T-279
def test_pages_load_nothing_from_elsewhere_and_charts_need_no_script(tmp_path: Path) -> None:
    folder, _ = make_site(tmp_path)
    for page in folder.rglob("*.html"):
        html = page.read_text()
        assert build.external_resources(html) == [], page.name
        for svg in re.findall(r'<svg class="chart".*?</svg>', html, re.DOTALL):
            assert re.search(r'role="img" aria-label="[^"]{10,}"', svg), page.name
            assert "<path" in svg or "<rect" in svg  # drawn by the page itself
    # Two scripts of the project, small, that only read files already written of this site.
    assets = folder / "assets"
    style = (assets / "site.css").read_text()
    assert build.style_resources(style) == []
    assert set(re.findall(r"url\(([^)]+)\)", style)) == {
        f"fonts/{name}.woff2" for name in build.FONTS
    }
    for name, limit, reads in (
        ("site.js", 10, ["link.href"]),
        ("game.js", 20, ['"api/v1/days/" + next + ".json"']),
    ):
        text = (assets / name).read_text()
        assert (assets / name).stat().st_size < limit * 1024
        assert re.findall(r"fetch\((.*?)\)[.;\n]", text) == reads, name
        assert "://" not in text
        assert "eval(" not in text
    assert "innerHTML" not in (assets / "site.js").read_text()
    # The rule can fail.
    sample = (
        '<script src="https://cdn.example.com/chart.js"></script>'
        '<link rel="stylesheet" href="//fonts.example.com/a.css">'
        '<img src="assets/local.png"><a href="https://www.omie.es/">OMIE</a>'
    )
    assert build.external_resources(sample) == [
        "https://cdn.example.com/chart.js",
        "//fonts.example.com/a.css",
    ]
    assert build.style_resources('@import "a.css";b{src:url("https://x.example/a.woff2")}') == [
        "@import",
        "https://x.example/a.woff2",
    ]


# ---------------------------------------------------------------- T-281


# T-281
def test_unusual_states_build_without_breaking(tmp_path: Path) -> None:
    # No live day yet: only the test year.
    data = tmp_path / "none" / "data"
    live = LiveStore(data)
    live.save_run(
        "r0", {"run_id": "r0", "started_at": "2026-12-20T14:49:00+00:00",
               "ended_at": "2026-12-20T15:10:00+00:00"},
    )  # fmt: skip
    built = build.build(data, tmp_path / "none" / "site")
    assert built.days == 0
    assert "No live day yet" in (tmp_path / "none" / "site" / "index.html").read_text()
    # A day planned but not evaluated, an idle day and both clock-change days.
    spring, autumn = date(2026, 3, 29), date(2026, 10, 25)
    layout = ss.Layout(
        first=date(2026, 3, 27), days=2, evaluated=1, idle={date(2026, 3, 28)},
        extra=[spring, autumn],
    )  # fmt: skip
    folder, site = make_site(tmp_path / "odd", layout)
    by_day = {d.delivery_day: d for d in site.days}
    assert by_day[date(2026, 3, 28)].periods == []
    idle_page = (folder / "days" / "2026-03-28.html").read_text()
    assert "stays idle" in idle_page
    assert '<svg class="chart"' not in idle_page
    assert len(by_day[spring].periods) == 92
    assert len(by_day[autumn].periods) == 100
    for day in (spring, autumn):
        api = read_json(folder, f"{API}/days/{day.isoformat()}.json")
        assert len(api["periods"]["start"]) == len(by_day[day].periods)
        assert api["euros"] is None  # not evaluated: pending


# ---------------------------------------------------------------- T-282


# T-282
def test_times_are_madrid_times_also_on_clock_change_days(tmp_path: Path) -> None:
    autumn = date(2026, 10, 25)
    layout = ss.Layout(first=date(2026, 10, 24), days=2, evaluated=2)
    folder, _ = make_site(tmp_path, layout)
    api = read_json(folder, f"{API}/days/{autumn.isoformat()}.json")
    starts = api["periods"]["start"]
    assert starts[0] == "2026-10-25T00:00:00+02:00"
    assert starts[-1] == "2026-10-25T23:45:00+01:00"
    # 02:00 to 02:59 happens twice: once in summer time, once in winter time.
    twice = [s for s in starts if s[11:13] == "02"]
    assert len(twice) == 8
    assert len(set(twice)) == 8
    labels = svg_data((folder / "days" / "2026-10-25.html").read_text(), "day-prices")["labels"]
    assert len(labels) == len(set(labels)) == 100
    assert "02:00 (UTC+2)" in labels
    assert "02:00 (UTC+1)" in labels
    assert api["made_at"] == "2026-10-24T11:02:00+02:00"
    winter = read_json(folder, f"{API}/days/2026-10-24.json")
    assert winter["made_at"] == "2026-10-23T11:02:00+02:00"
    index = read_json(folder, f"{API}/index.json")
    assert index["updated_at"].endswith(("+01:00", "+02:00"))
    # An ordinary day has plain labels.
    ordinary = svg_data((folder / "days" / "2026-10-24.html").read_text(), "day-prices")
    assert ordinary["labels"][:2] == ["00:00", "00:15"]


# ---------------------------------------------------------------- T-283


# T-283
def test_pages_stay_small(tmp_path: Path) -> None:
    layout = ss.Layout(first=date(2025, 12, 22), days=365, evaluated=364)
    folder, _ = make_site(tmp_path, layout)
    for name in PAGES:
        assert (folder / name).stat().st_size < build.INDEX_BUDGET, name
    for page in (folder / "days").glob("*.html"):
        assert page.stat().st_size < build.DAY_BUDGET, page.name
    assert build.check(folder, []) == []
    # The check finds pages over their budget.
    home = folder / "index.html"
    home.write_text(home.read_text().ljust(build.INDEX_BUDGET * 2, "\n"))
    size = home.stat().st_size
    assert size > build.INDEX_BUDGET
    assert build.check(folder, []) == [f"index.html: {size} bytes, over {build.INDEX_BUDGET}"]


# ---------------------------------------------------------------- T-385


# T-385
def test_t385_every_page_carries_the_content_rule_before_it_loads_anything(tmp_path: Path) -> None:
    folder, site = make_site(tmp_path)
    found = sorted(folder.rglob("*.html"))
    assert len(found) == len(PAGES) + len(site.days)
    for page in found:
        assert build.rule_problems(page.read_text()) == [], page.name
    # What it allows: files of the same site, and the icon, which is inside the page.
    allowed = dict(part.split(" ", 1) for part in build.POLICY.split("; "))
    assert allowed == {
        "default-src": "'none'",
        "script-src": "'self'",
        "style-src": "'self' 'unsafe-inline'",
        "img-src": "'self' data:",
        "font-src": "'self'",
        "connect-src": "'self'",
        "base-uri": "'none'",
        "form-action": "'none'",
    }


# T-385
def test_t385_a_page_without_the_rule_is_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, site = make_site(tmp_path)
    good = (folder / "index.html").read_text()
    rule = re.search(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n', good)
    assert rule
    without = good.replace(rule[0], "")
    missing = ["does not carry the content rule"]
    for wrong, said in (
        (without, missing),
        (good.replace("script-src &#39;self&#39;", "script-src *"), missing),
        (good.replace(rule[0], rule[0] * 2), missing),
        (
            without.replace("</head>", f"{rule[0]}</head>"),
            ["loads something before the content rule"],
        ),
        (
            good.replace("</body>", "<script>var a = 1;</script></body>"),
            ["has a script written inside ['<script>']"],
        ),
        (
            good.replace("<body>", '<body onload="a()"><a href=" JavaScript:a()">a</a>'),
            ["has a script written inside ['onload', 'href=javascript:']"],
        ),
    ):
        assert wrong != good
        assert build.rule_problems(wrong) == said
    # One page is enough to stop the publication, also a page of a day.
    name = f"days/{site.days[0].delivery_day}.html"
    page = folder / name
    page.write_text(page.read_text().replace(rule[0], ""))
    assert build.check(folder, []) == [f"{name}: {missing[0]}"]
    write = build.write_site

    def forgets(*args: Any) -> build.Built:
        made = write(*args)
        (args[1] / "index.html").write_text(without)
        return made

    monkeypatch.setattr(build, "write_site", forgets)
    with pytest.raises(build.PublicSiteError, match="does not carry the content rule"):
        build.build(tmp_path / "data", tmp_path / "refused")
    assert not (tmp_path / "refused").exists()


# ---------------------------------------------------------------- T-356


class _Preview(HTMLParser):
    """What a site such as LinkedIn reads of a page to show its link."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: dict[str, list[str]] = {}
        self.title = ""
        self._in_title = False
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        self._in_title = tag == "title" and not self.title
        if tag == "meta" and "http-equiv" not in found:  # those are for the browser
            name = str(found.get("property") or found.get("name"))
            self.tags.setdefault(name, []).append(str(found.get("content")))

    def handle_endtag(self, tag: str) -> None:
        self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


# T-356
def test_t356_every_page_says_what_a_pasted_link_shows(tmp_path: Path) -> None:
    folder, site = make_site(tmp_path)
    pages = {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob("*.html")}
    assert len(pages) == len(PAGES) + len(site.days)
    size = struct.unpack(">II", (folder / "assets" / "card.png").read_bytes()[16:24])
    assert size == (1200, 630)  # what LinkedIn asks for
    assert (folder / "assets" / "card.png").stat().st_size < 1_000_000
    for name, html in pages.items():
        preview = _Preview(html)
        assert all(len(values) == 1 for values in preview.tags.values()), name
        tags = {key: values[0] for key, values in preview.tags.items()}
        assert tags["og:title"] == preview.title, name
        assert 20 <= len(preview.title) <= 70, name
        assert tags["og:description"] == tags["description"], name
        assert 60 <= len(tags["description"]) <= 160, name
        assert "simulated battery" in tags["description"], name
        assert not re.search(r"\d", tags["description"]), name  # no figure to grow old
        address = build.ADDRESS + ("" if name == "index.html" else name)
        assert tags["og:url"] == address, name
        assert tags["og:type"] == "website", name
        assert tags["og:image"] == build.ADDRESS + "assets/card.png", name
        assert (tags["og:image:width"], tags["og:image:height"]) == ("1200", "630"), name
        assert 20 <= len(tags["og:image:alt"]) <= 120, name
        assert tags["twitter:card"] == "summary_large_image", name


# ---------------------------------------------------------------- T-337, T-338


def pulled_state(tmp_path: Path, layout: ss.Layout) -> RawStore:
    """The state as a run pulls it from S3: the flow's results and the raw tables, without
    the clean table (`live/remote.py`, AREAS)."""
    data = tmp_path / "data"
    ss.make_state(data, layout)
    store = RawStore(data)
    evaluated = sorted(layout.all_days())[: layout.evaluated]
    store.replace_all({OMIE_PRICES.name: pl.concat([omie_rows(d) for d in evaluated])})
    assert not clean_path(store).exists()
    return store


# T-337
def test_t337_a_run_with_nothing_left_to_do_keeps_the_real_prices_on_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = ss.Layout(days=4, evaluated=3)
    store = pulled_state(tmp_path, layout)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    spare, normal = tmp_path / "spare", tmp_path / "normal"
    # The spare run: its evening was done, so nobody built the clean table.
    assert cli_main(["site", "build", "--out", str(spare)]) == 0
    # A normal run built it before its page.
    clean_path(store).unlink()
    build_clean(store)
    assert cli_main(["site", "build", "--out", str(normal)]) == 0
    assert fingerprints(spare) == fingerprints(normal)
    for i, day in enumerate(sorted(layout.all_days())):
        shown = read_json(spare, f"{API}/days/{day.isoformat()}.json")["periods"]["price"]
        if i < layout.evaluated:
            real = [price_at(s) for s in omie_rows(day)["delivery_start"]]
            assert len(shown) == 96
            assert shown == pytest.approx(real, abs=0.01)
        else:
            assert shown == [None] * 96


# T-338
@pytest.mark.parametrize("trouble", ["damaged", "missing"])
def test_t338_the_page_is_published_even_without_the_real_prices(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trouble: str,
) -> None:
    layout = ss.Layout(days=4, evaluated=3)
    store = pulled_state(tmp_path, layout)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    whole, partial = tmp_path / "whole", tmp_path / "partial"
    assert cli_main(["site", "build", "--out", str(whole)]) == 0
    assert "without the real prices" not in capsys.readouterr().err
    clean_path(store).unlink()
    raw = store.partition(OMIE_PRICES, FIRST.year)
    if trouble == "damaged":
        raw.write_bytes(b"not a table")
    else:
        raw.unlink()
    assert cli_main(["site", "build", "--out", str(partial)]) == 0
    assert "site: published without the real prices" in capsys.readouterr().err
    assert set(fingerprints(partial)) == set(fingerprints(whole))
    assert read_json(partial, f"{API}/euros.json") == read_json(whole, f"{API}/euros.json")
    for day in layout.all_days():
        name = f"{API}/days/{day.isoformat()}.json"
        full, without = read_json(whole, name), read_json(partial, name)
        assert without["periods"].pop("price") == [None] * 96
        full["periods"].pop("price")
        assert without == full  # the plan, the forecast and the euros are all there
