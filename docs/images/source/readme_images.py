"""The pictures of the README (D-104): `make readme-images` draws them all again.

GitHub gives a README neither fonts, colours nor boxes, so each title and each block of
README.md is a picture, drawn here with the style, the drawings and the fonts of the public
site. The blocks that the site already has (the decisions, the day, the result) are taken
from its pages, so the figures are written in one place only. The picture that changes every
day is not made here but by the daily flow (`electricity_battery.public.today`).

`docs/images/sources.txt` keeps, for each picture, the digest of what it was drawn from and
of the file: test T-376 finds a picture that is out of date or was changed by hand. The
pixels are not compared, because they change a little from one machine to another.

The logos in `logos/` come from devicon (MIT), simple-icons (CC0) and LightGBM (MIT); the
marks belong to their owners.
"""

import base64
import hashlib
import io
import math
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from electricity_battery.public import build
from electricity_battery.public import test_year as years
from electricity_battery.public.content import Site

HERE = Path(__file__).resolve().parent
IMAGES = HERE.parent
SOURCES = "sources.txt"
COMPUTER, PHONE, TILE = 880, 400, 410
# The sections of the README, in order: the number of each one is its place here.
SECTIONS = ("author", "today", "day", "system", "result", "alone", "limits", "try", "more")
BUTTONS = {
    "today": "Live today",
    "system": "Architecture",
    "result": "Results",
    "try": "Try it",
    "more": "Documents",
}
TECHNOLOGIES = {
    "python": "Python",
    "pytorch": "PyTorch",
    "lightgbm": "LightGBM",
    "mlflow": "MLflow",
    "docker": "Docker",
    "actions": "GitHub Actions",
    "terraform": "Terraform",
    "aws": "AWS",
}


@dataclass(frozen=True)
class Picture:
    """A picture before it is drawn: its box and the width of the window it is seen in."""

    name: str
    css: str
    body: str
    width: int

    @property
    def file(self) -> str:
        return f"{self.name}-phone.png" if self.width == PHONE else f"{self.name}.png"

    @property
    def html(self) -> str:
        css = f"of-{self.name} {self.css}" + (" phone" if self.width == PHONE else "")
        return f'<div id="picture" class="{css}">{self.body}</div>'


def both(name: str, css: str, body: str) -> list[Picture]:
    return [Picture(name, css, body, width) for width in (COMPUTER, PHONE)]


# ---------------------------------------------------------------- drawings


def drawing(name: str, css: str = "") -> str:
    return str(build.drawing(name, css))


def line_drawing(paths: str) -> str:
    return (
        '<svg viewBox="0 0 80 80" fill="none" stroke="#0a1f4d" stroke-width="6" '
        f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    )


SIGNPOST = line_drawing(
    '<path d="M40 8V72"/><path d="M16 15H56L67 25L56 35H16Z" fill="#ffd23f"/>'
    '<path d="M64 41H28L17 50L28 59H64Z" fill="#a9c4f2"/>'
)
ALERT = line_drawing('<path d="M40 10L72 66H8Z" fill="#ffd23f"/><path d="M40 30V46M40 56V57"/>')
PATH = line_drawing(
    '<path d="M16 62C16 34 40 62 40 40S64 46 64 20" stroke="#1554dc"/>'
    '<circle cx="16" cy="62" r="9" fill="#ffd23f"/><circle cx="40" cy="40" r="9" fill="#fff"/>'
    '<circle cx="64" cy="18" r="9" fill="#ffd23f"/>'
)
BOX = line_drawing(
    '<path d="M12 26L40 12L68 26V56L40 70L12 56Z" fill="#dfeaff"/>'
    '<path d="M12 26L40 40L68 26M40 40V70"/><path d="M26 19L54 33V44" stroke="#ffd23f"/>'
)
GAUGE = line_drawing(
    '<path d="M10 58A32 32 0 0 1 70 58" stroke="#a9c4f2" stroke-width="11"/>'
    '<path d="M26 30A32 32 0 0 1 54 30" stroke="#1f9d55" stroke-width="11" '
    'stroke-linecap="butt"/><path d="M40 58L48 32"/><circle cx="40" cy="58" r="4" fill="#0a1f4d"/>'
)
PLANS = (
    '<svg viewBox="0 0 80 80" font-family="Fraunces" font-weight="700" font-size="25" '
    'text-anchor="middle" fill="#0a1f4d"><circle cx="22" cy="24" r="17" fill="#ffd23f" '
    'stroke="#0a1f4d" stroke-width="5"/><text x="22" y="33">B</text><circle cx="56" cy="54" '
    'r="17" fill="#fff" stroke="#0a1f4d" stroke-width="5"/><text x="56" y="63">C</text></svg>'
)
EUROPE = (
    '<svg viewBox="0 0 80 80" fill="#ffd23f"><circle cx="40" cy="40" r="35" fill="#1554dc"/>'
    + "".join(
        f'<circle cx="{40 + 23 * math.cos(k * math.pi / 6):.1f}" '
        f'cy="{40 + 23 * math.sin(k * math.pi / 6):.1f}" r="3.6"/>'
        for k in range(12)
    )
    + "</svg>"
)
LINES = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'


