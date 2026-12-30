"""Write the static site: pages and the read-only API (D-079), and check it before it is
published (tests T-272 to T-283).

The site is rebuilt whole from the saved results at every publication: two builds of the
same results give the same bytes (the only time on it is the end of the flow's last run,
never the clock of the build). `check` refuses a site that holds a secret, the account
or bucket of AWS, a field of the API not on the list, a file of another kind or a
resource loaded from another site, or a page without the content rule (D-105); `build` never
writes a site that fails it.
"""

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from functools import cache, partial
from html.parser import HTMLParser
from importlib import resources
from pathlib import Path
from typing import Any

import jinja2
import polars as pl
from markupsafe import Markup

from electricity_battery import release
from electricity_battery.battery.model import Battery
from electricity_battery.clean.table import CleanError, build_clean, read_clean
from electricity_battery.ingest.tables import OMIE_PRICES, RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import notices
from electricity_battery.public import charts, facts, pages, today, watch
from electricity_battery.public import test_year as years
from electricity_battery.public.content import (
    API_VERSION,
    COMPARED,
    Day,
    Period,
    Site,
    collect,
)
from electricity_battery.store import StoreError

REPOSITORY = "https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops"
ADDRESS = "https://juangarridogarcia.github.io/electricity-price-battery-mlops/"  # D-079, D-102
CONTACT = "https://www.linkedin.com/in/juan-garrido-garc%C3%ADa-phd/"
MARKER = ".public-site"  # a folder `build` may empty: one it wrote before
# The menu, the same on every page (D-103).
MENU = (
    ("index.html", "Home"),
    ("how-it-works.html", "How it works"),
    ("day-by-day.html", "Day by day"),
    ("monitoring.html", "Monitoring"),
    ("beat-the-model.html", "Beat the model"),
)
SUFFIXES = {".html", ".json", ".css", ".js"}
# The files that are not text (T-277): only these, and only as they are in the package.
FONTS = ("caveat", "fraunces", "inter")
FIXED = (*(f"assets/fonts/{name}.woff2" for name in FONTS), "assets/card.png")
TEXTS = ("site.css", "site.js", "game.js", *(f"fonts/{name}-OFL.txt" for name in FONTS))
SITE_BUDGET = 50 * 2**20  # T-277
INDEX_BUDGET = 300 * 2**10  # T-283: the pages of the menu, some with one row per live day
DAY_BUDGET = 150 * 2**10
SCRIPT_BUDGETS = {"assets/site.js": 10 * 2**10, "assets/game.js": 20 * 2**10}  # T-279
# What the browser lets a page do (Content Security Policy, D-105): run, show and ask for only
# files of the same site. The drawings carry their positions in `style`, so those are allowed;
# a style cannot run anything. GitHub Pages sends no headers of ours, so it goes in each page.
POLICY = "; ".join(
    (
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
    )
)
# Environment variables whose values never appear on the site (T-277).
SECRET_NAMES = ("ESIOS_API_TOKEN", "ENTSOE_API_TOKEN", "GITHUB_TOKEN", "GH_TOKEN")
FORBIDDEN = {
    "an AWS account number": re.compile(r"(?<![\d.])\d{12}(?![\d.])"),
    "an ARN": re.compile(r"arn:aws"),
    "a bucket": re.compile(r"s3://|electricity-battery-state"),
    "an AWS key": re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"),
    "a GitHub token": re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"),
}
# Every field of the API (T-277): nothing else may be published, so a new field is a
# decision, not an accident (REE's series never are).
API_FIELDS = frozenset(
    {
        # index.json
        "version", "updated_at", "first_live_day", "latest", "days", "endpoints",
        "delivery_day", "plan_used", "evaluated", "euros", "api", "page",
        # days/<day>.json and latest.json
        "reason", "made_at", "plans_made", "planned_euros", "max_euros", "capture_rate",
        "periods", "start", "resolution_min", "forecast", "low", "high", "price", "charge_mw",
        "discharge_mw", "stored_mwh", "official", "fallback", "safety",
        # euros.json
        "strategies", "evaluated_days", "pending_days", "totals", *COMPARED,
        # test_year.json
        "simulated", "summary", "source", "battery", "champion", "first", "last",
        "euros_per_day", "gain_over_mean7", *years.STRATEGIES,
        # monitoring.json (T-314)
        *watch.FIELDS,
    }
)  # fmt: skip


