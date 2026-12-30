"""The page's charts, drawn as SVG by the project's own code (D-081).

Each chart is an `<svg>` inside the page with a title and a description, so it is seen
without JavaScript (the day pages also hold every value as a table). The values behind
the hover are data attributes of the `<svg>`: one row per period or day, the labels and
the names of the series; `site.js` shows them as one tooltip with a crosshair. They are
the API's values, rounded the same way (test T-274), and cost a few bytes per point, so a
page stays small however many days it shows (test T-283). Long ranges are thinned to at
most `MAX_POINTS` points. Colours are CSS variables of `site.css`, never written here.

Forms (dataviz guide): prices over the day as lines with the forecast's 80 % band, the
battery's power as bars above (discharge) and below (charge) zero, euros added up over
days as lines named at their ends, and each watched measure as a line with its limits
dashed (step 6.2). One axis per chart.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from typing import Any

from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.public.content import Day, Period

WIDTH, HEIGHT = 720, 300
LEFT, TOP, BOTTOM = 60, 28, 40
MAX_POINTS = 400
MISSING = "\u2013"  # an en dash where a value is missing


def number(value: float | None, digits: int = 2) -> str:
    return MISSING if value is None else f"{value:,.{digits}f}"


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


class Scale:
    """Maps values to pixels on one axis."""

    def __init__(self, low: float, high: float, start: float, end: float) -> None:
        self.low, self.high, self.start, self.end = low, high, start, end

    def __call__(self, value: float) -> float:
        span = self.high - self.low or 1.0
        return self.start + (value - self.low) / span * (self.end - self.start)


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


@dataclass(frozen=True)
class Hover:
    """What the tooltip shows: a label per point, the series' names and units, and one row
    of values per point (None where a series has no value)."""

    x0: float  # the x of the first point
    dx: float  # the distance between points
    labels: list[str]
    names: list[str]
    units: list[str]
    digits: list[int]
    rows: list[list[float | None]]

    def attributes(self) -> str:
        def data(value: object) -> str:
            return escape(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

        return (
            f'data-x0="{self.x0:.2f}" data-dx="{self.dx:.4f}" data-labels="{data(self.labels)}" '
            f'data-names="{data(self.names)}" data-units="{data(self.units)}" '
            f'data-digits="{data(self.digits)}" data-rows="{data(self.rows)}"'
        )


def _open(chart_id: str, title: str, description: str, right: int, hover: Hover) -> list[str]:
    return [
        f'<svg class="chart" id="{chart_id}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-labelledby="{chart_id}-t {chart_id}-d" tabindex="0" '
        f'data-left="{LEFT}" data-right="{WIDTH - right}" data-top="{TOP}" '
        f'data-bottom="{HEIGHT - BOTTOM}" {hover.attributes()}>',
        f'<title id="{chart_id}-t">{escape(title)}</title>',
        f'<desc id="{chart_id}-d">{escape(description)}</desc>',
    ]


def _y_axis(y: Scale, values: list[float], unit: str, right: int) -> list[str]:
    out = []
    step = values[1] - values[0] if len(values) > 1 else 1.0
    digits = max(0, -math.floor(math.log10(step))) if step < 1 else 0
    for v in values:
        py = y(v)
        cls = "zero" if abs(v) < 1e-9 else "grid"
        out.append(
            f'<line class="{cls}" x1="{LEFT}" x2="{WIDTH - right}" y1="{py:.1f}" y2="{py:.1f}"/>'
        )
        out.append(
            f'<text class="tick" x="{LEFT - 8}" y="{py + 4:.1f}" text-anchor="end">'
            f"{v:,.{digits}f}</text>"
        )
    out.append(
        f'<text class="unit" x="{LEFT - 8}" y="{TOP - 14}" text-anchor="end">{escape(unit)}</text>'
    )
    return out


def _period_x_axis(periods: Sequence[Period], x: Scale) -> list[str]:
    """Labels every three hours of Madrid time (the first period of each such hour)."""
    out = []
    seen: set[tuple[int, Any]] = set()
    for i, p in enumerate(periods):
        moment = p.start.astimezone(MADRID)
        key = (moment.hour, moment.utcoffset())
        if moment.minute == 0 and moment.hour % 3 == 0 and key not in seen:
            seen.add(key)
            px = x(i)
            out.append(
                f'<text class="tick" x="{px:.1f}" y="{HEIGHT - BOTTOM + 18}" '
                f'text-anchor="middle">{moment:%H:%M}</text>'
            )
    out.append(
        f'<line class="axis" x1="{LEFT}" x2="{x(len(periods)):.1f}" '
        f'y1="{HEIGHT - BOTTOM}" y2="{HEIGHT - BOTTOM}"/>'
    )
    return out


def _path(points: Sequence[tuple[float, float]]) -> str:
    return " ".join(
        f"{'M' if k == 0 else 'L'}{px:.1f},{py:.1f}" for k, (px, py) in enumerate(points)
    )


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def price_chart(day: Day, chart_id: str) -> str:
    """The forecast with its 80 % band, and the real price once the day is evaluated."""
    periods = day.periods
    n = len(periods)
    right = 16
    values = [p.forecast for p in periods]
    values += [v for p in periods for v in (p.low, p.high, p.price) if v is not None]
    marks = ticks(min(values), max(values))
    y = Scale(marks[0], marks[-1], HEIGHT - BOTTOM, TOP)
    x = Scale(0, n, LEFT, WIDTH - right)
    mid = [x(i + 0.5) for i in range(n)]
    kind = "the 7-day mean used as forecast" if day.used == "safety" else "the forecast"
    real = " and the real price" if day.evaluated else ""
    with_offset = clock_change(periods)
    hover = Hover(
        x0=mid[0],
        dx=x(1) - x(0),
        labels=[local_time(p.start, with_offset) for p in periods],
        names=["7-day mean" if day.used == "safety" else "forecast", "band low", "band high",
               "real price"],
        units=["€/MWh"] * 4,
        digits=[2] * 4,
        rows=[[_round(p.forecast), _round(p.low), _round(p.high), _round(p.price)]
              for p in periods],
    )  # fmt: skip
    out = _open(
        chart_id,
        f"Day-ahead price of {day.delivery_day:%d %B %Y}, €/MWh",
        f"{n} periods: {kind}{' with its 80 % band' if periods[0].low is not None else ''}"
        f"{real}, in Madrid time.",
        right,
        hover,
    )
    out += _y_axis(y, marks, "€/MWh", right)
    out += _period_x_axis(periods, x)
    highs = [p.high for p in periods if p.high is not None]
    lows = [p.low for p in periods if p.low is not None]
    if len(highs) == len(lows) == n:
        top = [(mid[i], y(v)) for i, v in enumerate(highs)]
        bottom = [(mid[i], y(v)) for i, v in reversed(list(enumerate(lows)))]
        out.append(f'<path class="band s1" d="{_path(top + bottom)} Z"/>')
    line = _path([(mid[i], y(p.forecast)) for i, p in enumerate(periods)])
    out.append(f'<path class="line s1" d="{line}"/>')
    real_prices = [p.price for p in periods if p.price is not None]
    if day.evaluated and len(real_prices) == n:
        points = [(mid[i], y(v)) for i, v in enumerate(real_prices)]
        out.append(f'<path class="line s2" d="{_path(points)}"/>')
    out.append("</svg>")
    return "\n".join(out)


def plan_chart(day: Day, chart_id: str) -> str:
    """The battery's power: discharge (selling) above zero, charge (buying) below."""
    periods = day.periods
    n = len(periods)
    right = 16
    power = [p.discharge_mw - p.charge_mw for p in periods]
    top = max(1.0, max(power))
    bottom = min(-1.0, min(power))
    marks = ticks(bottom, top, 4)
    y = Scale(marks[0], marks[-1], HEIGHT - BOTTOM, TOP)
    x = Scale(0, n, LEFT, WIDTH - right)
    with_offset = clock_change(periods)
    hover = Hover(
        x0=x(0.5),
        dx=x(1) - x(0),
        labels=[local_time(p.start, with_offset) for p in periods],
        names=["charge", "discharge", "stored"],
        units=["MW", "MW", "MWh"],
        digits=[3, 3, 3],
        rows=[[_round(p.charge_mw, 3), _round(p.discharge_mw, 3), _round(p.stored_mwh, 3)]
              for p in periods],
    )  # fmt: skip
    out = _open(
        chart_id,
        f"Battery plan of {day.delivery_day:%d %B %Y}, MW",
        f"{n} periods: discharging (selling) above zero, charging (buying) below zero, "
        "in Madrid time.",
        right,
        hover,
    )
    out += _y_axis(y, marks, "MW", right)
    out += _period_x_axis(periods, x)
    width = x(1) - x(0)
    gap = min(2.0, width * 0.3)
    zero = y(0.0)
    out.append('<g class="bars s1">')
    for i, value in enumerate(power):
        if abs(value) < 1e-6:
            continue
        py = y(value)
        top_y, height = (py, zero - py) if value > 0 else (zero, py - zero)
        out.append(
            f'<rect class="bar" x="{x(i) + gap / 2:.1f}" y="{top_y:.1f}" '
            f'width="{width - gap:.2f}" height="{height:.1f}" rx="1"/>'
        )
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def _runs(points: Sequence[tuple[float, float] | None]) -> list[list[tuple[float, float]]]:
    """The points in stretches without a gap: a day without a value cuts the line."""
    out: list[list[tuple[float, float]]] = [[]]
    for point in points:
        if point is None:
            out.append([])
        else:
            out[-1].append(point)
    return [stretch for stretch in out if stretch]