def number(n: int, dark: bool) -> str:
    """The number of a section, in a battery that fills as the README goes on."""
    edge = "#fff" if dark else "#0a1f4d"
    filled = 50 * n / len(SECTIONS)
    return (
        f'<svg class="number" viewBox="0 0 56 72"><rect x="18" y="1" width="20" height="9" rx="3" '
        f'fill="{edge}"/><rect x="3" y="8" width="50" height="61" rx="11" fill="#fff" '
        f'stroke="{edge}" stroke-width="5"/><clipPath id="inside"><rect x="8" y="13" width="40" '
        f'height="51" rx="6"/></clipPath><rect x="8" y="{64 - filled:.1f}" width="40" '
        f'height="{filled:.1f}" fill="#ffd23f" clip-path="url(#inside)"/><text x="28" y="50" '
        'text-anchor="middle" font-family="Fraunces" font-weight="700" font-size="34" '
        f'fill="#0a1f4d">{n}</text></svg>'
    )


def film() -> str:
    """The title of the video: the same battery as the sections, full, with a play sign."""
    battery = re.sub(
        r"<text.*?</text>",
        '<path d="M21 27L39 38.5L21 50Z" fill="#0a1f4d" stroke="#0a1f4d" stroke-width="4" '
        'stroke-linejoin="round"/>',
        number(len(SECTIONS), dark=False),
    )
    return (
        f'<div class="head">{battery}<div><h2>One of its days, <span>in three and a half minutes'
        f'</span></h2>{drawing("cable", "cable")}</div><span class="hand">sound on</span></div>'
        '<p class="says">From the data of the morning to <b>the money it earned</b>. And then how '
        "it watches itself, how new models try to win, and how a whole year went.</p>"
    )


def _pylon(x: float) -> str:
    return (
        f'<g transform="translate({x} 38) scale(.91)" {LINES} stroke="#fff">'
        '<path d="M46 6L38 44L18 146M46 6L54 45L74 147M10 34L38 26M54 26L82 34M10 34L82 35" '
        'stroke-width="5"/><path d="M37 48L58 70L30 88L66 112L23 124M55 48L34 70L62 88L26 112'
        'L70 125" stroke-width="3" opacity=".75"/><path d="M10 35V46M82 35V46" stroke="#ffd23f" '
        'stroke-width="5"/></g>'
    )


def _mill(x: float, y: float, size: float, turned: float) -> str:
    return (
        f'<g transform="translate({x} {y}) scale({size})" {LINES} stroke="#fff">'
        f'<path d="M0 0V74" stroke-width="4"/><g transform="rotate({turned})">'
        '<path d="M0 0V-38M0 0L33 19M0 0L-33 19" stroke-width="5"/></g>'
        '<circle r="4.5" fill="#ffd23f" stroke="#0b2d80" stroke-width="2"/></g>'
    )


def _house(
    x: float, y: float, wide: float, high: float, windows: tuple[tuple[int, int], ...]
) -> str:
    return (
        f'<path d="M{x - 7} {y}L{x + wide / 2} {y - wide * 0.42}L{x + wide + 7} {y}M{x} {y}V'
        f'{y + high}H{x + wide}V{y}" {LINES} stroke="#fff" stroke-width="4"/>'
    ) + "".join(
        f'<rect x="{x + a}" y="{y + b}" width="13" height="15" rx="2" fill="#ffd23f"/>'
        for a, b in windows
    )


