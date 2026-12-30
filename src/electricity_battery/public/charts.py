"""The page's charts, drawn as SVG by the project's own code (D-081, D-103).

A chart is an `<svg>` that stretches with the page inside a `.plot` that holds its words
(scale, hours) as text, so they never stretch. It is seen without JavaScript. The values
behind the hover are data attributes of the `<svg>`: one row per period or day, with the
labels and the names of the series; `site.js` shows them as one tooltip. They are the
API's values, rounded the same way (test T-274), and cost a few bytes per point, so a page
stays small (test T-283). Colours are in `site.css`, never written here.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from typing import Any

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.public.content import Day, Period

MINUS = "\u2212"
MISSING = "\u2013"  # an en dash where a value is missing
SERIES = ("forecast", "range from", "range to", "real price", "buys", "sells", "stored")
UNITS = ("€/MWh", "€/MWh", "€/MWh", "€/MWh", "MW", "MW", "MWh")
DOTS = 45  # with more evenings than this, a trend is a line without its points

Point = tuple[float, float]


def short(value: float) -> str:
    """A coordinate with at most two decimals."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def signed_number(value: float, digits: int = 0) -> str:
    """A number with a real minus sign, as every number of the pages."""
    # The + 0.0 turns a -0 left by the rounding into 0.
    return f"{round(value, digits) + 0.0:,.{digits}f}".replace("-", MINUS)


def ticks(low: float, high: float, count: int = 5) -> list[float]:
    """Round axis values covering low..high (about `count` of them)."""
    if high <= low:
        high = low + 1.0
    raw = (high - low) / count
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    first = math.floor(low / step) * step
    values = []
    value = first
    while value < high + step * 0.999:
        values.append(round(value, 10))
        value += step
    return values


@dataclass(frozen=True)
class Scale:
    """Heights in the drawing, from 0 (the top) to 100, of the values low..high."""

    low: float
    high: float

    def __call__(self, value: float) -> float:
        return 100 - (value - self.low) / ((self.high - self.low) or 1.0) * 100


def clock_change(periods: Sequence[Period]) -> bool:
    return len({p.start.astimezone(MADRID).utcoffset() for p in periods}) > 1