class PublicSiteError(RuntimeError):
    """The site cannot be built, or is not safe to publish."""


@dataclass(frozen=True)
class Built:
    folder: Path
    files: int
    bytes: int
    days: int
    evaluated: int


# ---------------------------------------------------------------- formatting for pages


def updated_at(moment: datetime | None) -> str:
    if moment is None:
        return "not yet"
    local = moment.astimezone(MADRID)
    return f"{pages.full_day(local.date())} at {local:%H:%M}"


def band(p: Period) -> str:
    if p.low is None or p.high is None:
        return charts.MISSING
    return f"{pages.euros(p.low)} to {pages.euros(p.high)}"


@cache
def _drawing(name: str) -> str:
    folder = resources.files("electricity_battery.public").joinpath("templates", "drawings")
    return folder.joinpath(f"{name}.svg").read_text().rstrip("\n")


def drawing(name: str, css: str = "") -> Markup:
    """One of the drawings of the package, inside the page."""
    svg = _drawing(name)
    return Markup(svg.replace("<svg", f'<svg class="{css}"', 1) if css else svg)  # noqa: S704


class Charts:
    """The charts as the templates call them (the project's own, already escaped, SVG)."""

    @staticmethod
    def columns(day: Day) -> Markup:
        return Markup(charts.columns(day))  # noqa: S704

    @staticmethod
    def day(day: Day, chart_id: str = "day-prices", plan: bool = True) -> Markup:
        title = f"The prices of {pages.day_month(day.delivery_day)}, quarter-hour by quarter-hour"
        return Markup(charts.prices([day], chart_id, title, plan))  # noqa: S704

    @staticmethod
    def latest(days: list[Day]) -> Markup:
        words = [
            pages.day_month(d.delivery_day)
            + (": forecast and real price" if d.evaluated else ": forecast, not paid yet")
            for d in days
        ]
        return Markup(charts.prices(days, "latest-days", "; ".join(words)))  # noqa: S704


def _environment() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.PackageLoader("electricity_battery.public", "templates"),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    words = (
        pages.euros, pages.lead, pages.share, pages.short_day, pages.day_month, pages.full_day,
        pages.week_day, pages.full, pages.how_planned, pages.standings, pages.inside,
    )  # fmt: skip
    env.globals.update({word.__name__: word for word in words})
    env.globals.update(
        band=band,
        shade=charts.shade,
        drawing=drawing,
        repository=REPOSITORY,
        contact=CONTACT,
        site_address=ADDRESS,
        menu=MENU,
        policy=POLICY,
        facts=facts,
        charts=Charts,
        champion=years.CHAMPION,
    )
    return env


# ---------------------------------------------------------------- writing


def _json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def _prepare(folder: Path) -> None:
    if folder.exists() and any(folder.iterdir()) and not (folder / MARKER).exists():
        raise PublicSiteError(f"{folder} is not empty and was not written by this command")
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARKER).write_text("written by electricity-battery site build\n")


def _packaged(name: str) -> bytes:
    """A file of the site that is the same in every build, as it is in the package."""
    return resources.files("electricity_battery.public").joinpath(*name.split("/")).read_bytes()


def battery_rules(battery: Battery) -> dict[str, float]:
    """The battery of the game: the same one the system plans for (T-369)."""
    return {
        "power": battery.power_mw,
        "energy": battery.energy_mwh,
        "roundTrip": battery.round_trip,
        "wear": battery.degradation_eur_per_mwh,
        "uses": battery.cycles_per_day,
    }


