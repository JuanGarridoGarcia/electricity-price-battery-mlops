"""Step 4.2: the baseline decision strategies (D-063, D-064). T-195 the fixed rule's
table; T-196 the rule on every kind of day; T-197 the naive and the 7-day mean see no
future; T-198 how periods of earlier days are looked up, by hand; T-199 (synthetic part) no
strategy beats the ceiling; T-200 the lock of the test period; T-202 euros recomputed from
the stored plans. The real-data parts are in tests/network/test_real_strategies.py."""

import json
import statistics
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.battery import baselines
from electricity_battery.battery.optimiser import optimise
from electricity_battery.clean.calendar import OMIE_ES
from electricity_battery.clean.query import decision_time
from electricity_battery.features.build import features
from electricity_battery.ingest.timeutil import days
from tests.unit.feature_samples import code, coded_table
from tests.unit.test_features import AUTUMN_2025, AUTUMN_2026, SPRING

MADRID = "Europe/Madrid"
ZoneMadrid = ZoneInfo(MADRID)
QUARTERS = date(2025, 10, 1)


def periods(day: date) -> list[tuple[datetime, int]]:
    """UTC start and length in minutes of every market period of a Madrid day."""
    minutes = 15 if day >= QUARTERS else 60
    start = datetime(day.year, day.month, day.day, tzinfo=ZoneMadrid).astimezone(UTC)
    end_day = day + timedelta(days=1)
    end = datetime(end_day.year, end_day.month, end_day.day, tzinfo=ZoneMadrid).astimezone(UTC)
    out, t = [], start
    while t < end:
        out.append((t, minutes))
        t += timedelta(minutes=minutes)
    return out


def price_table(first: date, last: date, price: Callable[[date, int], float]) -> pl.DataFrame:
    """A clean table of OMIE prices only, `price(day, madrid_hour)` each, known at 13:00
    UTC of the day before (as OMIE publishes)."""
    rows = []
    for day in days(first, last):
        known = datetime(day.year, day.month, day.day, 13, tzinfo=UTC) - timedelta(days=1)
        for start, minutes in periods(day):
            hour = start.astimezone(ZoneMadrid).hour
            rows.append((day, start, minutes, float(price(day, hour)), known))
    frame = pl.DataFrame(
        rows,
        schema={
            "delivery_day": pl.Date(),
            "delivery_start": pl.Datetime("us", "UTC"),
            "resolution_min": pl.Int16(),
            "value": pl.Float64(),
            "known_at": pl.Datetime("us", "UTC"),
        },
        orient="row",
    )
    return frame.with_columns(series=pl.lit(OMIE_ES.name), revision=pl.lit(0, pl.Int16))


def june_cheap_at_14(day: date, hour: int) -> float:
    """Flat 50 EUR/MWh, except June: 0 at 14:00 and 150 at 21:00."""
    if day.month == 6 and hour == 14:
        return 0.0
    if day.month == 6 and hour == 21:
        return 150.0
    return 50.0


def wobbly(day: date, hour: int) -> float:
    """Prices that change with the day, the hour and the month."""
    return float(60 + 30 * np.sin((hour - 6) / 24 * 2 * np.pi) + 10 * np.cos(day.toordinal() / 3))


@pytest.fixture(scope="module")
def synthetic() -> pl.DataFrame:
    """December 2023 to April 2026: hourly days, then quarter-hours from 1 October 2025."""
    return price_table(date(2023, 12, 1), date(2026, 4, 5), wobbly)


# T-195
def test_t195_the_rule_year_is_the_december_to_november_year_before() -> None:
    validation = (date(2023, 12, 1), date(2024, 11, 30))
    for day in (date(2024, 12, 1), date(2025, 6, 15), date(2025, 11, 30)):
        assert baselines.rule_year(day) == validation
    for day in (date(2025, 12, 1), date(2026, 11, 30)):
        assert baselines.rule_year(day) == (date(2024, 12, 1), date(2025, 11, 30))


# T-195
def test_t195_a_cheap_june_afternoon_is_bought_and_its_evening_sold() -> None:
    table = price_table(date(2023, 12, 1), date(2025, 6, 30), june_cheap_at_14)
    actual = baselines.actual_prices(table, date(2025, 3, 10), date(2025, 6, 10)).filter(
        pl.col("delivery_day").is_in([date(2025, 3, 10), date(2025, 6, 10)])
    )
    rule = baselines.fixed_rule_prices(table, actual, "official")
    for day in (date(2025, 3, 10), date(2025, 6, 10)):
        part = rule.filter(pl.col("delivery_day") == day)
        plan = optimise(part["price"].to_numpy(), 1.0)
        if day.month == 3:  # a flat month: nothing to earn
            assert plan.delivered_mwh == pytest.approx(0.0, abs=1e-6)
        else:
            assert plan.charge[14] == pytest.approx(1.0)
            assert plan.discharge[21] == pytest.approx(1.0)
            # it sells only at 21:00; the losses of that 1 MWh are bought at 50 elsewhere
            assert plan.discharge.sum() == pytest.approx(plan.discharge[21])


