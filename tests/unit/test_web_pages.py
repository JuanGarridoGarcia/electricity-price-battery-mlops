"""T-365 to T-367, T-370, T-372 and T-373: the pages of the public site (D-103).

Everything is built from the made-up state of `site_samples` (never real data, T-14), as the
daily flow builds it. What only a browser can tell is in tests/browser, and
the comparison with the documents (T-368) in tests/repo/test_web_documents.py.
"""

import json
import re
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from electricity_battery.live.state import LiveStore
from electricity_battery.public import build, charts, content, pages
from electricity_battery.public import test_year as years
from tests.unit import site_samples as ss
from tests.unit.test_site import API, PAGES, make_site, read_json

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "electricity_battery" / "public"


def words(html: str) -> str:
    """The text of a page or a piece of it, without tags and with ordinary signs."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    return text.replace("&nbsp;", " ").replace("\u00a0", " ").replace(charts.MINUS, "-").strip()


def read(folder: Path, name: str) -> str:
    return (folder / name).read_text()


def number(text: str) -> float:
    return float(text.replace(",", "").replace(charts.MINUS, "-").replace("+", ""))


# ---------------------------------------------------------------- T-365


# T-365
def test_t365_a_new_day_reaches_every_page_on_its_own(tmp_path: Path) -> None:
    first = date(2026, 12, 29)
    safety = date(2026, 12, 30)  # the day on plan C
    earlier: set[str] = set()
    for count in (3, 4, 5):  # the plans up to 31 December, 1 and 2 January
        layout = ss.Layout(first=first, days=count, evaluated=count - 1, safety={safety})
        folder, _ = make_site(tmp_path / str(count), layout)
        *_, paid, latest = layout.all_days()
        name = f"days/{paid.isoformat()}.html"
        # Home: the battery of the last day paid, which was not there before.
        assert f'href="{name}"' in read(folder, "index.html")
        assert name not in earlier
        earlier.add(name)
        assert latest.isoformat() not in read(folder, "index.html")
        # Day by day: the new bet in the chart, its month first and the last day paid open.
        diary = read(folder, "day-by-day.html")
        assert f"{latest:%A} {latest.day} {latest:%B}" in diary.split("</ol>")[0]
        months = re.findall(r'<section class="month" id="m-([\d-]+)">', diary)
        assert months == (["2027-01", "2026-12"] if latest.year == 2027 else ["2026-12"])
        assert re.findall(r'<a href="([^"]+)" aria-current="true">', diary) == [name]
        assert f"Who won on {paid.day} {paid:%B}?" in diary
        # Monitoring: the day being predicted, and its run.
        watch = words(read(folder, "monitoring.html"))
        assert f"Now predicting {latest:%A} {latest.day} {latest:%B}" in watch
        assert f"the plan for {latest.day} {latest:%b}" in watch
        # Beat the model: the days paid that had a forecast.
        assert playable(folder) == [d.isoformat() for d in layout.all_days()[:-1] if d != safety]
        # The day on plan C says so, and its page too.
        assert "Plan C: no forecast was ready in time" in read(folder, f"days/{safety}.html")


def playable(folder: Path) -> list[str]:
    found = re.search(r'data-days="([^"]*)"', read(folder, "beat-the-model.html"))
    assert found
    days: list[str] = json.loads(found.group(1).replace("&#34;", '"'))
    return days


# ---------------------------------------------------------------- T-366


# T-366
def test_t366_every_month_keeps_its_days(tmp_path: Path) -> None:
    layout = ss.Layout(first=date(2025, 11, 20), days=14 * 30, evaluated=14 * 30 - 1)
    folder, site = make_site(tmp_path, layout)
    diary = read(folder, "day-by-day.html")
    sections = re.findall(
        r'<section class="month" id="m-([\d-]+)">(.*?)</section>', diary, re.DOTALL
    )
    keys = [key for key, _ in sections]
    expected = sorted({f"{d:%Y-%m}" for d in layout.all_days()}, reverse=True)
    assert keys == expected
    assert len(keys) == 15  # 14 months of days, over 15 of the calendar
    opened = []
    for k, (key, html) in enumerate(sections):
        # The arrows go to the month before (on the left) and to the next one.
        around = [keys[at] for at in (k + 1, k - 1) if 0 <= at < len(keys)]
        assert re.findall(r'class="arrow" href="#m-([\d-]+)"', html) == around
        assert f"<h3>{date.fromisoformat(key + '-01'):%B %Y}</h3>" in html
        days = re.findall(r'<a href="days/([\d-]+)\.html"', html)
        assert all(day.startswith(key) for day in days)
        opened += sorted(days, reverse=True)
        # Each day of the month is in its column of the week.
        blanks = date.fromisoformat(key + "-01").weekday()
        start = re.search(r"grid-column:(\d)", html)
        assert (int(start.group(1)) - 1 if start else 0) == blanks
    assert opened == [d.isoformat() for d in reversed(layout.all_days())]
    # Without JavaScript nothing is hidden, and every battery opens a page that exists.
    assert " hidden" not in diary
    for d in site.days:
        page = read(folder, f"days/{d.delivery_day}.html")
        assert f"<h3>{pages.week_day(d.delivery_day)}</h3>" in page
    # The day before and the day after are linked, so the whole diary can be walked.
    middle = read(folder, "days/2026-03-29.html")
    assert 'href="2026-03-28.html"' in middle
    assert 'href="2026-03-30.html"' in middle


# ---------------------------------------------------------------- T-367


# T-367
def test_t367_the_live_numbers_are_those_of_the_api(tmp_path: Path) -> None:
    first = ss.FIRST
    layout = ss.Layout(
        days=20, evaluated=19, idle={first + timedelta(days=1)}, safety={first + timedelta(days=2)}
    )
    folder, _ = make_site(tmp_path, layout)
    euros = read_json(folder, f"{API}/euros.json")
    latest = read_json(folder, f"{API}/latest.json")
    diary = read(folder, "day-by-day.html")
    # The meter and Home: the total.
    digits = "".join(re.findall(r'<b(?: class="cents")?>(\d)</b>', diary))
    assert int(digits) / 100 == pytest.approx(euros["totals"]["used"], abs=0.001)
    home = words(read(folder, "index.html"))
    assert f"{euros['totals']['used']:,.2f} € so far" in home
    assert f"{euros['capture_rate'] * 100:.0f}% of the most possible" in words(diary)
    # The lead over each simple rule, and the days won, tied and lost.
    for rule, (name, _, _) in pages.RULES.items():
        found = re.search(
            rf'<li><span class="serif">{name}</span>(.*?)</li>', re.sub("&#39;", "'", diary)
        )
        assert found
        said = words(found.group(1))
        gap = euros["totals"]["used"] - euros["totals"][rule]
        assert number(said.split(" €")[0]) == pytest.approx(gap, abs=0.011), rule
        gaps = [round(d["euros"]["used"] - d["euros"][rule], 2) for d in euros["days"]]
        won, lost = sum(g > 0 for g in gaps), sum(g < 0 for g in gaps)
        tied = len(gaps) - won - lost
        assert f"{won} won{f', {tied} tied' if tied else ''}, {lost} lost" in said, rule
    # Who won each day, and what each battery holds.
    batteries = dict(
        re.findall(r'<a href="days/([\d-]+)\.html"[^>]*><span(?: style="--full:([\d.]+)")?>', diary)
    )
    for row in euros["days"]:
        day = row["delivery_day"]
        assert float(batteries[day]) == pytest.approx(row["capture_rate"], abs=1e-3)
        panel = read(folder, f"days/{day}.html").split('<div class="winners">')[1]
        paid = {k: row["euros"][k] for k in ("used", *pages.RULES)}
        shown = [
            (number(value), "best that day" in item)
            for item in re.findall(r"<li.*?</li>", panel.split("</ul>")[0], re.DOTALL)
            for value in re.findall(r"([^>\s]+)&nbsp;€", item)
        ]
        best = max(paid.values())
        assert shown == [(v, v == best) for v in paid.values()], day
        assert f"It earned {paid['used']:,.2f} €" in words(read(folder, f"days/{day}.html"))
    # The next bet: what it expects, and never 0 € for a day not paid.
    pending = latest["delivery_day"]
    assert batteries[pending] == ""
    bet = words(diary.split("</ol>")[0].split('class="pending"')[1])
    assert f"it expects expects {latest['planned_euros']:,.2f} €" in bet
    page = words(read(folder, f"days/{pending}.html").split("<table>")[0])
    assert not re.search(r"\b0(\.00)? €", page)
    assert "0.00" not in bet


# ---------------------------------------------------------------- T-370


# T-370
def test_t370_the_game_only_offers_fair_days(tmp_path: Path) -> None:
    autumn = date(2026, 10, 25)  # 25 hours
    first = date(2026, 10, 21)
    layout = ss.Layout(
        first=first, days=7, evaluated=6, idle={first + timedelta(days=1)},
        safety={first + timedelta(days=2)},
    )  # fmt: skip
    folder, _ = make_site(tmp_path, layout)
    assert autumn in layout.all_days()[:6]
    assert playable(folder) == ["2026-10-21", "2026-10-24", "2026-10-26"]
    for day in playable(folder):
        found = read_json(folder, f"{API}/days/{day}.json")
        assert found["evaluated"]
        assert None not in found["periods"]["price"] + found["periods"]["low"]
        assert len(found["periods"]["price"]) == 96
    # The page holds no price of any of them: they come only when the day is played.
    page = read(folder, "beat-the-model.html")
    assert 'class="line real"' not in page
    # A day whose real prices could not be read cannot be played.
    data = tmp_path / "blind" / "data"
    ss.make_state(data, layout)
    site = content.collect(LiveStore(data), None, years.load())
    assert pages.playable(site) == []
    build.write_site(site, tmp_path / "blind" / "site")
    assert "There is no day to play" in read(tmp_path / "blind" / "site", "beat-the-model.html")


# ---------------------------------------------------------------- T-372


class _Outline(HTMLParser):
    """The titles of a page and the drawings that say nothing to a screen reader."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.levels: list[int] = []
        self.silent: list[dict[str, str | None]] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if re.fullmatch(r"h[1-6]", tag):
            self.levels.append(int(tag[1]))
        if tag == "svg" and found.get("aria-hidden") != "true" and not found.get("aria-label"):
            self.silent.append(found)
        if tag == "img" and not found.get("alt"):
            self.silent.append(found)