def write_site(site: Site, folder: Path) -> Built:
    """Write every page and API file of `site` into `folder` (emptied first)."""
    _prepare(folder)
    env = _environment()
    live = site.euros_api()
    battery = Battery()
    common = {
        "site": site,
        "updated": updated_at(site.updated_at),
        "version_commit": release.commit_of(site.version) if site.version else None,
        "live": live,
        "year": pages.test_year(site.test_year),
        "example": pages.example(site),
        "lights": pages.lights(site),
        "measures": pages.measures(site),
    }
    cents = f"{abs(live['totals']['used']):08.2f}".split(".")
    files: dict[str, str] = {}

    def page(name: str, title: str, description: str, **found: Any) -> None:
        files[name] = env.get_template(f"{name}.j2").render(
            common,
            title=title,
            description=description,
            address=ADDRESS + ("" if name == "index.html" else name),
            root="",
            current=name,
            **found,
        )

    page(
        "index.html",
        "A battery that trades electricity on its own",
        "Every morning it forecasts the electricity prices of tomorrow in Spain and plans a "
        "simulated battery. Every evening it is paid at the real ones.",
        strip=site.evaluated[-pages.STRIP_DAYS :],
    )
    page(
        "how-it-works.html",
        "How it works: a battery that trades electricity",
        "How a simulated battery earns money, what the models look at to forecast electricity "
        "prices, and why the comparison is fair.",
        charge=facts.EXAMPLE,
        rescued=next((d for d in site.evaluated if d.used == "safety"), None),
    )
    page(
        "day-by-day.html",
        "Day by day: forecast, real price and euros",
        "What the system expected each day from its simulated battery, the real electricity "
        "prices, and what it earned against simple rules.",
        digits=cents,
        latest_days=pages.latest_days(site),
        months=pages.months(site),
        shown=next(reversed(site.evaluated or site.days), None),
        rivals=pages.rivals(site) if site.evaluated else [],
        last_days=pages.last_days(site),
        against_the_best=pages.against_the_best(site),
    )
    page(
        "monitoring.html",
        "Monitoring: is the forecast still working?",
        "Is the electricity price model still as good as usual? The forecast and its "
        "simulated battery, watched every evening.",
        families=pages.families(site),
        unusual=pages.unusual(site),
        runs=pages.last_runs(site),
        versus=pages.versus(site),
        warnings_now=pages.warnings_now(site),
        days_needed=notices.DAYS_NEEDED,
    )
    page(
        "beat-the-model.html",
        "Beat the model: plan the battery yourself",
        "Get the same electricity price forecast as the system, plan a simulated battery and "
        "see who earns more with the real prices.",
        playable=pages.playable(site),
        battery=battery,
        battery_rules=battery_rules(battery),
        clue=facts.CLUE,
    )
    day_template = env.get_template("day.html.j2")
    around: list[Day | None] = [None, *site.days, None]
    for before, day, after in zip(around, site.days, around[2:], strict=False):
        name = day.delivery_day.isoformat()
        files[f"days/{name}.html"] = day_template.render(
            common,
            title=f"{pages.full_day(day.delivery_day)}: forecast, real price and euros",
            description=(
                "The electricity price forecast of this day in Spain, the plan of a simulated "
                "battery and the euros it earned."
            ),
            address=f"{ADDRESS}days/{name}.html",
            root="../",
            current="day-by-day.html",
            day=day,
            before=before.delivery_day if before else None,
            after=after.delivery_day if after else None,
            local_time=partial(charts.local_time, with_offset=charts.clock_change(day.periods)),
        )
        files[f"api/{API_VERSION}/days/{name}.json"] = _json(day.api())
    api = f"api/{API_VERSION}"
    files[f"{api}/index.json"] = _json(site.index_api())
    files[f"{api}/latest.json"] = _json(
        site.latest.api() if site.latest else {"version": API_VERSION}
    )
    files[f"{api}/euros.json"] = _json(live)
    files[f"{api}/monitoring.json"] = _json(site.monitoring_api())
    files[f"{api}/test_year.json"] = _json(site.test_year_api())
    files.update(today.pictures(site))
    raw = {name: text.encode() for name, text in files.items()}
    for name in (*(f"assets/{text}" for text in TEXTS), *FIXED):
        raw[name] = _packaged(name)
    total = 0
    for relative, data in sorted(raw.items()):
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        total += len(data)
    return Built(folder, len(raw), total, len(site.days), len(site.evaluated))