def limits_chart(
    days: Sequence[date],
    values: Sequence[float | None],
    limits: Sequence[tuple[str, Sequence[float | None]]],
    chart_id: str,
    title: str,
    name: str,
    unit: str,
) -> str:
    """One measure over the days with the limits of what is normal as dashed lines, each
    named at its end (step 6.2). A day that could not be measured is a gap, never a zero."""
    if len(days) > MAX_POINTS:
        # Thinning could hide the day a limit was passed: the last days are kept instead.
        days, values = days[-MAX_POINTS:], values[-MAX_POINTS:]
        limits = [(label, line[-MAX_POINTS:]) for label, line in limits]
    n = len(days)
    right = 150
    there = [v for line in (values, *(line for _, line in limits)) for v in line if v is not None]
    marks = ticks(min(there), max(there))
    y = Scale(marks[0], marks[-1], HEIGHT - BOTTOM, TOP)
    x = Scale(0, max(n - 1, 1), LEFT, WIDTH - right)
    hover = Hover(
        x0=x(0),
        dx=x(1) - x(0),
        labels=[f"{d:%d %b %Y}" for d in days],
        names=[name, *(label for label, _ in limits)],
        units=[unit] * (1 + len(limits)),
        digits=[2] * (1 + len(limits)),
        rows=[[_round(line[i]) for line in (values, *(li for _, li in limits))] for i in range(n)],
    )
    out = _open(
        chart_id,
        title,
        f"{n} days: {name}, with the limits of what is normal as dashed lines.",
        right,
        hover,
    )
    out += _y_axis(y, marks, unit, right)
    out += _day_x_axis(days, x, right)
    ends: list[tuple[float, str, str]] = []
    for label, line in limits:
        for stretch in _runs([None if v is None else (x(i), y(v)) for i, v in enumerate(line)]):
            stretch = (
                [*stretch, (stretch[0][0] + 4, stretch[0][1])] if len(stretch) == 1 else stretch
            )
            out.append(f'<path class="line ref" d="{_path(stretch)}"/>')
        last = next((v for v in reversed(line) if v is not None), None)
        if last is not None:
            ends.append((y(last), label, "ref"))
    for stretch in _runs([None if v is None else (x(i), y(v)) for i, v in enumerate(values)]):
        if len(stretch) == 1:
            out.append(
                f'<circle class="dot s1" cx="{stretch[0][0]:.1f}" cy="{stretch[0][1]:.1f}" r="4"/>'
            )
        else:
            out.append(f'<path class="line s1" d="{_path(stretch)}"/>')
    out += _end_names(ends, right)
    out.append("</svg>")
    return "\n".join(out)