def local_time(start: datetime, with_offset: bool) -> str:
    """The Madrid time of a period; with its offset on clock-change days (T-282)."""
    moment = start.astimezone(MADRID)
    text = f"{moment:%H:%M}"
    if with_offset:
        offset = moment.utcoffset()
        hours = int(offset.total_seconds() // 3600) if offset else 0
        text += f" (UTC+{hours})"
    return text


def blocks(powers: Sequence[float], gap: int = 2) -> list[tuple[int, int]]:
    """The stretches (first period, one past the last) in which the battery works; pauses of
    up to `gap` periods do not cut them."""
    found: list[tuple[int, int]] = []
    for i, power in enumerate(powers):
        if power > 0:
            if found and i - found[-1][1] < gap + 1:
                found[-1] = (found[-1][0], i + 1)
            else:
                found.append((i, i + 1))
    return found


def _path(points: Sequence[Point]) -> str:
    return "M" + "L".join(f"{short(x)} {short(y)}" for x, y in points)


def _line(points: Sequence[Point], css: str) -> str:
    return f'<path class="{css}" d="{_path(points)}"/>'


def _data(value: object) -> str:
    return escape(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


@dataclass(frozen=True)
class Hover:
    """What the tooltip shows: a label per point, and one row of values per point."""

    labels: list[str]
    names: Sequence[str]
    units: Sequence[str]
    rows: list[list[float | None]]
    slots: int = 0  # places along the axis, when there are more than points

    def attributes(self) -> str:
        slots = f' data-slots="{self.slots}"' if self.slots else ""
        return (
            f'data-labels="{_data(self.labels)}" data-names="{_data(self.names)}" '
            f'data-units="{_data(self.units)}" data-rows="{_data(self.rows)}"{slots} tabindex="0"'
        )


def _svg(chart_id: str, title: str, width: int, inner: str, hover: Hover | None) -> str:
    extra = f" {hover.attributes()}" if hover else ""
    return (
        f'<svg class="chart" id="{chart_id}" viewBox="0 0 {width} 100" preserveAspectRatio="none" '
        f'role="img" aria-label="{escape(title)}"{extra}>{inner}</svg>'
    )


def _scale_lines(marks: Sequence[float], y: Scale, width: int) -> str:
    out = []
    for v in marks:
        at = short(y(v))
        css = "zero" if abs(v) < 1e-9 else "grid"
        out.append(f'<line class="{css}" x1="0" x2="{width}" y1="{at}" y2="{at}"/>')
    return "".join(out)


def _scale_words(marks: Sequence[float], y: Scale, unit: str = "") -> str:
    step = marks[1] - marks[0]
    digits = max(0, -math.floor(math.log10(step))) if step < 1 else 0
    return "".join(
        f'<span class="y" style="top:{short(y(v))}%">{signed_number(v, digits)}{unit}</span>'
        for v in marks
    )


def hour_words(periods: Sequence[Period], every: int = 6, wide_only: bool = False) -> str:
    """The hours of Madrid under a chart, `every` so many; on a phone only some are shown."""
    out = []
    n = len(periods)
    for i, p in enumerate(periods):
        moment = p.start.astimezone(MADRID)
        if moment.minute or moment.hour % every:
            continue
        css = " ".join(
            c
            for c, on in (("first", i == 0), ("long", wide_only and moment.hour != 2 * every))
            if on
        )
        out.append(
            f'<span{f' class="{css}"' if css else ""} style="left:{short(i / n * 100)}%">'
            f"{moment:%H:%M}</span>"
        )
    return f'<div class="hours" aria-hidden="true">{"".join(out)}</div>'


def _place(first: int, last: int, of: int) -> str:
    """Where a stretch of periods goes across the chart."""
    return f"left:{short(first / of * 100)}%;width:{short((last - first) / of * 100)}%"


def lanes(periods: Sequence[Period]) -> str:
    """When the battery buys and sells, under the prices."""
    n = len(periods)
    out = []
    for name, powers in (
        ("buys", [p.charge_mw for p in periods]),
        ("sells", [p.discharge_mw for p in periods]),
    ):
        marks = "".join(
            f'<i class="{name}" style="{_place(a, b, n)}"></i>' for a, b in blocks(powers)
        )
        out.append(f'<div class="lane"><b>{name}</b>{marks}</div>')
    return f'<div class="lanes">{"".join(out)}</div>'


def prices(days: Sequence[Day], chart_id: str, title: str, plan: bool = True) -> str:
    """The forecast of one or more days in a row with its 80 % range, the real price of the
    days already paid, and (with `plan`) when the battery buys and sells."""
    periods = [p for d in days for p in d.periods]
    paid = [d.evaluated for d in days for _ in d.periods]
    n = len(periods)
    values = [p.forecast for p in periods]
    values += [v for p in periods for v in (p.low, p.high) if v is not None]
    values += [p.price for p, on in zip(periods, paid, strict=True) if on and p.price is not None]
    marks = ticks(min(0.0, *values), max(values), 6)
    y = Scale(marks[0], marks[-1])
    drawn = _scale_lines(marks, y, n)
    ends = []  # where each day ends
    at = 0
    for d in days:
        if len(days) > 1 and not d.evaluated:
            width = len(d.periods)
            drawn = f'<rect class="next-day" x="{at}" y="0" width="{width}" height="100"/>' + drawn
        at += len(d.periods)
        ends.append(at)
    at = 0
    lines = []
    for d in days:
        rows = [(at + i + 0.5, p) for i, p in enumerate(d.periods)]
        lows = [(x, y(p.low)) for x, p in rows if p.low is not None]
        highs = [(x, y(p.high)) for x, p in rows if p.high is not None]
        if rows and len(lows) == len(highs) == len(rows):
            drawn += f'<path class="range" d="{_path([*highs, *reversed(lows)])}Z"/>'
            drawn += _line(lows, "edge") + _line(highs, "edge")
        lines.append(_line([(x, y(p.forecast)) for x, p in rows], "line forecast"))
        real = [(x, y(p.price)) for x, p in rows if p.price is not None]
        if d.evaluated and len(real) == len(rows):
            lines.append(_line(real, "line real"))
        at += len(d.periods)
    drawn += "".join(
        f'<line class="midnight" x1="{e}" x2="{e}" y1="0" y2="100"/>' for e in ends[:-1]
    )
    labels = []
    for d in days:
        with_offset = clock_change(d.periods)
        name = f"{d.delivery_day.day} {d.delivery_day:%b} " if len(days) > 1 else ""
        labels += [name + local_time(p.start, with_offset) for p in d.periods]
    hover = Hover(
        labels,
        SERIES,
        UNITS,
        [
            [_round(p.forecast), _round(p.low), _round(p.high), _round(p.price) if on else None,
             _round(p.charge_mw, 3), _round(p.discharge_mw, 3), _round(p.stored_mwh, 3)]
            for p, on in zip(periods, paid, strict=True)
        ],
    )  # fmt: skip
    waiting = ""
    if len(days) > 1 and not days[-1].evaluated:
        wide = f"width:{short(len(days[-1].periods) / n * 100)}%"
        waiting = f'<span class="not-yet hand" style="{wide}">the real price is not out yet</span>'
    return (
        f'<div class="plot"><div class="drawn">'
        f"{_svg(chart_id, title, n, drawn + ''.join(lines), hover)}{_scale_words(marks, y)}"
        f"{waiting}</div>"
        f"{lanes(periods) if plan else ''}{hour_words(periods, wide_only=len(days) > 1)}</div>"
    )


# ---------------------------------------------------------------- a day in columns (Home)


@dataclass(frozen=True)
class Turn:
    """The battery buying or selling: from one period to another, at a mean price."""

    word: str
    first: int
    last: int  # one past
    price: float


def turns(periods: Sequence[Period]) -> list[Turn]:
    """The times the battery changes side in a day: buys, sells, buys..."""
    found: list[tuple[str, int, int]] = []
    for i, p in enumerate(periods):
        word = "buys" if p.charge_mw > 0 else "sells" if p.discharge_mw > 0 else ""
        if word and found and found[-1][0] == word:
            found[-1] = (word, found[-1][1], i + 1)
        elif word:
            found.append((word, i, i + 1))
    out = []
    for word, a, b in found:
        part = [(p.price or 0.0, p.charge_mw + p.discharge_mw) for p in periods[a:b]]
        energy = sum(power for _, power in part)
        out.append(Turn(word, a, b, sum(price * power for price, power in part) / energy))
    return out


ORDER = ("first", "second", "third", "fourth", "fifth", "sixth")


def columns(day: Day) -> str:
    """A paid day as one column for each real price, with what the battery did over them."""
    periods = day.periods
    n = len(periods)
    real = [p.price or 0.0 for p in periods]
    floor = min(0.0, *real)
    y = Scale(floor, max(real) * 1.12)
    zero = y(0.0)
    bars = []
    for i, p in enumerate(periods):
        css = "buys" if p.charge_mw > 0 else "sells" if p.discharge_mw > 0 else ""
        top = min(zero, y(real[i]))
        bars.append(
            f'<rect{f' class="{css}"' if css else ""} x="{short(i + 0.1)}" y="{short(top)}" '
            f'width=".8" height="{short(abs(zero - y(real[i])))}"/>'
        )
    found = turns(periods)
    said = "".join(
        f'<span class="said hand {t.word}" style="left:{short((t.first + t.last) / 2 / n * 100)}%;'
        f'bottom:{short(100 - y(max(real[t.first : t.last])))}%">{t.word}<br>'
        f"at {signed_number(t.price)} €</span>"
        for t in found
    )
    cycles = "".join(
        f'<span style="{_place(a.first, b.last, n)}">'
        '<svg aria-hidden="true" viewBox="0 0 200 20" preserveAspectRatio="none">'
        '<path d="M2 2C3 11 10 10 40 10S96 9 100 18C104 9 130 11 160 10S198 11 198 2"/></svg>'
        f'<span class="hand">{ORDER[k]} cycle</span></span>'
        for k, (a, b) in enumerate(zip(found[::2], found[1::2], strict=False))
        if a.word == "buys"
    )
    title = (
        f"The {n} real prices of {day.delivery_day.day} {day.delivery_day:%B}. The battery "
        + ", then ".join(f"{t.word} at {signed_number(t.price)} €" for t in found)
    )
    hours = "".join(
        f'<span class="{css}" style="left:{at}%">{hour}:00</span>'
        for hour, at, css in (("00", 0, "first"), ("06", 25, ""), ("12", 50, ""), ("18", 75, ""),
                              ("24", 100, "last"))
    )  # fmt: skip
    return (
        f'<div class="drawn">{_svg("example-day", title, n, "".join(bars), None)}{said}</div>'
        f'<div class="hours" aria-hidden="true">{hours}</div>'
        f'<div class="cycles" aria-hidden="true">{cycles}</div>'
    )


# ---------------------------------------------------------------- monitoring


def _runs(points: Sequence[Point | None]) -> list[list[Point]]:
    """The points in stretches without a gap: a day without a value cuts the line."""
    out: list[list[Point]] = [[]]
    for point in points:
        if point is None:
            out.append([])
        else:
            out[-1].append(point)
    return [stretch for stretch in out if stretch]


@dataclass(frozen=True)
class Needle:
    """One of the three measures of the monitoring, evening after evening."""

    chart_id: str
    name: str
    unit: str  # % or €
    values: list[float | None]
    low: list[float | None] = field(default_factory=list)  # empty: no limit on that side
    high: list[float | None] = field(default_factory=list)
    goal: float | None = None
    floor: float | None = None  # the axis starts here at least


def trend(needle: Needle, rows: Sequence[dict[str, Any]], days_needed: int) -> str:
    """A needle over the evenings, with its normal zone behind."""
    n = len(rows)
    slots = max(14, n)
    limits = [line for line in (needle.low, needle.high) if line]
    seen = [v for line in (needle.values, *limits) for v in line if v is not None]
    if needle.goal is not None:
        seen.append(needle.goal)
    if needle.floor is not None:
        seen.append(needle.floor)
    marks = ticks(min(seen), max(seen), 4)
    y = Scale(marks[0], marks[-1])

    def points(line: Sequence[float | None]) -> list[Point | None]:
        return [None if v is None else (i + 0.5, y(v)) for i, v in enumerate(line)]

    drawn = ""
    known = [i for i in range(n) if all(line[i] is not None for line in limits)]
    if limits and known:
        # The zone fills the chart: its first and last days reach the sides.
        def side(line: list[float | None], edge: float) -> list[Point]:
            if not line:
                return [(0, edge), (slots, edge)]
            found = [(i + 0.5, y(line[i] or 0.0)) for i in known]
            return [(0, found[0][1]), *found, (slots, found[-1][1])]

        top, bottom = side(needle.high, 0.0), side(needle.low, 100.0)
        drawn += f'<path class="normal" d="{_path([*top, *reversed(bottom)])}Z"/>'
        for line, edge in ((needle.high, top), (needle.low, bottom)):
            drawn += _line(edge, "limit") if line else ""
    drawn += _scale_lines([m for m in marks if m], y, slots)
    if needle.goal is not None:
        at = short(y(needle.goal))
        drawn += f'<line class="goal" x1="0" x2="{slots}" y1="{at}" y2="{at}"/>'
    course = points(needle.values)
    for stretch in _runs(course):
        if len(stretch) > 1:
            drawn += _line(stretch, "line")
        elif n > DOTS:
            x, at_y = stretch[0]
            drawn += _line([(x - 0.4, at_y), (x + 0.4, at_y)], "line")
    dots = ""
    if n <= DOTS:
        for row, point in zip(rows, course, strict=True):
            if point is not None:
                hollow = " hollow" if row["days"] < days_needed else ""
                left, top_ = short(point[0] / slots * 100), short(point[1])
                dots += f'<span class="point{hollow}" style="left:{left}%;top:{top_}%"></span>'
    names = [needle.name]
    columns_ = [needle.values]
    for label, limit in (("normal from", needle.low), ("normal up to", needle.high)):
        if limit:
            names.append(label)
            columns_.append(limit)
    hover = Hover(
        [f"{r['delivery_day'].day} {r['delivery_day']:%b %Y}" for r in rows],
        names,
        [needle.unit] * len(names),
        [[_round(column[i]) for column in columns_] for i in range(n)],
        slots,
    )
    every = max(1, math.ceil(n / 14))
    words = "".join(
        f"<span{' class="long"' if (n - 1 - i) // every % 2 else ''} "
        f'style="left:{short((i + 0.5) / slots * 100)}%">{r["delivery_day"].day}'
        f"{f' {r["delivery_day"]:%b}' if n > 31 else ''}</span>"
        for i, r in enumerate(rows)
        if (n - 1 - i) % every == 0
    )
    title = f"{needle.name} on each evening, with its normal zone in yellow"
    unit = needle.unit if needle.unit == "%" else " €"
    return (
        f'<div class="plot"><div class="drawn">{_svg(needle.chart_id, title, slots, drawn, hover)}'
        f"{dots}{_scale_words(marks, y, unit)}</div>"
        f'<div class="hours" aria-hidden="true">{words}</div></div>'
    )


def dial(
    value: float | None,
    normal: tuple[float | None, float | None],
    span: tuple[float, float],
    unit: str,
    better: int = 0,
    goal: float | None = None,
) -> str:
    """A needle over its scale: the normal part in yellow, and which way is better."""
    a, b = span
    cx, cy = 140.0, 128.0

    def angle(v: float) -> float:
        return math.pi * (1 - (max(a, min(b, v)) - a) / (b - a))

    def at(v: float, r: float) -> str:
        return f"{cx + r * math.cos(angle(v)):.1f} {cy - r * math.sin(angle(v)):.1f}"

    def arc(p: float, q: float, r: float) -> str:
        return f"M{at(p, r)}A{r:g} {r:g} 0 0 {int(q > p)} {at(q, r)}"

    def path(d: str, width: float, colour: str) -> str:
        return (
            f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width:g}" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def text(x: float, y: float, words: str, css: str, size: int, colour: str, end: bool) -> str:
        return (
            f'<text x="{x:.1f}" y="{y:.1f}" class="{css}" font-size="{size}" fill="{colour}" '
            f'text-anchor="{"end" if end else "start"}">{words}</text>'
        )

    low = a if normal[0] is None else max(a, normal[0])
    high = b if normal[1] is None else min(b, normal[1])
    out = f'<path d="{arc(a, b, 86)}" fill="none" stroke="#b9c9ea" stroke-width="20"/>'
    judged = normal != (None, None)
    if judged:
        out += (
            f'<path d="{arc(low, high, 86)}" fill="none" stroke="var(--yellow)" stroke-width="20"/>'
        )
    for i in range(11):
        v = a + (b - a) * i / 10
        out += path(f"M{at(v, 71)}L{at(v, 64)}", 2, "var(--ink)")
    for limit in normal:
        if limit is None or not a < limit < b:
            continue
        out += path(f"M{at(limit, 74)}L{at(limit, 99)}", 3, "var(--ink)")
        x, y = cx + 104 * math.cos(angle(limit)), cy - 104 * math.sin(angle(limit))
        left = x < cx
        words = signed_number(limit) + ("%" if unit == "%" else " €")
        out += text(x + (-3 if left else 3), y + 2, words, "tick", 14, "var(--ink)", left)
    if better:
        middle, width = (a + b) / 2, b - a
        p, q = middle + better * width * 0.06, middle + better * width * 0.36
        x, y = cx + 106 * math.cos(angle(q)), cy - 106 * math.sin(angle(q))
        turn = angle(q) + (math.pi / 2 if better < 0 else -math.pi / 2)
        head = "".join(
            f"M{x:.1f} {y:.1f}L{x + 11 * math.cos(turn + d):.1f} {y - 11 * math.sin(turn + d):.1f}"
            for d in (2.6, -2.6)
        )
        out += path(arc(p, q, 106) + head, 3.5, "var(--blue)")
        half = angle(middle + better * width * 0.2)
        out += text(
            cx + 117 * math.cos(half) + 4 * better, cy - 117 * math.sin(half), "better", "hand",
            25, "var(--blue)", better < 0,
        )  # fmt: skip
    if goal is not None:
        out += path(f"M{at(goal, 74)}L{at(goal, 103)}", 5, "var(--blue)")
        x, y = cx + 110 * math.cos(angle(goal)), cy - 110 * math.sin(angle(goal))
        out += text(x + 2, y, f"goal: {goal:.0f}%", "hand", 25, "var(--blue)", False)
    if value is not None:
        out += path(f"M{cx:g} {cy:g}L{at(value, 60)}", 6, "var(--ink)")
    out += f'<circle cx="{cx:g}" cy="{cy:g}" r="10" fill="var(--ink)"/>'
    return f'<svg aria-hidden="true" viewBox="0 0 280 146">{out}</svg>'


# ---------------------------------------------------------------- the test year


SHADES = ("#e3ecfd", "#a9c4f2", "#5b8df0", "#1554dc", "#0a1f4d")
DARKEST = 500.0  # € a day


def shade(euros: float) -> str:
    """The blue of a day of the test year: the darker, the more it earned."""
    t = max(0.0, min(1.0, euros / DARKEST)) * (len(SHADES) - 1)
    i = min(len(SHADES) - 2, int(t))
    ends = [[int(c[k : k + 2], 16) for k in (1, 3, 5)] for c in SHADES[i : i + 2]]
    return "#" + "".join(f"{round(p + (q - p) * (t - i)):02x}" for p, q in zip(*ends, strict=True))
