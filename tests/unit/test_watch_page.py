"""T-313 to T-315: the monitoring page of the public site and its JSON (step 6.2, D-091),
built from made-up saved results."""

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery.live import daily
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import metrics, notices
from electricity_battery.monitoring.store import MEANS, MonitoringStore
from electricity_battery.public import build, charts, content, pages, watch
from electricity_battery.public import test_year as years
from tests.unit import site_samples as ss
from tests.unit import watch_samples as ws
from tests.unit.test_site import make_site, read_json, svg_data, svg_of

FIRST = ss.FIRST


def monitored_site(
    tmp_path: Path, means: pl.DataFrame, layout: ss.Layout, unusual: tuple[str, ...] = ()
) -> tuple[Path, content.Site]:
    """The site of a made-up state whose evening runs saved `means`."""
    data = tmp_path / "data"
    prices = ss.make_state(data, layout)
    if means.height:
        ws.save_days(data, means, unusual)
    site = content.collect(LiveStore(data), prices, years.load())
    folder = tmp_path / "site"
    build.write_site(site, folder)
    assert build.check(folder, []) == []
    return folder, site


def page_of(folder: Path) -> str:
    return (folder / "monitoring.html").read_text()


def words(html: str) -> str:
    """The text of a page without its tags."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ---------------------------------------------------------------- T-313


# T-313
def test_t313_the_page_says_what_was_saved(tmp_path: Path) -> None:
    daily = ws.history(12, seed=4, first=FIRST)
    means = ws.means_of(daily, ws.limits_of_history())
    folder, _ = monitored_site(tmp_path, means, ss.Layout(days=13, evaluated=12), ("wind_fc",))
    api = read_json(folder, "api/v1/monitoring.json")
    html = page_of(folder)
    for size in metrics.WINDOWS:
        saved = means.filter(pl.col("window") == size).sort("delivery_day")
        shown = api["means"]["official"][f"window_{size}"]
        assert shown["delivery_day"] == [str(d) for d in saved["delivery_day"]]
        assert shown["days_counted"] == saved["days"].to_list()
        assert shown["outside"] == saved["outside"].to_list()
        assert shown["margin"] == saved["interval"].to_list()
        for column, (name, digits) in watch.NUMBERS.items():
            expected = [None if v is None else round(v, digits) for v in saved[column]]
            assert shown[name] == expected, (size, name)
    # The charts: the 7-day mean of every evening, and whether it could be judged.
    week = api["means"]["official"]["window_7"]
    for chart, names, scale in (
        ("watch-error", ("relative_error", "relative_error_limit"), 100),
        ("watch-gain", ("gain", "gain_limit"), 1),
        ("watch-band", ("margin_held", "margin_low", "margin_high"), 100),
    ):
        drawn = svg_data(html, chart)["rows"]
        assert len(drawn) == 12
        figure = html[html.index(f'id="{chart}"') :].split("</figure>")[0]
        assert figure.count('class="point') == 12
        assert figure.count('class="point hollow"') == 5  # under six days: not judged
        for k, row in enumerate(drawn):
            for value, name in zip(row, names, strict=True):
                assert value == pytest.approx(week[name][k] * scale, abs=0.011), (chart, name)
    # The table of the last means, the unusual inputs and the health of each day.
    last = means.filter(pl.col("window") == 7).sort("delivery_day").row(-1, named=True)
    text = words(html)
    assert pages.share(last["relative_error"]) in text
    assert f"{pages.lead(last['gain'])} €" in text.replace("\u2212", charts.MINUS)
    assert api["inputs"]["official"] == [
        {"input": name, "unusual_7": name == "wind_fc", "unusual_28": name == "wind_fc"}
        for name in ws.INPUTS
    ]
    assert text.count(": unusual, last") == 1
    assert "wind, tomorrow : unusual, last 7 and 28 days" in text
    assert "1 input looks like nothing seen before." in text
    health = {r["delivery_day"]: r for r in api["health"]}
    assert set(health) == {str(FIRST + timedelta(days=k)) for k in range(13)}
    assert health[str(FIRST)]["used"] == "official"
    # What the warnings say is what the evening run saw.
    saved_states = notices.read(tmp_path / "data")
    assert [(w["warning"], w["active"], w["judged_days"]) for w in api["warnings"]] == [
        (s.key, s.active, s.judged) for s in saved_states
    ]
    fine = ("As good as in its own past.", "It holds the real price as often as it should.")
    for state, words_of_it in zip(saved_states, fine, strict=True):
        assert (words_of_it in text) is not state.active


# T-313
def test_t313_every_problem_of_a_run_has_its_words() -> None:
    source = (Path(daily.__file__)).read_text()
    keys = set(re.findall(r'"((?:download|plan|compute|image|evaluation)-[a-z]+)"', source))
    assert len(keys) > 5
    assert keys <= set(pages.PROBLEMS)
    # One that has no words yet is still said, and nothing is said twice.
    assert pages.problem_words("something-new, download-omie, another") == (
        "one of its steps failed; one download from OMIE failed"
    )


# T-313
def test_t313_with_two_days_it_says_there_are_not_enough(tmp_path: Path) -> None:
    means = ws.means_of(ws.history(2, first=FIRST), ws.limits_of_history())
    folder, _ = monitored_site(tmp_path, means, ss.Layout(days=3, evaluated=2))
    text = words(page_of(folder))
    assert text.count("Not enough days yet.") == 2
    assert "not judged yet: under 6 days of data" in text
    for reassuring in ("As good as in its own past", "as often as it should", "Warning on:"):
        assert reassuring not in text
    # Both evenings are on the charts, hollow.
    html = page_of(folder)
    assert html.count('class="point hollow"') == html.count('class="point') == 3 * 2
    api = read_json(folder, "api/v1/monitoring.json")
    assert [w["active"] for w in api["warnings"]] == [None, None]  # and never false
    assert api["days_needed"] == 6


# T-313
def test_t313_a_warning_reads_the_same_as_its_issue(tmp_path: Path) -> None:
    rows = [ws.verdict(FIRST + timedelta(days=k), k >= 5, "ok") for k in range(9)]
    folder, _ = monitored_site(tmp_path, ws.table_of(rows), ss.Layout(days=10, evaluated=9))
    text = words(page_of(folder))
    said = "Warning on: the model does worse than usual since 25 December, 4 evenings in a row."
    assert said in text
    assert "It does worse than usual." in text  # its light
    assert "It holds the real price as often as it should." in text  # the margin
    issue = notices.active(tmp_path / "data")[0][notices.MODEL]
    assert "since the delivery day 2026-12-25, 4 judged days in a row" in issue
    # Two days outside are said, without a warning.
    rows = [ws.verdict(FIRST + timedelta(days=k), k >= 7, "ok") for k in range(9)]
    folder, _ = monitored_site(tmp_path / "two", ws.table_of(rows), ss.Layout(days=9, evaluated=9))
    text = words(page_of(folder))
    said = "Outside what is normal, since 27 December, 2 evenings in a row. No warning yet"
    assert said in text
    assert "Warning on:" not in text
    assert "It does worse than usual." not in text


# ---------------------------------------------------------------- T-314


def numbers(value: Any) -> set[float]:
    if isinstance(value, dict):
        return set().union(*(numbers(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(numbers(v) for v in value)) if value else set()
    return {float(value)} if isinstance(value, int | float) else set()


# T-314
# T-277
def test_t314_only_the_names_of_the_inputs_and_the_fields_on_the_list(tmp_path: Path) -> None:
    means = ws.means_of(ws.history(9, first=FIRST), ws.limits_of_history())
    folder, _ = monitored_site(tmp_path, means, ss.Layout(days=9, evaluated=9), ws.INPUTS)
    api = read_json(folder, "api/v1/monitoring.json")
    assert build._keys(api) <= watch.FIELDS
    assert watch.FIELDS <= build.API_FIELDS
    # The distances and the means of the inputs (REE's and the gas's) are in no file.
    everything = "".join(
        p.read_bytes().decode(errors="ignore") for p in folder.rglob("*") if p.is_file()
    )
    for hidden in ("12345.6", "98765.4", "87654.3", "mean_now", "distance"):
        assert hidden not in everything
    assert numbers(api["inputs"]) <= {0.0, 1.0}  # unusual or not
    # The check refuses a file with any of them.
    api["inputs"]["official"][0]["mean_now"] = 98765.432
    (folder / "api" / "v1" / "monitoring.json").write_text(json.dumps(api))
    assert build.check(folder, []) == [
        "api/v1/monitoring.json: fields not on the list ['mean_now']"
    ]


# ---------------------------------------------------------------- T-315


# T-315
def test_t315_unusual_states_build(tmp_path: Path) -> None:
    # Nothing at all, and a flow that ran before there was any monitoring.
    empty = content.Site(days=[], updated_at=None, first_live_day=None, test_year=years.load())
    build.write_site(empty, tmp_path / "empty")
    assert build.check(tmp_path / "empty", []) == []
    assert "No live day yet" in page_of(tmp_path / "empty")
    folder, _ = make_site(tmp_path / "before")
    text = words(page_of(folder))
    assert text.count("Not enough days yet.") == 3  # the model, its range and the data
    assert "The last day paid, 23 December, has not been measured yet" in text
    # A lost day: no plan recorded and no measures. The line of the chart is cut there.
    means = ws.means_of(ws.history(12, first=FIRST), ws.limits_of_history())
    lost = FIRST + timedelta(days=9)
    data = tmp_path / "lost" / "data"
    ss.make_state(data, ss.Layout(days=12, evaluated=12))
    for folder_of in ("choices", "evaluations"):
        for path in (data / "live" / folder_of).glob(f"{lost}.*"):
            path.unlink()
    unjudged = means.with_columns(
        [
            pl.when(pl.col("delivery_day") == lost).then(None).otherwise(pl.col(c)).alias(c)
            for c in ("relative_error", "gain", "held_80", "outside", "interval")
        ]
    )
    ws.save_days(data, unjudged)
    site = content.collect(LiveStore(data), None, years.load())
    build.write_site(site, tmp_path / "lost" / "site")
    html = page_of(tmp_path / "lost" / "site")
    assert svg_of(html, "watch-error").count('class="line"') == 2
    row = words(html).split(f"{lost:%a} {lost.day} {lost:%b}")[1]
    assert " ".join(row.split()).startswith("No plan There was no run.")
    # The metrics step failed on the last evening: the page says it stops before.
    folder, _ = monitored_site(
        tmp_path / "failed",
        means.filter(pl.col("delivery_day") < FIRST + timedelta(days=11)),
        ss.Layout(days=12, evaluated=12),
    )
    assert "The last day paid, 31 December, has not been measured yet" in words(page_of(folder))
    # One single evening judged is a full point among the hollow ones.
    six = means.filter(pl.col("delivery_day") < FIRST + timedelta(days=6))
    folder, _ = monitored_site(tmp_path / "one", six, ss.Layout(days=6, evaluated=6))
    points = page_of(folder).split('id="watch-error"')[1].split("</figure>")[0]
    assert points.count('class="point"') == 1
    assert points.count('class="point hollow"') == 5


# T-315
# T-278
# T-279
def test_t315_a_year_of_days_is_small_and_keeps_the_rules_of_the_site(tmp_path: Path) -> None:
    normal = ws.limits_of_history()
    first = date(2026, 1, 1)
    means = ws.means_of(ws.history(365, first=first), normal)
    # The three plans: the page of a year holds them all.
    means = pl.concat([means.with_columns(subject=pl.lit(s)) for s in metrics.SUBJECTS])
    data = tmp_path / "data"
    live = LiveStore(data)
    ss.make_state(data, ss.Layout(first=first, days=1, evaluated=1))
    for day in ws.days_from(first, 365):
        live.save_choice(day, {"used": "official", "reason": "the official plan"})
    ws.save_days(data, means)
    assert MonitoringStore(data).read(MEANS, first, date.max).height == means.height
    site = content.collect(live, None, years.load())
    folder = tmp_path / "site"
    build.write_site(site, folder)
    size = (folder / "monitoring.html").stat().st_size
    assert size < build.INDEX_BUDGET, size
    html = page_of(folder)
    for link in ("https://www.omie.es/", "https://www.esios.ree.es/"):
        assert f'<a href="{link}">' in html
    assert "The battery is simulated" in html
    assert "Times are Madrid times" in html
    assert build.external_resources(html) == []
    # Every chart is drawn in the page itself, with a title, whatever the script does.
    for chart in ("watch-error", "watch-gain", "watch-band"):
        svg = svg_of(html, chart)
        assert 'class="line"' in svg
        assert re.search(r'role="img" aria-label="[^"]{10,}"', svg)
        assert svg.count('class="limit"') == (2 if chart == "watch-band" else 1)
    # Reached from every page.
    assert 'href="monitoring.html"' in (folder / "index.html").read_text()
    assert 'href="../monitoring.html"' in (folder / "days" / f"{first}.html").read_text()