def landscape(phone: bool) -> str:
    """From the wind to the houses, with the battery in the middle."""
    wires = (
        "M97 92C130 128 185 116 213 80M279 80C305 104 340 104 361 80M427 80C446 92 480 74 505 54"
        "M539 54C566 76 594 76 618 60M629 58C644 82 668 95 695 93M629 58C680 96 736 94 773 78"
    )
    buys, sells, end = "buys when it is cheap", "sells when it is dear", 452
    view, high = "0 0 880 174", 174
    if phone:
        buys, sells, end = "buys cheap", "sells dear", 462
        view, high = "340 0 470 174", 148
    hand = 'font-family="Caveat" font-weight="700" font-size="25"'
    return (
        f'<svg viewBox="{view}" height="{high}" width="100%">'
        '<path d="M0 172H880" stroke="#fff" stroke-width="4"/>'
        '<circle cx="36" cy="40" r="15" fill="#ffd23f"/><path d="M36 12V17M36 63V68M8 40H13M59 40'
        f'H64M16 20L20 24M56 20L52 24M16 60L20 56M56 60L52 56" {LINES} stroke="#ffd23f" '
        f'stroke-width="3.5"/>{_mill(92, 92, 1.05, 12)}{_mill(152, 112, 0.8, 44)}'
        f'<path d="{wires}" {LINES} stroke="#a9c4f2" stroke-width="2.6"/>{_pylon(204)}{_pylon(352)}'
        f'<path d="M618 172V52M604 60H632" {LINES} stroke="#fff" stroke-width="4"/>'
        '<circle cx="607" cy="58" r="3.5" fill="#ffd23f"/><circle cx="629" cy="58" r="3.5" '
        f'fill="#ffd23f"/>{_house(668, 116, 54, 56, ((10, 14), (31, 14), (10, 36)))}'
        f"{_house(742, 104, 62, 68, ((10, 14), (38, 14), (10, 42), (38, 42)))}"
        f"{_house(826, 124, 44, 48, ((8, 14), (24, 14)))}"
        '<g transform="translate(476 48)"><rect x="29" width="34" height="13" rx="4" fill="#fff"/>'
        '<rect y="13" width="92" height="111" rx="14" fill="#0b2d80" stroke="#fff" '
        'stroke-width="5"/><rect x="9" y="46" width="74" height="69" rx="7" fill="#ffd23f"/>'
        '<path d="M53 27L25 73H45L37 108L68 60H48Z" fill="#0a1f4d" stroke="#ffd23f" '
        f'stroke-width="3" stroke-linejoin="round"/></g><text x="{end}" y="34" {hand} fill="#fff" '
        f'text-anchor="end">{buys}</text><text x="594" y="34" {hand} fill="#ffd23f">{sells}</text>'
        "</svg>"
    )


# ---------------------------------------------------------------- the pictures


def cover() -> list[Picture]:
    def logo(name: str) -> str:
        data = base64.b64encode((HERE / "logos" / f"{name}.svg").read_bytes()).decode()
        return f'<img alt="" src="data:image/svg+xml;base64,{data}">'

    technologies = "".join(
        f"<li><span>{logo(name)}</span>{word}</li>" for name, word in TECHNOLOGIES.items()
    )

    def body(phone: bool) -> str:
        return (
            '<div class="words"><div class="serif project">Electricity Price &amp; Battery</div>'
            "<h1>A battery that trades electricity <br>on its own. <span>Every morning it bets "
            "<br>on tomorrow's 96 prices.</span></h1><p>In Spain electricity changes price every "
            "quarter of an hour. This system downloads the data, forecasts the 96 prices of the "
            "next day and decides when a battery should buy and when it should sell. It is judged "
            "by the euros it earns, not by the size of its error.</p>"
            f'<div class="signed">Juan Garrido García</div></div>{landscape(phone)}'
            f"<ul>{technologies}</ul>"
        )

    return [Picture("cover", "", body(width == PHONE), width) for width in (COMPUTER, PHONE)]


def section(name: str, css: str, body: str) -> list[Picture]:
    """A block with its title; those of SECTIONS carry their number."""
    if name in SECTIONS:
        body, found = re.subn(
            r'(<h2.*?</h2>)\s*(<svg[^>]*class="cable".*?</svg>)',
            lambda m: (
                f'<div class="head">{number(SECTIONS.index(name) + 1, css == "dark")}'
                f"<div>{m[1]}{m[2]}</div></div>"
            ),
            body,
            count=1,
            flags=re.DOTALL,
        )
        assert found == 1, name  # noqa: S101 (a block without title is a mistake here)
    return both(name, css, f'<div class="inside">{body}</div>')


