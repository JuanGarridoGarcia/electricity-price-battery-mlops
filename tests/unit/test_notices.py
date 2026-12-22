"""T-306, T-307, T-309, T-311, T-312 and the made-up half of T-308: when the monitoring warns
that the model or its margin is off (step 6.2, D-089 and D-090). The evening run with a
warning in it (T-310, T-316) is in `test_daily.py`; the real history in `tests/network`."""

import itertools
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from electricity_battery.backtest import calibrate, probabilistic
from electricity_battery.live import alerts
from electricity_battery.monitoring import limits, metrics, notices
from electricity_battery.monitoring.store import DRIFT, MEANS, MonitoringStore
from tests.unit import watch_samples as ws
from tests.unit.live_samples import FakeIssues

DAY = ws.DAY
type Row = Callable[[date, bool | None], dict[str, Any]]


def of_model(day: date, outside: bool | None) -> dict[str, Any]:
    return ws.verdict(day, outside)


def of_margin(day: date, outside: bool | None) -> dict[str, Any]:
    return ws.verdict(day, False, None if outside is None else "narrow" if outside else "ok")


def state_of(key: str, row: Row, marks: str) -> notices.State:
    """The warning after days marked o (outside), . (inside) or ? (cannot be judged)."""
    meaning = {"o": True, ".": False, "?": None}
    rows = [row(DAY + timedelta(days=k), meaning[m]) for k, m in enumerate(marks)]
    found = {s.key: s for s in notices.states(ws.table_of(rows))}
    other = ({notices.MODEL, notices.MARGIN} - {key}).pop()
    assert not found[other].active
    return found[key]


# ---------------------------------------------------------------- T-306


# T-306
@pytest.mark.parametrize(("key", "row"), [(notices.MODEL, of_model), (notices.MARGIN, of_margin)])
def test_t306_three_judged_days_in_a_row_and_no_fewer(key: str, row: Row) -> None:
    for marks, active, since in (
        ("", False, None),
        ("....", False, None),
        ("..o", False, 2),
        ("..oo", False, 2),
        ("..ooo", True, 2),
        ("..oooo", True, 2),
        ("oo.oo", False, 3),  # two, a day inside, two more: never three in a row
        ("ooo.", False, None),  # the first day back inside ends it
        ("ooo.oo", False, 4),
        ("oo?", False, 0),  # a day that cannot be judged does not add...
        ("oo?o", True, 0),  # ...nor does it break the row...
        ("ooo???", True, 0),  # ...nor end the warning
        ("ooo?.", False, None),
        ("???", False, None),
    ):
        found = state_of(key, row, marks)
        assert found.active is active, marks
        assert found.since == (None if since is None else DAY + timedelta(days=since)), marks
        assert found.judged == len(marks) - marks.count("?"), marks


# T-306
def test_t306_the_same_days_give_the_same_warning_in_any_order_and_from_step_6_1() -> None:
    rows = [of_model(DAY + timedelta(days=k), k >= 2) for k in range(6)]
    assert notices.states(ws.table_of(rows)) == notices.states(ws.table_of(rows[::-1]))
    # The other window and the other plans do not count.
    others = [r | {"window": 28} for r in rows] + [r | {"subject": "fallback"} for r in rows]
    assert not any(s.judged for s in notices.states(ws.table_of(others)))
    # The days saved in step 6.1 have no judgement of the margin.
    old = ws.table_of(rows).drop("interval", "held_80_low", "held_80_high")
    model, margin = notices.states(old)
    assert model.active
    assert margin.judged == 0


# ---------------------------------------------------------------- T-307


def with_a_fault(**fault: float) -> pl.DataFrame:
    """Sixty made-up days: the last twenty with the fault."""
    healthy = ws.history(60, seed=3)
    broken = ws.history(60, seed=3, **fault)  # type: ignore[arg-type]
    since = pl.col("delivery_day") >= DAY + timedelta(days=40)
    return pl.concat([healthy.filter(~since), broken.filter(since)])


