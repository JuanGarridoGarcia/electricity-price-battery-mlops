"""The picture of the day of the README (D-104): the bet for the next day and the last paid
days, drawn again after every run and published with the site.

GitHub shows a README without styles nor scripts of its own, so what changes every day can
only be an image. It is an SVG that carries its fonts inside, because an image may not ask
for anything else, in two sizes: a computer's and a phone's. Its numbers are those of the
API, rounded as they are shown (test T-379).
"""

import base64
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html import escape
from importlib import resources

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.public import charts, pages
from electricity_battery.public.content import Day, Period, Site

FILES = ("assets/today.svg", "assets/today-phone.svg")
BUDGET = 150 * 2**10  # bytes of each one, fonts included
PAID_DAYS = 5
NUMBERS = ("no", "one", "two", "three", "four", "five")
# The colours of assets/site.css: an image cannot read a style sheet.
NIGHT, INK, YELLOW, BLUE, SOFT = "#0b2d80", "#0a1f4d", "#ffd23f", "#7299ee", "#d3e0ff"
HOURS = ("00:00", "06:00", "12:00", "18:00")
FONTS = {"Fraunces": "fraunces", "Inter": "inter", "Caveat": "caveat"}


@dataclass(frozen=True)
class Shape:
    """Where each part goes, in pixels."""

    width: int
    height: int
    left: int  # of the bet
    chart_top: int
    chart_width: int
    chart_height: int
    days_left: int
    days_top: int
    days_width: int
    lines: bool  # the title and the words in two lines


COMPUTER = Shape(880, 340, 30, 88, 500, 200, 568, 26, 282, lines=False)
PHONE = Shape(400, 654, 20, 142, 360, 170, 20, 366, 360, lines=True)


def _text(x: float, y: float, css: str, words: str, anchor: str = "start") -> str:
    """Words at a point; `words` is already escaped (it may hold a <tspan>)."""
    place = f' text-anchor="{anchor}"' if anchor != "start" else ""
    return f'<text x="{charts.short(x)}" y="{charts.short(y)}" class="{css}"{place}>{words}</text>'


def _style() -> str:
    folder = resources.files("electricity_battery.public").joinpath("assets", "fonts")
    faces = "".join(
        f"@font-face{{font-family:{family};font-weight:100 900;src:url(data:font/woff2;base64,"
        f"{base64.b64encode(folder.joinpath(f'{name}.woff2').read_bytes()).decode()})}}"
        for family, name in FONTS.items()
    )
    return (
        f"<style>{faces}text{{font-family:Inter,sans-serif;fill:{SOFT}}}"
        ".t{font:700 25px Fraunces,serif;fill:#fff}"
        f".y{{fill:{YELLOW}}}.p{{font-size:15px}}.b{{font-weight:700;fill:#fff}}"
        ".h{font:700 23px Caveat,cursive;fill:#fff}.s{font-size:13px}"
        f".n{{font:700 18px Fraunces,serif;fill:#fff}}.h.y{{fill:{YELLOW}}}</style>"
    )


def _words(day: Day) -> list[str]:
    """What the plan is and what it expects, in one or two sentences."""
    if day.used == "idle" or not day.periods:
        return ["No plan was ready in time,", "so the battery stays idle."]
    made = "Made"
    if day.used != "official":
        made = f"{pages.PLANS.get(day.used, 'Plan')}, made"
    if day.made_at:
        moment = day.made_at.astimezone(MADRID)
        made += f" on {pages.day_month(moment.date())} at {moment:%H:%M}."
    if not charts.turns(day.periods):
        return [made, "The prices are too flat to trade."]
    expected = f'<tspan class="b">{pages.euros(day.planned_euros)} €</tspan>'
    return [made, f"It expects to earn {expected}."]


def _marks(
    periods: Sequence[Period], x: Callable[[float], float], y: Callable[[float], float], width: int
) -> str:
    """Write "buys" and "sells" over the hours in which it does, without one on top of another."""
    out: list[str] = []
    placed: list[tuple[float, float]] = []
    for turn in charts.turns(periods):
        words = [p.forecast for p in periods[turn.first : turn.last]]
        at = min(max(x((turn.first + turn.last) / 2), x(0) + 22), x(0) + width - 22)
        height = y(max(0.0, *words)) - 9
        while any(abs(at - a) < 48 and abs(height - h) < 20 for a, h in placed):
            height -= 4
        placed.append((at, height))
        css = "h" if turn.word == "buys" else "h y"
        out.append(_text(at, height, css, turn.word, "middle"))
    return "".join(out)