def title(first: str, second: str, says: str = "") -> str:
    words = f'<p class="says">{says}</p>' if says else ""
    return f"<h2>{first} <span>{second}</span></h2>{drawing('cable', 'cable')}{words}"


def from_site(page: str, words: str) -> str:
    """A block of a page of the site, by the words of its title."""
    for start in re.finditer(r"<section[^>]*>", page):
        block = page[start.end() : page.index("</section>", start.start())]
        if words in block:
            return re.sub(r'<svg class="[^"]*"( aria-hidden="true" viewBox="0 0 2\d\d 2\d")',
                          r'<svg class="cable"\1', block, count=1)  # fmt: skip
    raise ValueError(f"the site has no block about {words}")


def _list(items: dict[str, str]) -> str:
    return "<ul>" + "".join(f"<li><b>{a}</b> {b}</li>" for a, b in items.items()) + "</ul>"


def _part(css: str, where: str, name: str, items: str) -> str:
    return (
        f'<div class="part {css}"><span class="hand">{where}</span>'
        f'<strong class="serif">{name}</strong>{items}</div>'
    )


def system() -> str:
    steps = (
        ("Check", "pandera", "A bad delivery is set aside"),
        ("Prepare", "DuckDB, polars", "Only what was known at that hour"),
        ("Forecast", "scikit-learn, LightGBM, PyTorch", "Three models and their mean"),
        ("Measure doubt", "conformal calibration", "An honest 80% range"),
        ("Decide", "HiGHS", "When to buy, when to sell"),
    )
    morning = (
        '<ol class="five">'
        + "".join(
            f'<li><b class="serif">{a}</b><em>{b}</em><span>{c}</span></li>' for a, b, c in steps
        )
        + "</ol>"
    )

    def arrow(css: str) -> str:
        return (
            f'<svg class="{css}" viewBox="0 0 40 40"><path d="M4 20C14 15 22 24 33 20M25 11L34 20'
            f'L25 29" {LINES} stroke="#1554dc" stroke-width="4"/></svg>'
        )

    parts = (
        _part("sources", "public sources", "The data", _list({
            "OMIE": "market prices", "REE": "demand, wind and sun", "MIBGAS": "gas",
        })),
        arrow("to"),
        _part("morning", "GitHub Actions, inside a Docker image",
              "Every morning: from the data to a plan", morning),
        arrow("to"),
        _part("web", "GitHub Pages", "The website", _list({
            "Pages": "drawn again after every run", "API": "the same numbers as JSON",
        })),
        arrow("up a"), arrow("up b"), arrow("up c"),
        _part("cloud", "AWS, written in Terraform", "The clock and the memory", _list({
            "EventBridge + Lambda": "start each run on time",
            "S3": "keeps data, models and results",
            "OpenID Connect": "no access keys stored",
        })),
        _part("evening", "GitHub Actions, MLflow", "Every evening: it checks itself", _list({
            "Pays": "the plan at the real prices",
            "Watches": "the error, the range and the inputs",
            "Trains": "again; a new model must earn its place",
        })),
        _part("change", "GitHub Actions, GHCR", "Every change: it delivers itself", _list({
            "Tests": "types, coverage and security",
            "Publishes": "the image, if everything passes",
            "Runs": "that same image from then on",
        })),
    )  # fmt: skip
    return f'</div><div class="map">{"".join(parts)}'


def limits() -> str:
    three = {
        "No real money": "The prices are real, the battery is simulated. At 1 MW it is taken for "
        "granted that it does not move the market.",
        "Few days live": "The evidence is the test year. The live days only show that it works "
        "every morning.",
        "The network?": "It improves the error and the range. In euros, its gain cannot be told "
        "from chance.",
    }
    return (
        '<ul class="three">'
        + "".join(f'<li><span class="hand">{a}</span><p>{b}</p></li>' for a, b in three.items())
        + "</ul>"
    )


def result(page: str) -> str:
    """The batteries of the first page of the site, without the columns beside them."""
    block = from_site(page, "It earned").replace('<div class="card box">', "", 1)
    block = block[: block.index('<div class="cols">')]
    return block[: block.rindex("</div>")]