COUNTS = re.compile(
    r"\b(\d[\d,.]*|hundreds of|dozens of|a hundred|a thousand)\s+(automated\s+|approved\s+)?"
    r"(tests|decisions|errors|bugs|mistakes)\b",
    re.IGNORECASE,
)


# T-372
def test_t372_the_pages_keep_my_rules(tmp_path: Path) -> None:
    folder, _ = make_site(tmp_path)
    for page in folder.rglob("*.html"):
        html = page.read_text()
        # No count of tests, decisions or errors: they change, and prove nothing.
        assert not COUNTS.search(words(html)), page.name
        assert not re.search(r"\b[TDE]-\d{2,3}\b", words(html)), page.name
        # One main title, and no level skipped.
        outline = _Outline(html)
        assert outline.levels.count(1) == 1, page.name
        assert outline.levels[0] == 1, page.name
        assert all(b - a <= 1 for a, b in zip(outline.levels, outline.levels[1:], strict=False)), (
            page.name,
            outline.levels,
        )
        # Each drawing says what it shows, or that it is only decoration.
        assert outline.silent == [], page.name
        assert "\u2014" not in html, page.name
        assert '<html lang="en">' in html
        # The five pages and the contact, the same everywhere.
        menu = html.split("<nav")[1].split("</nav>")[0]
        assert [Path(link).name for link in re.findall(r'href="([^"]+)"', menu)] == [
            name for name, _ in build.MENU
        ]
        assert menu.count('aria-current="page"') == 1
        assert html.count(f'class="contact" href="{build.CONTACT}"') == 2
    assert set(dict(build.MENU)) == PAGES
    # The rules can fail.
    assert COUNTS.search("guarded by 1,044 tests")
    assert _Outline("<h1>a</h1><svg></svg>").silent == [{}]