# ---------------------------------------------------------------- checks


class _Resources(HTMLParser):
    """Every resource a page loads (scripts, styles, images, frames)."""

    def __init__(self) -> None:
        super().__init__()
        self.loaded: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag in ("script", "img", "iframe", "source", "audio", "video") and found.get("src"):
            self.loaded.append(str(found["src"]))
        if tag == "link" and found.get("href"):
            self.loaded.append(str(found["href"]))


def external_resources(html: str) -> list[str]:
    """Resources a page would load from another site (T-279): none is allowed."""
    parser = _Resources()
    parser.feed(html)
    return _elsewhere(parser.loaded)


class _Rule(HTMLParser):
    """The content rule of a page (D-105), and what the browser would refuse because of it."""

    def __init__(self) -> None:
        super().__init__()
        self.rules: list[str | None] = []
        self.late = False
        self.inside: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag == "meta" and (found.get("http-equiv") or "").lower() == "content-security-policy":
            self.rules.append(found.get("content"))
        elif tag in ("script", "link", "style", "body") and not self.rules:
            self.late = True  # the rule does not cover what comes before it
        if tag == "script" and not found.get("src"):
            self.inside.append("<script>")
        self.inside += [name for name in found if name.startswith("on")]
        self.inside += [
            f"{name}=javascript:"
            for name, value in attrs
            if re.match(r"\s*javascript:", value or "", re.IGNORECASE)
        ]


def rule_problems(html: str) -> list[str]:
    """Why a page is not protected by the content rule (T-385); empty if it is."""
    parser = _Rule()
    parser.feed(html)
    found = []
    if parser.rules != [POLICY]:
        found.append("does not carry the content rule")
    elif parser.late:
        found.append("loads something before the content rule")
    if parser.inside:
        found.append(f"has a script written inside {parser.inside}")
    return found


def style_resources(css: str) -> list[str]:
    """What a style sheet would load from another site, or as an import (T-279)."""
    return ["@import"] * ("@import" in css) + _elsewhere(re.findall(r"url\(['\"]?([^)'\"]+)", css))


def picture_problems(svg: str) -> list[str]:
    """What GitHub would not show in the picture of the README, or would be unsafe (T-380): it
    carries all it needs inside, and it is only a drawing."""
    found = []
    if re.search(r"<(script|foreignObject|image|use|a)\b|\bon\w+\s*=", svg):
        found.append("holds more than a drawing")
    asked = re.findall(r"url\(['\"]?([^)'\"]+)|\bhref=['\"]([^'\"]+)", svg)
    outside = [a or b for a, b in asked if not (a or b).startswith(("#", "data:font/woff2;"))]
    if outside or "@import" in svg:
        found.append(f"asks for another file {outside}")
    if len(svg.encode()) > today.BUDGET:
        found.append(f"{len(svg.encode())} bytes, over {today.BUDGET}")
    return found


def _elsewhere(addresses: list[str]) -> list[str]:
    return [a for a in addresses if re.match(r"^([a-z]+:)?//", a, re.IGNORECASE)]


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = set(value)
        for item in value.values():
            found |= _keys(item)
        return found
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def secrets_from_environment() -> list[str]:
    return [v for name in SECRET_NAMES if len(v := os.environ.get(name, "")) >= 8]


