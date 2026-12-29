"""Write the static site: pages and the read-only API (D-079), and check it before it is
published (tests T-272 to T-283).

The site is rebuilt whole from the saved results at every publication: two builds of the
same results give the same bytes (the only time on it is the end of the flow's last run,
never the clock of the build). `check` refuses a site that holds a secret, the account
or bucket of AWS, a field of the API not on the list, a file of another kind or a
resource loaded from another site; `build` never writes a site that fails it.
"""

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from html.parser import HTMLParser
from importlib import resources
from pathlib import Path
from typing import Any

import jinja2
import polars as pl
from markupsafe import Markup

from electricity_battery import release
from electricity_battery.clean.table import CleanError, build_clean, read_clean
from electricity_battery.ingest.tables import OMIE_PRICES, RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import notices
from electricity_battery.public import charts, watch
from electricity_battery.public import test_year as years
from electricity_battery.public.content import (
    API_VERSION,
    COMPARED,
    NAMES,
    Day,
    Period,
    Site,
    collect,
    money,
)
from electricity_battery.store import StoreError

REPOSITORY = "https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops"
ADDRESS = "https://juangarridogarcia.github.io/electricity-price-battery-mlops/"  # D-079, D-102
MARKER = ".public-site"  # a folder `build` may empty: one it wrote before
SUFFIXES = {".html", ".json", ".css", ".js"}
SITE_BUDGET = 50 * 2**20  # T-277
INDEX_BUDGET = 300 * 2**10  # T-283; the monitoring page has the same (T-315)
LONG_PAGES = ("index.html", "monitoring.html")  # one row per live day
DAY_BUDGET = 150 * 2**10
SCRIPT_BUDGET = 10 * 2**10  # T-279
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


@dataclass(frozen=True)
class Watched:
    """How a watched measure is drawn: its judgement, its limits and its words."""

    judgement: str  # the column that says whether it could be judged
    title: str
    name: str
    unit: str
    limits: tuple[tuple[str, str], ...]  # column -> name at the end of its line


WATCHED = {
    "relative_error": Watched(
        "outside",
        "Error of the official forecast as a share of the 7-day mean's, over 7 days",
        "error",
        "%",
        (("relative_error_limit", "normal: below"),),
    ),
    "gain": Watched(
        "outside",
        "Euros a day earned over the 7-day mean, over 7 days",
        "gain",
        "€",
        (("gain_limit", "normal: above"),),
    ),
    "held_80": Watched(
        "interval",
        "Prices inside the 80 % band, over 7 days",
        "inside the band",
        "%",
        (("held_80_low", "normal: above"), ("held_80_high", "normal: below")),
    ),
}

# ---------------------------------------------------------------- formatting for pages


def long_day(day: date | str) -> str:
    found = date.fromisoformat(day) if isinstance(day, str) else day
    return f"{found:%A} {found.day} {found:%B %Y}"


def when(moment: datetime) -> str:
    local = moment.astimezone(MADRID)
    return f"{local:%H:%M} on {local.day} {local:%B} ({local:%Z}, UTC{local:%z})".replace(
        "UTC+0100", "UTC+01:00"
    ).replace("UTC+0200", "UTC+02:00")


def share(value: float | None, best: float | None) -> str:
    if value is None or not best:
        return charts.MISSING
    return f"{value / best:.1%}"


def percent(value: float | None) -> str:
    return charts.MISSING if value is None else f"{value:.1%}"


def signed(value: float | None) -> str:
    return charts.MISSING if value is None else f"{value:+,.2f}"


def money_text(value: float | None) -> str:
    rounded = money(value)
    return charts.MISSING if rounded is None else f"{rounded:,.2f}"


def band(p: Period) -> str:
    if p.low is None or p.high is None:
        return charts.MISSING
    return f"{p.low:,.2f} to {p.high:,.2f}"


def _environment() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.PackageLoader("electricity_battery.public", "templates"),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.globals.update(
        money=money_text,
        share=share,
        percent=percent,
        signed=signed,
        long_day=long_day,
        when=when,
        band=band,
        number=charts.number,
        repository=REPOSITORY,
    )
    return env