# ---------------------------------------------------------------- T-373


# T-373
def test_t373_the_fonts_have_every_sign_and_their_licence(tmp_path: Path) -> None:
    signs = {
        name: set(TTFont(PACKAGE / "assets" / "fonts" / f"{name}.woff2").getBestCmap())
        for name in build.FONTS
    }
    common = set.intersection(*signs.values())
    layout = ss.Layout(days=6, evaluated=5, safety={ss.FIRST + timedelta(days=1)})
    folder, _ = make_site(tmp_path, layout)
    used = {ord(c) for page in folder.rglob("*.html") for c in words(page.read_text())}
    for script in ("site.js", "game.js"):
        text = (PACKAGE / "assets" / script).read_text()
        code = re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE)
        used |= {ord(c) for c in code if c.isprintable()}
        used |= {int(found, 16) for found in re.findall(r"\\u([0-9a-f]{4})", code)}
    # Every name of a day and a month, whatever the date the site is built.
    used |= {ord(c) for k in range(366) for c in f"{date(2028, 1, 1) + timedelta(k):%A %a %B %b}"}
    used -= {ord("·"), 0xA0} - common
    assert {chr(c) for c in used - common} == set()
    for name in build.FONTS:
        licence = (PACKAGE / "assets" / "fonts" / f"{name}-OFL.txt").read_text()
        assert "SIL OPEN FONT LICENSE Version 1.1" in licence
        assert "Copyright" in licence
        assert (folder / "assets" / "fonts" / f"{name}-OFL.txt").read_text() == licence
    # The check finds a sign that is missing.
    assert ord("ł") not in common