def check(folder: Path, secrets: list[str]) -> list[str]:
    """What makes a site unsafe or broken to publish (T-277, T-279, T-283, T-385); empty if
    none."""
    problems = []
    total = 0
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        relative = path.relative_to(folder).as_posix()
        if relative == MARKER:
            continue
        if relative in FIXED:
            total += path.stat().st_size
            if path.read_bytes() != _packaged(relative):
                problems.append(f"{relative}: is not the one of the project")
            continue
        licence = relative.removeprefix("assets/") in TEXTS
        if path.suffix not in SUFFIXES and not licence and relative not in today.FILES:
            problems.append(f"{relative}: a {path.suffix or 'plain'} file is not allowed")
            continue
        data = path.read_bytes()
        total += len(data)
        text = data.decode()
        for secret in secrets:
            if secret and secret in text:
                problems.append(f"{relative}: holds a secret of the environment")
        for what, pattern in FORBIDDEN.items():
            if pattern.search(text):
                problems.append(f"{relative}: holds {what}")
        if path.suffix == ".json":
            extra = _keys(json.loads(text)) - API_FIELDS
            # Day keys of the test year are fine; any other unknown field is not.
            extra = {k for k in extra if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", k)}
            if extra:
                problems.append(f"{relative}: fields not on the list {sorted(extra)}")
        if path.suffix == ".html":
            outside = external_resources(text)
            if outside:
                problems.append(f"{relative}: loads from another site {outside}")
            problems += [f"{relative}: {what}" for what in rule_problems(text)]
            budget = INDEX_BUDGET if relative in dict(MENU) else DAY_BUDGET
            if len(data) > budget:
                problems.append(f"{relative}: {len(data)} bytes, over {budget}")
        if path.suffix == ".css" and (outside := style_resources(text)):
            problems.append(f"{relative}: loads from another site {outside}")
        if path.suffix == ".svg":
            problems += [f"{relative}: {what}" for what in picture_problems(text)]
        if path.suffix == ".js":
            limit = SCRIPT_BUDGETS.get(relative, 0)
            if len(data) > limit:
                problems.append(f"{relative}: {len(data)} bytes, over {limit}")
    if total > SITE_BUDGET:
        problems.append(f"the site has {total} bytes, over {SITE_BUDGET}")
    return problems


def clean_table(store: RawStore) -> pl.DataFrame | None:
    """The clean table, with OMIE's real prices. A run that had nothing left to do (D-092)
    pulls the raw tables and builds no clean table, so it is built here: without it the page
    would lose the real prices of every day (E-100). None when there are no raw prices or
    they cannot be read: the rest of the page is still published, and the reason printed."""
    try:
        return read_clean(store).table
    except CleanError:
        pass
    try:
        if store.read(OMIE_PRICES).is_empty():
            raise CleanError("no raw prices")
        return build_clean(store).table
    except (CleanError, StoreError, pl.exceptions.PolarsError, OSError) as error:
        print(f"site: published without the real prices ({type(error).__name__})", file=sys.stderr)
        return None


def build(data_dir: Path, folder: Path, allow_empty: bool = False) -> Built:
    """Build the site from the results saved in `data_dir` and check it. Without any run of
    the flow (a state that was never pulled) nothing is built, unless `allow_empty`: an
    empty page must never replace the published one."""
    live = LiveStore(data_dir)
    if not live.runs() and not allow_empty:
        raise PublicSiteError(f"no run of the daily flow in {live.root}: nothing to publish")
    site = collect(live, clean_table(RawStore(data_dir)), years.load())
    built = write_site(site, folder)
    problems = check(folder, secrets_from_environment())
    if problems:
        shutil.rmtree(folder)
        raise PublicSiteError("the site is not safe to publish: " + "; ".join(problems))
    return built