# T-307
def test_t307_each_fault_raises_its_warning_and_no_other(tmp_path: Path) -> None:
    normal = ws.limits_of_history()

    def warned(name: str, daily: pl.DataFrame, unusual: tuple[str, ...] = ()) -> dict[str, str]:
        ws.save_days(tmp_path / name, ws.means_of(daily, normal), unusual)
        return notices.active(tmp_path / name)[0]

    assert warned("healthy", with_a_fault()) == {}
    bad = warned("bad forecast", with_a_fault(ratio=1.6, gain=-30.0))
    assert set(bad) == {notices.MODEL}
    assert "unlike any week seen before: none" in bad[notices.MODEL]
    halved = warned("half the margin", with_a_fault(held=0.40))
    assert set(halved) == {notices.MARGIN}
    assert "too narrow" in halved[notices.MARGIN]
    doubled = warned("twice the margin", with_a_fault(held=1.4))
    assert set(doubled) == {notices.MARGIN}
    assert "too wide" in doubled[notices.MARGIN]
    # Without an official plan nothing is judged: that has its own issue (plan-official).
    late = pl.col("delivery_day") >= DAY + timedelta(days=40)
    gone = with_a_fault().filter(~(late & (pl.col("strategy") == "official")))
    assert warned("no official plan", gone) == {}
    # Solar power at zero warns of nothing alone, and is named if the model fails too.
    assert warned("solar", with_a_fault(), ("solar_fc",)) == {}
    both = warned("solar and model", with_a_fault(ratio=1.6, gain=-30.0), ("solar_fc",))
    assert "unlike any week seen before: solar_fc" in both[notices.MODEL]


# ---------------------------------------------------------------- T-308


def episodes(means: pl.DataFrame) -> dict[str, int]:
    """How many times each warning starts."""
    found = {}
    for key, days in notices.verdicts(means).items():
        active = [False] + [s.active for s in notices.replay(key, days)]
        found[key] = sum(b and not a for a, b in itertools.pairwise(active))
    return found


# T-308 (made-up history; the real one is in tests/network/test_real_monitoring.py)
def test_t308_few_warnings_when_healthy_and_soon_when_broken() -> None:
    # As measured on the real history: two years judged with the limits taken from them. One
    # made-up history says little (3 to 7 warnings), so the median of five is taken.
    started = []
    for seed in range(1, 6):
        healthy = ws.history(730, seed=seed)
        normal = limits.limits_of(healthy, "official", ws.SPEC)
        started.append(episodes(ws.means_of(healthy, normal)))
    assert np.median([s[notices.MODEL] for s in started]) <= 6
    assert np.median([s[notices.MARGIN] for s in started]) <= 5
    for key, broken, limit in (
        (notices.MODEL, ws.history(730, seed=5, ratio=0.95, gain=-6.0), 10),
        (notices.MARGIN, ws.history(730, seed=5, held=0.39), 12),
    ):
        waits = []
        for start in range(30, 690, 60):
            cut = DAY + timedelta(days=start)
            day = pl.col("delivery_day")
            near = day.is_between(cut - timedelta(days=30), cut + timedelta(days=30))
            daily = pl.concat(
                [healthy.filter(near, day < cut), broken.filter(near, day >= cut)]
            ).sort("delivery_day")
            days = notices.verdicts(ws.means_of(daily, normal))[key]
            seen = (
                (row["delivery_day"] - cut).days + 1
                for (row, _), state in zip(days, notices.replay(key, days), strict=True)
                if state.active and row["delivery_day"] >= cut
            )
            waits.append(next(seen, 31))
        assert np.median(waits) <= limit, (key, waits)


# ---------------------------------------------------------------- T-309


