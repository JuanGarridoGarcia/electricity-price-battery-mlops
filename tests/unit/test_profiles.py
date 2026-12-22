"""T-326 on made-up days: the candidates to the quarter-hour profile (step 6.3, D-096). The
measured figures are checked on the real validation run in `tests/network`."""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest import compare as compare_runs
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.clean.table import CleanData
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import profiles
from electricity_battery.monitoring.profiles import SHAPES, compare, offsets
from tests.unit.backtest_samples import periods
from tests.unit.test_strategies import price_table, wobbly

LIVE = date(2026, 12, 23)  # the first live day with an official forecast
BY_NAME = {s.name: s for s in SHAPES}


def quarter_prices(
    first: date, last: date, tilt: Callable[[date], float], level: float = 60.0
) -> pl.DataFrame:
    """Prices whose four quarters sit -1.5, -0.5, 0.5 and 1.5 times `tilt(day)` from the mean
    of their hour; the hour itself follows a daily wave a battery can use."""
    rows = []
    for k in range((last - first).days + 1):
        day = first + timedelta(days=k)
        for start in periods(day):
            local: datetime = start.astimezone(MADRID)
            hour = level + (30.0 if local.hour in (8, 9, 20, 21) else -20.0 * (local.hour < 6))
            rows.append((day, start, 15, hour + (local.minute // 15 - 1.5) * tilt(day)))
    return pl.DataFrame(
        rows,
        schema={
            "delivery_day": pl.Date,
            "delivery_start": pl.Datetime("us", "UTC"),
            "resolution_min": pl.Int16,
            "price": pl.Float64,
        },
        orient="row",
    )


# T-326
def test_t326_the_three_candidates_are_the_ones_written_in_d_096() -> None:
    day = date(2027, 12, 20)
    found = {s.name: (*s.window(day), s.half_life) for s in SHAPES}
    assert found == {
        "daily": (date(2027, 10, 25), date(2027, 12, 19), None),
        "recent": (date(2027, 10, 25), date(2027, 12, 19), 7.0),
        "year_before": (date(2026, 12, 7), date(2027, 1, 3), None),
    }
    for name, days in (("daily", 56), ("recent", 56), ("year_before", 28)):
        first, last = BY_NAME[name].window(day)
        assert (last - first).days + 1 == days
    with pytest.raises(ValueError, match="only use days before"):
        profiles.Shape("cheat", 0, 56)


# T-326
def test_t326_the_offsets_worked_out_by_hand() -> None:
    day = date(2027, 3, 1)
    # The tilt was 2 until 8 days before and 6 in the last 7 days.
    recent_from = day - timedelta(days=7)
    past = profiles.deviations(
        quarter_prices(
            date(2027, 1, 4), date(2027, 2, 28), lambda d: 6.0 if d >= recent_from else 2
        )
    )
    weights = {"daily": [1.0] * 56, "recent": [0.5 ** (age / 7) for age in range(1, 57)]}
    for name, w in weights.items():
        tilt = (6 * sum(w[:7]) + 2 * sum(w[7:])) / sum(w)
        found = offsets(past, BY_NAME[name], day)
        assert found is not None
        assert found.height == 96
        at_18 = found.filter(pl.col("hour") == 18).sort("minute")["offset"].to_list()
        assert at_18 == pytest.approx([-1.5 * tilt, -0.5 * tilt, 0.5 * tilt, 1.5 * tilt])
    # Fewer than 14 quarter-hour days: no profile, as in D-044.
    few = past.filter(pl.col("delivery_day") >= day - timedelta(days=13))
    assert offsets(few, BY_NAME["daily"], day) is None
    assert offsets(past, BY_NAME["year_before"], day) is None


# T-326
def test_t326_only_prices_known_at_the_hour_of_the_decision_count() -> None:
    first, last = LIVE + timedelta(days=30), LIVE + timedelta(days=33)
    past = quarter_prices(LIVE - timedelta(days=400), last, lambda d: 2.0 + d.day % 5)
    forecast = quarter_prices(first, last, lambda d: 0.0)
    for shape in SHAPES:
        plan, with_profile = profiles.reshaped(forecast, past, shape)
        assert with_profile == 4, shape.name
        for day in (first, first + timedelta(days=2)):
            # Everything from the delivery day on is replaced by nonsense: nothing changes.
            later = pl.col("delivery_day") >= day
            spoiled = past.with_columns(
                price=pl.when(later)
                .then(pl.col("price") * (pl.col("delivery_start").dt.minute() - 20.0))
                .otherwise(pl.col("price"))
            )
            assert not spoiled.equals(past)
            again, _ = profiles.reshaped(forecast, spoiled, shape)
            keep = pl.col("delivery_day") <= day
            assert again.filter(keep).equals(plan.filter(keep)), (shape.name, day)
        # The hours stay the champion's: a shape only moves the quarters inside them.
        hourly = pl.col("price").mean().over(pl.col("delivery_start").dt.truncate("1h"))
        gap = plan.select(hourly)["price"] - forecast.select(hourly)["price"]
        assert gap.abs().max() < 1e-9  # type: ignore[operator]


# T-326
def test_t326_under_a_year_nothing_is_chosen_and_the_test_year_is_refused() -> None:
    first = LIVE
    prices = quarter_prices(first - timedelta(days=400), first + timedelta(days=364), lambda d: 8)
    champion = quarter_prices(first, first + timedelta(days=364), lambda d: 0.0)  # no shape
    for days, chosen in ((364, False), (365, True)):
        part = champion.filter(pl.col("delivery_day") < first + timedelta(days=days))
        found = compare(part, prices)
        assert found.days == days
        gains = {p.first: p.mean for p, _ in found.rows}
        assert gains["no_profile"] == pytest.approx(0.0, abs=1e-6)
        assert all(gains[s.name] > 0 for s in SHAPES)
        assert ("not a year yet, so nothing is chosen" in found.verdict) is not chosen
        assert ("D-068" in found.verdict) is chosen
    test_year = quarter_prices(date(2026, 11, 28), date(2026, 12, 3), lambda d: 1.0)
    with pytest.raises(LockedPeriodError):
        compare(test_year, prices)
    with pytest.raises(profiles.ProfileError, match="no quarter-hour day"):
        compare(champion, prices.filter(pl.col("delivery_day") < first))


# T-326
def test_t326_only_the_forecasts_the_flow_made_itself_are_compared(tmp_path: Path) -> None:
    live = LiveStore(tmp_path)
    with pytest.raises(profiles.ProfileError, match="no live forecast"):
        profiles.live_forecasts(live)
    rows = quarter_prices(LIVE, LIVE, lambda d: 1.0).rename({"price": "prediction"})
    live.save_forecast("official", date(2026, 11, 30), rows, {"seeded_from": "a_backtest"})
    live.save_forecast("official", LIVE, rows, {"model_version": "3"})
    assert profiles.live_forecasts(live)["delivery_day"].unique().to_list() == [LIVE]
    text = profiles.report(
        compare(
            profiles.live_forecasts(live),
            quarter_prices(LIVE - timedelta(days=60), LIVE, lambda d: 1.0),
        )
    )
    assert "year_before  not measurable" in text
    assert "1 of 365 days: not a year yet" in text


# T-326
def test_t326_the_command_compares_the_live_days_or_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for args, day, said in (
        (["profiles", "--live"], LIVE, "2026-12-23 to 2026-12-23, 1 quarter-hour days"),
        (["profiles"], date(2025, 11, 3), "2025-11-03 to 2025-11-03, 1 quarter-hour days"),
    ):
        table = price_table(day - timedelta(days=400), day, wobbly)
        monkeypatch.setattr(cli, "read_clean", lambda store, t=table: CleanData(t, "data-test"))
        rows = quarter_prices(day, day, lambda d: 1.0).rename({"price": "prediction"})
        if "--live" in args:
            assert cli.main(args) == 1  # no live forecast yet
            assert "no live forecast" in capsys.readouterr().err
            LiveStore(tmp_path).save_forecast("official", day, rows, {"model_version": "3"})
        rows.write_parquet(tmp_path / "predictions.parquet")
        monkeypatch.setattr(compare_runs, "latest_run", lambda *a: tmp_path)
        assert cli.main(args) == 0
        out = capsys.readouterr().out
        assert said in out
        assert "nothing is chosen (D-096)" in out


# T-326
def test_t326_nothing_that_plans_or_trains_reads_the_candidates() -> None:
    source = Path(profiles.__file__).parents[1]
    readers = {
        p.relative_to(source).as_posix()
        for p in source.rglob("*.py")
        if "monitoring import profiles" in p.read_text(encoding="utf-8")
        or "monitoring.profiles" in p.read_text(encoding="utf-8")
    }
    assert readers == {"cli.py"}