# T-195
def test_t195_no_price_of_its_own_year_or_known_later_reaches_the_rule(
    synthetic: pl.DataFrame,
) -> None:
    actual = baselines.actual_prices(synthetic, date(2025, 1, 6), date(2025, 1, 8))
    before = baselines.fixed_rule_prices(synthetic, actual, "official")
    own_year = pl.col("delivery_day") >= date(2024, 12, 1)
    poisoned = synthetic.with_columns(
        value=pl.when(own_year).then(pl.col("value") * 7 + 500).otherwise(pl.col("value"))
    )
    # A revision of a reference-year price published after the year began is not used.
    late = (
        synthetic.filter(pl.col("delivery_day") == date(2024, 7, 3))
        .with_columns(
            value=pl.lit(9999.0),
            known_at=pl.lit(datetime(2024, 12, 5, tzinfo=UTC)),
            revision=pl.lit(1, pl.Int16),
        )
        .select(synthetic.columns)
    )
    after = baselines.fixed_rule_prices(pl.concat([poisoned, late]), actual, "official")
    # equal up to the order of the sums inside the means
    assert np.allclose(before["price"].to_numpy(), after["price"].to_numpy(), rtol=0, atol=1e-9)
    assert decision_time(date(2024, 11, 30), "official") < datetime(2024, 12, 5, tzinfo=UTC)


# T-195
def test_t195_a_month_and_hour_without_prices_is_refused(synthetic: pl.DataFrame) -> None:
    local = pl.col("delivery_start").dt.convert_time_zone(MADRID)
    holed = synthetic.filter(~((local.dt.month() == 4) & (local.dt.hour() == 5)))
    actual = baselines.actual_prices(synthetic, date(2025, 1, 6), date(2025, 1, 6))
    with pytest.raises(baselines.BaselineError, match="1 of the 288 cells are empty"):
        baselines.fixed_rule_prices(holed, actual, "official")


# T-196
@pytest.mark.parametrize(
    ("day", "count"),
    [
        (date(2025, 3, 30), 23),  # spring clock change, hourly
        (date(2025, 9, 30), 24),  # the last hourly day
        (date(2025, 10, 1), 96),  # the first quarter-hour day, an hourly table
        (date(2025, 10, 26), 100),  # autumn clock change in quarter-hours
        (date(2026, 3, 29), 92),  # spring clock change in quarter-hours, a mixed table
    ],
)
def test_t196_the_rule_plans_every_kind_of_day(
    synthetic: pl.DataFrame, day: date, count: int
) -> None:
    actual = baselines.actual_prices(synthetic, day, day)
    assert actual.height == count
    rule = baselines.fixed_rule_prices(synthetic, actual, "official")
    assert rule.height == count
    assert rule["price"].null_count() == 0
    assert rule["delivery_start"].to_list() == actual["delivery_start"].to_list()
    # The hour's table price goes to each of its quarters.
    local = rule.with_columns(hour=pl.col("delivery_start").dt.convert_time_zone(MADRID).dt.hour())
    assert local.group_by("hour").agg(pl.col("price").n_unique())["price"].max() == 1
    dt = actual["resolution_min"][0] / 60
    plan = optimise(rule["price"].to_numpy(), dt)
    assert plan.stored[-1] == pytest.approx(0.0, abs=1e-6)


def recent(table: pl.DataFrame, day: date, lags: int) -> pl.DataFrame:
    actual = baselines.actual_prices(table, day, day)
    return baselines.recent_mean_prices(table, actual, "official", lags)


# T-197
@pytest.mark.parametrize("window", [SPRING, AUTUMN_2025], ids=["spring_2026", "autumn_2025"])
def test_t197_the_naive_is_the_feature_tables_price_lag1(window: tuple[date, date]) -> None:
    table = coded_table(*window)
    first, last = window[0] + timedelta(days=7), window[1] - timedelta(days=1)
    feats = features(table, first, last, ("official",)).select("delivery_start", "price_lag1")
    actual = baselines.actual_prices(table, first + timedelta(days=1), last + timedelta(days=1))
    naive = baselines.recent_mean_prices(table, actual, "official", 1)
    joined = naive.join(feats, on="delivery_start", how="left")
    assert joined.height == actual.height
    assert (joined["price"] - joined["price_lag1"]).abs().max() == pytest.approx(0.0)