# T-309
# T-248
def test_t309_one_mail_when_it_starts_and_one_when_it_ends(tmp_path: Path) -> None:
    issues = FakeIssues()
    marks = "oooooo.."
    mails = []
    for k, mark in enumerate(marks):
        day = DAY + timedelta(days=k)
        ws.save_days(tmp_path, ws.table_of([of_model(day, mark == "o")]))
        for _ in range(2):  # a second run of the same evening writes nothing more
            warnings, judged = notices.active(tmp_path)
            done = alerts.sync(issues, {}, judged, f"evening {k}", warnings)
            mails.append(len(done.opened) + len(done.commented) + len(done.closed))
            # The morning run judges nothing: it touches neither the issue nor the mail.
            assert alerts.sync(issues, {}, {"plan-official"}, "morning").commented == []
    assert mails == [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0]
    assert len(issues.issues) == 1
    issue = issues.issues[1]
    assert issue["title"] == f"{alerts.PREFIX}{notices.MODEL}"
    assert issue["state"] == "closed"
    assert issue["comments"] == ["Fixed: the check passed in evening 6"]


# T-248
# T-309
def test_t309_a_problem_of_the_flow_is_still_commented_beside_a_warning() -> None:
    issues = FakeIssues()
    for k in range(3):
        alerts.sync(issues, {"step-data": "no data"}, {"step-data"}, f"run {k}", {"off": "text"})
    by_title = {str(i["title"]): i for i in issues.issues.values()}
    assert len(by_title[f"{alerts.PREFIX}step-data"]["comments"]) == 2  # type: ignore[arg-type]
    assert by_title[f"{alerts.PREFIX}off"]["comments"] == []


# ---------------------------------------------------------------- T-311


# T-311
def test_t311_the_text_says_what_how_much_since_when_and_where(tmp_path: Path) -> None:
    rows = [ws.verdict(DAY + timedelta(days=k), k >= 1, "narrow") for k in range(5)]
    ws.save_days(tmp_path, ws.table_of(rows), ("wind_fc", "solar_fc"))
    issues = FakeIssues()
    warnings, judged = notices.active(tmp_path)
    alerts.sync(issues, {}, judged, "https://example.invalid/runs/7", warnings)
    bodies = {str(i["title"]).removeprefix(alerts.PREFIX): str(i["body"])
              for i in issues.issues.values()}  # fmt: skip
    model, margin = bodies[notices.MODEL], bodies[notices.MARGIN]
    assert "95.0% (normal: up to 87.3%) <- outside" in model
    assert "+1.50 (normal: -3.25 or more)." in model  # this one is inside, and not marked
    assert "since the delivery day 2026-12-17, 4 judged days in a row" in model
    assert "too narrow" in margin
    assert "41.0% of the time (normal: 56.1% to 95.4%)" in margin
    assert "since the delivery day 2026-12-16, 5 judged days in a row" in margin
    for body in (model, margin):
        assert "solar_fc, wind_fc" in body
        assert notices.PAGE in body
        assert "https://example.invalid/runs/7" in body
        assert "plan does not change" in body
        # The name of an input, never a number of it (T-253).
        for number in ("12345", "98765", "87654"):
            assert number not in body
    # A credential would be cut, line by line, and the lines stay.
    dirty = alerts.clean_lines("first\ntoken=abc123 second\nthird")
    assert dirty.splitlines() == ["first", "token=*** second", "third"]


# ---------------------------------------------------------------- T-312