def row(name: str, icon: str, what: str, says: str, go: str, web: bool = False) -> list[Picture]:
    """A link as wide as the README. Yellow leads to the site and blue to a document."""
    return both(name, "row", (
        f'<div class="icon">{icon}</div><div class="text"><strong class="serif">{what}</strong>'
        f'<span class="what">{says}</span></div><span class="go{" web" * web}">{go}</span>'
    ))  # fmt: skip


def tile(name: str, icon: str, what: str, says: str) -> Picture:
    """A link of half that width."""
    return Picture(name, "tile", (
        f'<div class="icon">{icon}</div><div class="text"><strong class="serif">{what}</strong>'
        f'<span class="what">{says}</span></div>{drawing("arrow", "to")}'
    ), TILE)  # fmt: skip


def pictures() -> list[Picture]:
    """Every picture, from the pages of a site without live days (its blocks do not need them)."""
    with tempfile.TemporaryDirectory() as folder:
        site = Site(days=[], updated_at=None, first_live_day=None, test_year=years.load())
        build.write_site(site, Path(folder) / "site")
        home, how = (
            (Path(folder) / "site" / name).read_text()
            for name in ("index.html", "how-it-works.html")
        )
    author = (
        '<div class="by"><i class="serif">JG</i><div><strong class="serif">Juan Garrido García'
        "</strong><span>Data Scientist, PhD</span></div></div>"
    )
    return [
        *cover(),
        Picture("button-site", "press first", "Open the website", TILE),
        Picture("button-game", "press second", "Beat the model", TILE),
        Picture("button-contact", "press third", "Contact me", TILE),
        *(
            Picture(f"button-{name}", "press section",
                    f"<b>{SECTIONS.index(name) + 1}</b>{words}", TILE)
            for name, words in BUTTONS.items()
        ),
        *section("video", "paper", film()),
        *section("author", "dark", from_site(home, "I made the decisions") + author),
        *section("today", "paper", title(
            "What it is doing today,", "live",
            "Every morning it makes its bet, and every afternoon it finds out what it earned. "
            "This panel draws itself again after every run.",
        )),
        *row("row-diary", drawing("data-calendar"), "Every day since the first one",
             "Good or bad, each day stays in the diary with its forecast, its plan and who won it.",
             "Open the diary", web=True),
        *section("day", "tint", from_site(home, "From the data to the money")),
        *row("row-steps", PATH, "See every step, without a line of code",
             "The website draws the whole way, from the first download to the euros of the day.",
             "How it works", web=True),
        *section("system", "paper", title("What is behind it,", "piece by piece") + system()),
        *section("result", "paper", result(home)),
        *section("models", "paper", from_site(how, "Does the smallest error win")),
        *section("alone", "paper", title(
            "It runs without me,", "every day of the year",
            "Models get old, sources fail and servers cost money. The system deals with the three "
            "<b>on its own</b>, and tells me when something needs a look.",
        )),
        *row("row-plans", PLANS, "If something fails, there is a plan B, and a plan C",
             "Three plans, made at different hours, each with less data than the one before.",
             "The daily flow"),
        *row("row-watch", GAUGE, "It watches itself",
             "Every evening it measures its error, its range and its inputs, and warns when they "
             "leave what is normal.", "Monitoring"),
        *row("row-train", drawing("model-network"), "It trains itself",
             "Every week. A new model replaces the old one only if it passes every check.",
             "Retraining"),
        *row("row-deliver", BOX, "It delivers itself",
             "What passes the tests is published as a Docker image, and the next run already uses "
             "it.", "Delivery"),
        *row("row-cost", drawing("rule-3-wear"), "It costs next to nothing",
             "No server is ever left on, and a closed list of services keeps surprise bills out.",
             "What AWS does"),
        *section("limits", "paper", title("What it does not prove,", "to be fair") + limits()),
        *section("try", "paper", title(
            "Try it yourself,", "with nothing to install",
            "Ask it for <b>tomorrow's plan</b>. The numbers of the website are open, as JSON:",
        )),
        *section("run", "paper", title(
            "Run the code", "on your own computer",
            "You need <b>uv</b> and <b>make</b>. The first command brings Python and every "
            "library, and the second runs the same checks that guard every change.",
        )),
        *section("more", "paper", title(
            "Read more,", "everything is written down",
            "Every decision with the options I turned down, every error with its cause and its "
            "fix, and every number with the place it comes from.",
        )),
        tile("tile-decisions", SIGNPOST, "Decisions", "each with the options I turned down"),
        tile("tile-errors", ALERT, "Errors", "their cause, and what stops them now"),
        tile("tile-tests", drawing("data-all"), "Tests", "what each one proves"),
        tile("tile-manual", drawing("json-file"), "The manual", "what was built, step by step"),
        tile("tile-battery", drawing("rule-1-fill"), "The battery",
             "its rules, and how euros are counted"),
        tile("tile-models", drawing("model-lightgbm"), "The models",
             "how they were chosen and compared"),
        tile("tile-year", drawing("data-prices"), "The test year",
             "the only time the result was measured"),
        tile("tile-data", drawing("database"), "The data",
             "where they come from, when they are known"),
        *section("data", "paper", title(
            "Where the data come from,", "all public",
            "No data is kept in the repository: the code downloads it again.",
        )),
        tile("source-omie", drawing("data-prices"), "OMIE", "market prices · free use, citing it"),
        tile("source-ree", drawing("data-renewables"), "REE (ESIOS)",
             "demand, wind and sun · non-commercial use, citing it"),
        tile("source-mibgas", drawing("data-gas"), "MIBGAS", "gas price · free use, citing it"),
        tile("source-entsoe", EUROPE, "ENTSO-E", "France: measured, not used · open data"),
    ]  # fmt: skip