# T-197
@pytest.mark.parametrize("lags", [1, 7])
def test_t197_the_future_and_late_versions_change_nothing(lags: int) -> None:
    table = coded_table(*SPRING)
    day = date(2026, 3, 25)
    before = recent(table, day, lags)
    future = pl.col("delivery_day") >= day
    poisoned = table.with_columns(
        value=pl.when(future).then(pl.col("value") + 777.0).otherwise(pl.col("value"))
    )
    # A version of the decision day's prices published after 11:00 of the decision day.
    late = (
        table.filter(pl.col("delivery_day") == day - timedelta(days=1))
        .with_columns(
            value=pl.lit(-999.0),
            known_at=pl.lit(datetime(2026, 3, 24, 11, 30, tzinfo=UTC)),
            revision=pl.col("revision") + 1,
        )
        .select(table.columns)
    )
    after = baselines.recent_mean_prices(
        pl.concat([poisoned, late]), baselines.actual_prices(table, day, day), "official", lags
    )
    assert before["price"].to_list() == after["price"].to_list()


def at(frame: pl.DataFrame, day: date, hour: int, minute: int = 0) -> float:
    start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneMadrid)
    found = frame.filter(pl.col("delivery_start") == start.astimezone(UTC))
    return float(found["price"][0])


# T-198
def test_t198_periods_of_earlier_days_by_hand() -> None:
    first = SPRING[0]
    spring = coded_table(*SPRING)
    short = date(2026, 3, 29)
    # The day after the spring change: 02:00 does not exist on the short day, 01:00 stands in.
    after = date(2026, 3, 30)
    assert at(recent(spring, after, 1), after, 2, 15) == code(first, short, 1, 1)
    # The 7-day mean of an ordinary period: the codes of the 7 days before, averaged.
    day = date(2026, 3, 20)
    expected = statistics.fmean(code(first, day - timedelta(days=k), 18, 2) for k in range(1, 8))
    assert at(recent(spring, day, 7), day, 18, 30) == pytest.approx(expected)
    # The day after the autumn change: the two 02:15 are averaged (the second is +0.5).
    autumn_first = AUTUMN_2026[0]
    autumn = coded_table(*AUTUMN_2026)
    long, next_day = date(2026, 10, 25), date(2026, 10, 26)
    assert at(recent(autumn, next_day, 1), next_day, 2, 15) == pytest.approx(
        code(autumn_first, long, 2, 1) + 0.25
    )
    # The first quarter-hour day takes the hour of the last hourly day for its four quarters.
    hourly = coded_table(*AUTUMN_2025)
    first_quarter = date(2025, 10, 1)
    for minute in (0, 15, 30, 45):
        assert at(recent(hourly, first_quarter, 1), first_quarter, 10, minute) == code(
            AUTUMN_2025[0], date(2025, 9, 30), 10, 0
        )


def small_run(table: pl.DataFrame) -> baselines.BaselineRun:
    return baselines.run_baselines(table, date(2025, 9, 25), date(2025, 10, 5))


# T-199
def test_t199_no_strategy_earns_more_than_the_ceiling_on_any_day(synthetic: pl.DataFrame) -> None:
    run = small_run(synthetic)
    assert run.days["strategy"].unique().sort().to_list() == sorted(baselines.STRATEGIES)
    assert (run.days["euros"] <= run.days["max_euros"] + 1e-6).all()
    best = run.days.filter(pl.col("strategy") == "perfect_foresight")
    assert (best["euros"] - best["max_euros"]).abs().to_numpy().max() < 1e-9
    assert run.summary["strategy"].to_list() == list(baselines.STRATEGIES)
    assert run.period == "custom"


# T-200
def test_t200_the_test_period_is_locked_and_the_diagnostic_marked(
    synthetic: pl.DataFrame,
) -> None:
    with pytest.raises(LockedPeriodError, match="D-039"):
        baselines.run_baselines(synthetic, date(2025, 11, 28), date(2025, 12, 2))
    run = baselines.run_baselines(synthetic, date(2026, 1, 10), date(2026, 1, 11), final=True)
    assert run.days.height == 2 * len(baselines.STRATEGIES)
    assert baselines.period_use(date(2020, 1, 1), date(2024, 11, 30)) == (
        "diagnostic",
        "diagnostic only, never to choose",
    )
    assert baselines.period_use(date(2024, 12, 1), date(2025, 11, 30))[0] == "validation"


# T-200
def test_t200_the_command_refuses_the_test_period(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "read_clean", lambda store: type("C", (), {"table": None})())
    assert cli.main(["baselines", "--period", "test"]) == 1
    assert "D-039" in capsys.readouterr().err


# T-202
def test_t202_stored_plans_give_back_the_euros(synthetic: pl.DataFrame, tmp_path: Path) -> None:
    run = small_run(synthetic)
    folder = baselines.save(run, tmp_path, "official", "data-test")
    plans = pl.read_parquet(folder / "plans.parquet")
    again = baselines.resettle(plans)
    joined = run.days.join(again, on=["strategy", "delivery_day"], suffix="_again")
    assert joined.height == run.days.height
    assert (joined["euros"] - joined["euros_again"]).abs().to_numpy().max() < 0.005
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["period"] == "custom"
    assert [s["strategy"] for s in summary["strategies"]] == list(baselines.STRATEGIES)