# T-312
def test_t312_the_history_is_calibrated_with_the_days_before_and_no_other() -> None:
    first = date(2025, 1, 1)
    days = ws.days_from(first, 60)
    rng = np.random.default_rng(5)
    starts = pl.datetime_range(
        pl.datetime(2025, 1, 1, time_zone="UTC"),
        pl.datetime(2025, 3, 1, 23, time_zone="UTC"),
        "1h",
        eager=True,
    )
    price = rng.normal(60, 20, len(starts))
    actual = pl.DataFrame({"delivery_start": starts, "price": price})
    middle = price + rng.normal(0, 10, len(starts))
    forecast = pl.DataFrame(
        {
            "delivery_day": [d for d in days for _ in range(24)],
            "delivery_start": starts,
            "resolution_min": 60,
            "prediction": middle,
            # Levels far too close together: the calibration has to open them.
            **{c: middle + 4 * (q - 0.5) for c, q in
               zip(probabilistic.COLUMNS, probabilistic.QUANTILES, strict=True)},
        }
    )  # fmt: skip
    found = limits.calibrated_history(forecast, actual, 182)
    assert found["delivery_start"].to_list() == starts.to_list()
    day = days[45]
    # The same as calibrating that day by hand, as the daily flow does each morning.
    past = forecast.join(actual.rename({"price": "known_price"}), on="delivery_start").filter(
        pl.col("delivery_day") < day
    )
    by_hand, _ = calibrate.calibrate_day(
        day, forecast.filter(pl.col("delivery_day") == day), past, 182
    )
    ours = found.filter(pl.col("delivery_day") == day)
    for c in probabilistic.COLUMNS:
        assert ours[c].to_list() == pytest.approx(by_hand[c].to_list(), abs=1e-9)
    # Prices from that day on change nothing of it.
    moved = actual.with_columns(
        price=pl.when(pl.col("delivery_start") >= ours["delivery_start"].min())
        .then(9999.0)
        .otherwise(pl.col("price"))
    )
    again = limits.calibrated_history(forecast, moved, 182).filter(pl.col("delivery_day") == day)
    assert again.equals(ours)

    def held(rows: pl.DataFrame) -> float:
        late = rows.join(actual, on="delivery_start").filter(pl.col("delivery_day") >= days[30])
        return float(late.select(pl.col("price").is_between("q10", "q90").mean()).item())

    assert held(forecast) < 0.3
    assert held(found) == pytest.approx(0.80, abs=0.05)


# T-312
def test_t312_limits_saved_without_the_margin_are_made_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    history = ws.history(400, seed=1, origin="backtest", first=date(2024, 12, 1))
    monkeypatch.setattr(limits, "reference", lambda *args: history)
    old = limits.limits_of(history, "official", ws.SPEC)
    for of_size in old["windows"].values():
        del of_size["held_80"]  # as step 6.1 saved them on 22 December 2026
    store = MonitoringStore(tmp_path)
    store.save_reference("official", history, old)
    found, why = limits.ensure(tmp_path, pl.DataFrame(), "official", ws.SPEC)
    assert why == ""
    assert found is not None
    saved = store.limits("official")
    assert saved == json.loads(json.dumps(found))
    for of_size in found["windows"].values():
        low, high = of_size["held_80"]
        assert 0 < low < high <= 1


# T-312
def test_t312_the_margin_is_judged_with_enough_days_of_its_own() -> None:
    normal = ws.limits_of_history()
    daily = ws.history(7, held=0.4)
    last = DAY + timedelta(days=6)
    assert metrics.judge(metrics.window(daily, "official", last, 7), normal)["interval"] == "narrow"
    ours = pl.col("strategy") == "official"
    without = daily.with_columns(
        held_80=pl.when(ours & (pl.col("delivery_day") < DAY + timedelta(days=2)))
        .then(None)
        .otherwise(pl.col("held_80"))
    )
    found = metrics.judge(metrics.window(without, "official", last, 7), normal)
    assert found["interval"] is None  # 5 of 7 days with a margin
    assert found["outside"] is not None  # the model is judged all the same


# T-312
def test_t312_days_of_step_6_1_and_of_now_are_read_together(tmp_path: Path) -> None:
    store = MonitoringStore(tmp_path)
    old = ws.table_of([of_model(DAY, False)]).drop("interval", "held_80_low", "held_80_high")
    store.save(MEANS, DAY, old)
    store.save(MEANS, DAY + timedelta(days=1), ws.table_of([of_model(DAY, False)]))
    found = store.read(MEANS, DAY, DAY + timedelta(days=1))
    assert found["interval"].to_list() == [None, "ok"]
    assert not store.has(DRIFT, DAY)