# ---------------------------------------------------------------- files


def assets() -> Path:
    return Path(str(resources.files("electricity_battery.public") / "assets"))


def style() -> bytes:
    """What every picture shares: the two style sheets and the fonts."""
    fonts = b"".join((assets() / "fonts" / f"{name}.woff2").read_bytes() for name in build.FONTS)
    return (assets() / "site.css").read_bytes() + (HERE / "readme.css").read_bytes() + fonts


def digests(found: list[Picture]) -> dict[str, str]:
    """The digest of what each picture is drawn from, by file."""
    shared = style()
    return {
        p.file: hashlib.sha256(shared + f"{p.width}{p.html}".encode()).hexdigest()[:16]
        for p in found
    }


def draw(found: list[Picture], folder: Path) -> dict[str, tuple[str, str]]:
    """Draw each picture in Chrome, at twice its size; the corners stay transparent."""
    from PIL import Image
    from playwright.sync_api import sync_playwright

    chrome = next(
        path
        for name in ("/opt/pw-browsers/chromium", "google-chrome", "chromium", "chromium-browser")
        if (path := shutil.which(name) or (name if Path(name).is_dir() else None))
    )
    made = digests(found)
    written: dict[str, tuple[str, str]] = {}
    with sync_playwright() as p, tempfile.TemporaryDirectory() as pages:
        browser = p.chromium.launch(executable_path=chrome)
        for picture in found:
            page = browser.new_page(
                viewport={"width": picture.width, "height": 600}, device_scale_factor=2
            )
            html = Path(pages) / "picture.html"
            html.write_text(
                '<!doctype html><meta charset="utf-8">'
                f'<link rel="stylesheet" href="{(assets() / "site.css").as_uri()}">'
                f'<link rel="stylesheet" href="{(HERE / "readme.css").as_uri()}">{picture.html}'
            )
            page.goto(html.as_uri())
            page.evaluate("document.fonts.ready")
            shot = page.locator("#picture").screenshot(omit_background=True)
            page.close()
            # 256 colours: a quarter of the size, and the eye does not see it.
            small = Image.open(io.BytesIO(shot)).quantize(
                256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE
            )
            small.save(folder / picture.file, optimize=True)
            drawn = hashlib.sha256((folder / picture.file).read_bytes()).hexdigest()[:16]
            written[picture.file] = (made[picture.file], drawn)
        browser.close()
    return written


def main() -> int:
    found = pictures()
    for old in IMAGES.glob("*.png"):
        if old.name not in {p.file for p in found}:
            old.unlink()
    written = draw(found, IMAGES)
    lines = [f"{name} {source} {drawn}\n" for name, (source, drawn) in sorted(written.items())]
    (IMAGES / SOURCES).write_text("".join(lines))
    weight = sum(path.stat().st_size for path in IMAGES.glob("*.png"))
    print(f"{len(written)} pictures in {IMAGES}, {weight / 2**20:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