def _day_x_axis(days: Sequence[date], x: Scale, right: int) -> list[str]:
    out = []
    for i in range(0, len(days), max(1, len(days) // 6)):
        out.append(
            f'<text class="tick" x="{x(i):.1f}" y="{HEIGHT - BOTTOM + 18}" '
            f'text-anchor="middle">{days[i]:%d %b %y}</text>'
        )
    out.append(
        f'<line class="axis" x1="{LEFT}" x2="{WIDTH - right}" '
        f'y1="{HEIGHT - BOTTOM}" y2="{HEIGHT - BOTTOM}"/>'
    )
    return out


def _end_names(ends: list[tuple[float, str, str]], right: int) -> list[str]:
    """Names at the ends of the lines, pushed apart so they never overlap."""
    out = []
    placed: list[float] = []
    for py, name, cls in sorted(ends):
        at = max(py, placed[-1] + 14) if placed else py
        placed.append(at)
        out.append(
            f'<text class="end {cls}" x="{WIDTH - right + 8}" y="{at + 4:.1f}">'
            f"{escape(name)}</text>"
        )
    return out


def euros_chart(
    rows: Sequence[dict[str, Any]],
    series: Sequence[str],
    names: dict[str, str],
    chart_id: str,
    title: str,
) -> str:
    """Euros added up over days, one line per strategy named at its end; the maximum is a
    dashed reference line. Over `MAX_POINTS` days, every k-th day is drawn (and the last)."""
    if len(rows) > MAX_POINTS:
        k = math.ceil(len(rows) / MAX_POINTS)
        rows = [r for i, r in enumerate(rows) if i % k == 0 or i == len(rows) - 1]
    n = len(rows)
    right = 150
    finals = [rows[-1][s] for s in series]
    marks = ticks(min(0.0, *(r[s] for r in rows for s in series)), max(finals))
    y = Scale(marks[0], marks[-1], HEIGHT - BOTTOM, TOP)
    x = Scale(0, max(n - 1, 1), LEFT, WIDTH - right)
    days = [date.fromisoformat(r["delivery_day"]) for r in rows]
    hover = Hover(
        x0=x(0),
        dx=x(1) - x(0) if n > 1 else 1.0,
        labels=[f"{d:%d %b %Y}" for d in days],
        names=[names[s] for s in series],
        units=["€"] * len(series),
        digits=[2] * len(series),
        rows=[[_round(r[s]) for s in series] for r in rows],
    )
    out = _open(
        chart_id,
        title,
        f"{n} days, euros added up per strategy: " + ", ".join(names[s] for s in series) + ".",
        right,
        hover,
    )
    out += _y_axis(y, marks, "€", right)
    out += _day_x_axis(days, x, right)
    ends: list[tuple[float, str, str]] = []
    for k, s in enumerate(series):
        cls = "line ref" if s == "perfect_foresight" else f"line s{k + 1}"
        points = [(x(i), y(r[s])) for i, r in enumerate(rows)]
        if n == 1:
            points.append((x(0) + 4, points[0][1]))
        out.append(f'<path class="{cls}" d="{_path(points)}"/>')
        ends.append((y(rows[-1][s]), names[s], cls.split()[-1]))
    out += _end_names(ends, right)
    out.append("</svg>")
    return "\n".join(out)