def _chart(day: Day, shape: Shape) -> str:
    """The forecast, one column for each period, with the hours in which it buys and sells."""
    n = len(day.periods)
    prices = [p.forecast for p in day.periods]
    low, high = min(0.0, *prices), max(1.0, *prices)
    top, room = shape.chart_top + 44, shape.chart_height - 44
    step = shape.chart_width / n

    def x(period: float) -> float:
        return shape.left + period * step

    def y(price: float) -> float:
        return top + room * (high - price) / (high - low)

    bars: dict[str, list[str]] = {BLUE: [], "#fff": [], YELLOW: []}
    for i, p in enumerate(day.periods):
        colour = "#fff" if p.charge_mw > 0 else YELLOW if p.discharge_mw > 0 else BLUE
        a, b = sorted((y(p.forecast), y(0.0)))
        bars[colour].append(
            f"M{charts.short(x(i + 0.08))} {charts.short(a)}"
            f"h{charts.short(step * 0.84)}V{charts.short(b)}h-{charts.short(step * 0.84)}z"
        )
    drawn = "".join(f'<path d="{"".join(d)}" fill="{c}"/>' for c, d in bars.items() if d)
    # Each hour under its own column, also on the days of 23 and 25 hours.
    clock = [f"{p.start.astimezone(MADRID):%H:%M}" for p in day.periods]
    under = {word: clock.index(word) for word in HOURS if word in clock} | {"24:00": n}
    hours = "".join(
        _text(x(i), shape.chart_top + shape.chart_height + 21, "s", word,
              {0: "start", n: "end"}.get(i, "middle"))
        for word, i in under.items()
    )  # fmt: skip
    ground = (
        f'<path d="M{shape.left} {charts.short(y(0.0))}h{shape.chart_width}" '
        'stroke="#fff" stroke-width="3"/>'
    )
    return drawn + ground + _marks(day.periods, x, y, shape.chart_width) + hours


def _battery(day: Day, middle: float, top: float) -> str:
    """A paid day: the battery filled to its share of the most it could have earned."""
    paid = (day.euros or {}).get("used")
    filled = 100 * pages.full(day.capture_rate)
    return (
        f'<rect x="{charts.short(middle - 9)}" y="{top}" width="18" height="7" rx="3" fill="#fff"/>'
        f'<rect x="{charts.short(middle - 22)}" y="{top + 7}" width="44" height="112" rx="9" '
        'fill="none" stroke="#fff" stroke-width="3"/>'
        f'<rect x="{charts.short(middle - 18)}" y="{charts.short(top + 11 + 104 - 1.04 * filled)}" '
        f'width="36" height="{charts.short(1.04 * filled)}" rx="5" fill="{YELLOW}"/>'
        + _text(middle, top + 142, "n", pages.share(day.capture_rate), "middle")
        + _text(middle, top + 160, "s b", f"{pages.euros(paid, 0)} €", "middle")
        + _text(middle, top + 177, "s", pages.short_day(day.delivery_day), "middle")
    )


def _paid(days: Sequence[Day], shape: Shape) -> str:
    left, top = shape.days_left, shape.days_top
    if not days:
        return _text(left, top + 25, "t", "No day paid yet")
    title = f'The last <tspan class="y">{NUMBERS[len(days)]} days</tspan>'
    if len(days) == 1:
        title = 'The <tspan class="y">first day</tspan>'
    column = shape.days_width / PAID_DAYS
    return (
        _text(left, top + 25, "t", title)
        + _text(left, top + 48, "p", "Filled to its share of the most")
        + _text(left, top + 67, "p", "it could have earned.")
        + "".join(_battery(day, left + column * (k + 0.5), top + 84) for k, day in enumerate(days))
    )


def described(site: Site) -> str:
    """The picture in words, for who cannot see it."""
    day = site.latest
    paid = site.evaluated[-PAID_DAYS:]
    said = [f"The forecast for {pages.week_day(day.delivery_day)}, with its plan."] if day else []
    said += [
        f"{pages.day_month(d.delivery_day)}: {pages.euros((d.euros or {}).get('used'))} €, "
        f"{pages.share(d.capture_rate)} of the most possible."
        for d in paid
    ]
    return " ".join(said)


def picture(site: Site, shape: Shape) -> str:
    """The whole image, as SVG."""
    day = site.latest
    bet = ""
    if day is not None:
        when = f'<tspan class="y">{escape(pages.week_day(day.delivery_day))}</tspan>'
        said = _words(day)
        if shape.lines:
            bet = _text(shape.left, 50, "t", "Its bet for") + _text(shape.left, 80, "t", when)
            bet += "".join(
                _text(shape.left, 106 + 20 * k, "p", line) for k, line in enumerate(said)
            )
        else:
            bet = _text(shape.left, 51, "t", f"Its bet for {when}")
            bet += _text(shape.left, 74, "p", " ".join(said))
        if day.periods:
            bet += _chart(day, shape)
    grid = (
        '<pattern id="g" width="20" height="20" patternUnits="userSpaceOnUse">'
        '<path d="M20 0H0V20" fill="none" stroke="#fff" stroke-opacity=".05"/></pattern>'
        '<pattern id="G" width="100" height="100" patternUnits="userSpaceOnUse">'
        '<path d="M100 0H0V100" fill="none" stroke="#fff" stroke-opacity=".09"/></pattern>'
    )
    whole = f'width="{shape.width}" height="{shape.height}" rx="16"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{shape.width}" height="{shape.height}" '
        f'viewBox="0 0 {shape.width} {shape.height}" role="img" aria-labelledby="a b">'
        f'<title id="a">What the battery is doing today</title>'
        f'<desc id="b">{escape(described(site))}</desc>{_style()}<defs>{grid}</defs>'
        f'<rect {whole} fill="{NIGHT}"/><rect {whole} fill="url(#g)"/><rect {whole} '
        f'fill="url(#G)"/>{bet}{_paid(site.evaluated[-PAID_DAYS:], shape)}</svg>\n'
    )


def pictures(site: Site) -> dict[str, str]:
    """The two files of the site, by name."""
    return dict(zip(FILES, (picture(site, COMPUTER), picture(site, PHONE)), strict=True))