class _Charts:
    """The charts as the templates call them (already-safe SVG)."""

    def __init__(self, site: Site) -> None:
        self.site = site

    def price(self, day: Day, chart_id: str) -> Markup:
        return Markup(charts.price_chart(day, chart_id))  # noqa: S704 (our own escaped SVG)

    def plan(self, day: Day, chart_id: str) -> Markup:
        return Markup(charts.plan_chart(day, chart_id))  # noqa: S704

    def euros(self, rows: list[dict[str, Any]], chart_id: str, title: str) -> Markup:
        return Markup(charts.euros_chart(rows, COMPARED, NAMES, chart_id, title))  # noqa: S704

    def watched(self, column: str, chart_id: str) -> Markup:
        """A 7-day mean of the official plan with its limits, from the first day judged."""
        found = WATCHED[column]
        rows = self.site.watch.judged(found.judgement)
        scale = 100 if found.unit == "%" else 1

        def line(name: str) -> list[float | None]:
            return [None if r[name] is None else r[name] * scale for r in rows]

        days = [r["delivery_day"] for r in rows]
        limits = [(label, line(name)) for name, label in found.limits]
        return Markup(  # noqa: S704
            charts.limits_chart(
                days, line(column), limits, chart_id, found.title, found.name, found.unit
            )
        )

    def test_year(self, chart_id: str) -> Markup:
        totals = dict.fromkeys(years.STRATEGIES, 0.0)
        rows = []
        for day in self.site.test_year["days"]:
            for s in years.STRATEGIES:
                totals[s] += day[s]
            rows.append({"delivery_day": day["delivery_day"]} | dict(totals))
        title = "Test year: euros added up per strategy (simulation of the past)"
        return Markup(charts.euros_chart(rows, years.STRATEGIES, NAMES, chart_id, title))  # noqa: S704


# The page's words for each warning: its heading and the name of its judgement.
WARNINGS = {
    notices.MODEL: ("Is the model as good as usual?", "outside"),
    notices.MARGIN: ("Is the 80 % band reliable?", "interval"),
}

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


def write_site(site: Site, folder: Path) -> Built:
    """Write every page and API file of `site` into `folder` (emptied first)."""
    _prepare(folder)
    env = _environment()
    common = {
        "site": site,
        "names": NAMES,
        "strategies": COMPARED,
        "charts": _Charts(site),
        "updated": when(site.updated_at) if site.updated_at else "not yet",
        "version_commit": release.commit_of(site.version) if site.version else None,
    }
    files: dict[str, str] = {}
    euros = site.euros_api()
    test = years.summary(site.test_year)
    files["index.html"] = env.get_template("index.html.j2").render(
        common,
        title="Electricity price forecast and battery",
        description=(
            "A forecast of the Spanish day-ahead electricity price and a simulated battery "
            "that trades on it, measured in euros every day."
        ),
        address=ADDRESS,
        root="",
        euros=euros,
        cumulative=site.cumulative(),
        pending=euros["pending_days"],
        test=test,
        champion=years.CHAMPION,
        test_strategies=years.STRATEGIES,
    )
    day_template = env.get_template("day.html.j2")
    for day in site.days:
        name = day.delivery_day.isoformat()
        files[f"days/{name}.html"] = day_template.render(
            common,
            title=f"{name}: electricity price forecast and battery",
            description=(
                "The Spanish day-ahead electricity price forecast of this day, the plan of a "
                "simulated battery and the euros it earned."
            ),
            address=f"{ADDRESS}days/{name}.html",
            root="../",
            day=day,
            day_strategies=("used", "official", "fallback", "safety", *COMPARED[1:]),
            local_time=partial(charts.local_time, with_offset=charts.clock_change(day.periods)),
        )
        files[f"api/{API_VERSION}/days/{name}.json"] = _json(day.api())
    files["monitoring.html"] = env.get_template("monitoring.html.j2").render(
        common,
        title="Monitoring: electricity price forecast and battery",
        description=(
            "Is the electricity price model still as good as usual? The forecast and the "
            "simulated battery, watched every day."
        ),
        address=f"{ADDRESS}monitoring.html",
        root="",
        watch=site.watch,
        warnings=WARNINGS,
        days_needed=notices.DAYS_NEEDED,
        in_a_row=notices.IN_A_ROW,
    )
    api = f"api/{API_VERSION}"
    files[f"{api}/index.json"] = _json(site.index_api())
    files[f"{api}/latest.json"] = _json(
        site.latest.api() if site.latest else {"version": API_VERSION}
    )
    files[f"{api}/euros.json"] = _json(euros)
    files[f"{api}/monitoring.json"] = _json(site.monitoring_api())
    files[f"{api}/test_year.json"] = _json(site.test_year_api())
    assets = resources.files("electricity_battery.public").joinpath("assets")
    for name in ("site.css", "site.js"):
        files[f"assets/{name}"] = assets.joinpath(name).read_text()
    total = 0
    for relative, text in sorted(files.items()):
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode()
        target.write_bytes(data)
        total += len(data)
    return Built(folder, len(files), total, len(site.days), len(site.evaluated))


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
    return [r for r in parser.loaded if re.match(r"^([a-z]+:)?//", r, re.IGNORECASE)]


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
    """What makes a site unsafe or broken to publish (T-277, T-279, T-283); empty if none."""
    problems = []
    total = 0
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        relative = path.relative_to(folder).as_posix()
        if relative == MARKER:
            continue
        if path.suffix not in SUFFIXES:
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
            budget = INDEX_BUDGET if relative in LONG_PAGES else DAY_BUDGET
            if len(data) > budget:
                problems.append(f"{relative}: {len(data)} bytes, over {budget}")
        if relative.endswith(".js") and len(data) > SCRIPT_BUDGET:
            problems.append(f"{relative}: {len(data)} bytes, over {SCRIPT_BUDGET}")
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
