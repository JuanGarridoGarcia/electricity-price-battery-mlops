"""Step 2.4: the feature table (D-035, D-036). Every feature is read from the clean table
as known at the plan's hour (D-031, D-032): these tests try to catch any way the future
could slip into a row (T-73, T-81), check each feature by hand on made-up prices that say
where they come from (T-75 to T-79, T-82, T-83), and check that the backtest and the daily
run compute the same thing (T-74, T-86)."""

import random
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from electricity_battery import cli
from electricity_battery.clean.calendar import ESIOS_PRICE, OMIE_ES, OMIE_PT
from electricity_battery.clean.query import PLANS, as_of, as_of_many, decision_time
from electricity_battery.clean.table import VERSION_KEY, build_table, read_clean
from electricity_battery.features import build, store
from electricity_battery.features.build import IBERIAN_EXCEPTION, features
from electricity_battery.features.catalogue import (
    BASE_GROUPS,
    CONTROLS,
    FEATURES,
    GROUPS,
    KEYS,
    columns,
)
from electricity_battery.features.holidays_es import WEIGHTS, holiday, holiday_frame
from electricity_battery.features.labels import TARGET, labels, with_labels
from electricity_battery.ingest.timeutil import days
from electricity_battery.quality.views import DEMAND, PRICE, SOLAR, WIND, Data
from tests.unit.feature_samples import (
    ESIOS_APART,
    code,
    coded_data,
    coded_table,
    forecast,
)
from tests.unit.test_quality_validate import offline, store_with

MADRID = ZoneInfo("Europe/Madrid")
UTC_TIME = pl.Datetime("us", "UTC")
OFFICIAL_ONLY = [f.name for f in FEATURES if f.plans == ("official",)]

# Made-up history around the cases the tests need (never real data, T-14).
SPRING = (date(2026, 3, 8), date(2026, 4, 8))  # 29 Mar: 92 quarter-hours; Easter 2-3 Apr
AUTUMN_2025 = (date(2025, 9, 15), date(2025, 10, 29))  # 1 Oct: quarter-hours; 26 Oct: 100
SPRING_2025 = (date(2025, 3, 24), date(2025, 4, 1))  # hourly days; 30 Mar: 23 hours
AUTUMN_2026 = (date(2026, 10, 18), date(2026, 10, 27))  # 25 Oct: 100 quarter-hours


@pytest.fixture(scope="module")
def spring() -> pl.DataFrame:
    return coded_table(*SPRING)


@pytest.fixture(scope="module")
def autumn_2025() -> pl.DataFrame:
    return coded_table(*AUTUMN_2025)


def row(
    frame: pl.DataFrame, delivery_day: date, hour: int, minute: int = 0, plan: str = "official"
) -> dict[str, object]:
    """The row of the period starting at Madrid `hour:minute` of `delivery_day` (the first
    one, if the hour happens twice)."""
    start = datetime(
        delivery_day.year, delivery_day.month, delivery_day.day, hour, minute, tzinfo=MADRID
    )
    found = frame.filter(
        (pl.col("plan") == plan)
        & (pl.col("delivery_day") == delivery_day)
        & (pl.col("delivery_start") == pl.lit(start).dt.convert_time_zone("UTC"))
    )
    assert found.height == 1, (delivery_day, hour, minute, plan)
    return found.row(0, named=True)


def rows_of(frame: pl.DataFrame, delivery_day: date, plan: str = "official") -> pl.DataFrame:
    return frame.filter((pl.col("plan") == plan) & (pl.col("delivery_day") == delivery_day))


def one_day(
    table: pl.DataFrame, delivery_day: date, plans: tuple[str, ...] = ("official",)
) -> pl.DataFrame:
    """The feature table of the decision day before `delivery_day`."""
    decision = delivery_day - timedelta(days=1)
    return features(table, decision, decision, plans)


# ---------------------------------------------------------------- T-73: poison the future


def poisoned(table: pl.DataFrame, at: datetime) -> pl.DataFrame:
    """`table` with everything known after `at` turned into nonsense, plus a made-up later
    version of every period known one minute after `at`."""
    when = pl.lit(at).dt.convert_time_zone("UTC")
    later = pl.col("known_at") > when
    garbage = table.with_columns(
        value=pl.when(later).then(1e9 + pl.int_range(pl.len())).otherwise(pl.col("value"))
    )
    invented = (
        table.sort("revision")
        .unique(subset=["series", "delivery_start"], keep="last")
        .with_columns(
            revision=pl.col("revision") + 1,
            known_at=when + pl.duration(minutes=1),
            value=pl.lit(-1e9),
        )
    )
    return pl.concat([garbage, invented.select(table.columns)]).cast(table.schema)


def differing(left: pl.DataFrame, right: pl.DataFrame) -> list[str]:
    return [c for c in left.columns if not left[c].equals(right[c])]


# T-73
def test_t73_poisoning_everything_known_after_the_plan_hour_changes_no_feature(
    spring: pl.DataFrame, autumn_2025: pl.DataFrame
) -> None:
    pick = random.Random(73)  # noqa: S311 (a fixed sample of days, not a secret)
    cases = []
    for table, (first, last), must in (
        (spring, SPRING, [date(2026, 3, 28), date(2026, 3, 29), date(2026, 4, 1)]),
        (autumn_2025, AUTUMN_2025, [date(2025, 9, 30), date(2025, 10, 25), date(2025, 10, 26)]),
    ):
        candidates = days(first + timedelta(days=1), last - timedelta(days=1))
        chosen = must + pick.sample([d for d in candidates if d not in must], 22)
        cases += [(table, d, pick.choice(sorted(PLANS))) for d in chosen]
    assert len(cases) == 50

    for table, day, plan in cases:
        bad = poisoned(table, decision_time(day, plan))
        clean = features(table, day, day, (plan,))
        dirty = features(bad, day, day, (plan,))
        assert clean.height > 0
        assert differing(clean, dirty) == [], (day, plan, differing(clean, dirty))
        # The poison bites: the target of every row is nonsense in `bad`.
        target = labels(bad).filter(
            pl.col("delivery_start").is_in(clean["delivery_start"].implode())
        )
        assert target.height == clean.height
        assert (target[TARGET].abs() >= 1e9).all(), (day, plan)


# ---------------------------------------------------------------- T-74: backtest = live


def with_revisions(first: date, last: date) -> pl.DataFrame:
    """Coded data plus OMIE version 2 of two days: one downloaded before the calendar hour
    (it ties with version 1 and wins), one downloaded on the decision day at 10:30."""
    data = coded_data(first, last)
    early, late = first + timedelta(days=10), first + timedelta(days=14)
    revised = []
    for day, downloaded in (
        (early, datetime(2026, 1, 1, tzinfo=MADRID)),
        (late, datetime(late.year, late.month, late.day, 10, 30, tzinfo=MADRID)),
    ):
        revised.append(
            data.omie_raw.filter(pl.col("delivery_day") == day).with_columns(
                pl.col("price_es") - 1.0,
                file_version=pl.lit(2, pl.Int8),
                downloaded_at=pl.lit(downloaded).dt.convert_time_zone("UTC"),
            )
        )
    omie = pl.concat([data.omie_raw, *revised]).cast(data.omie_raw.schema)
    return build_table(omie, data.esios_raw, data.gas_raw)


# T-74
def test_t74_the_backtest_and_one_day_at_a_time_give_the_same_features() -> None:
    table = with_revisions(*SPRING)
    first, last = SPRING[0] + timedelta(days=1), SPRING[0] + timedelta(days=30)
    backtest = features(table, first, last)
    live = pl.concat([features(table, d, d) for d in days(first, last)])
    assert backtest.height == live.height
    assert_frame_equal(backtest, live)


# T-74
def test_t74_as_of_many_answers_like_as_of() -> None:
    table = with_revisions(*SPRING)
    pick = random.Random(74)  # noqa: S311 (a fixed sample, not a secret)
    starts = table.select("series", "delivery_start").unique().sort("series", "delivery_start")
    known = table["known_at"].unique().to_list()
    hours = [k + timedelta(minutes=pick.choice((-1, 0, 1))) for k in pick.sample(known, 40)]
    for at in hours:
        requests = starts.sample(60, seed=pick.randrange(10**6)).with_columns(
            at=pl.lit(at).cast(UTC_TIME)
        )
        many = as_of_many(table, requests)
        one = as_of(table, at).select("series", "delivery_start", pl.col("value").alias("one"))
        both = many.join(one, on=["series", "delivery_start"], how="left")
        assert both["value"].equals(both["one"], check_names=False), at


# T-86, T-74
def test_t74_t86_the_features_command_writes_the_backtest_rows_with_the_data_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = store_with(tmp_path, coded_data(*SPRING))
    offline(monkeypatch, raw)
    assert cli.main(["build-clean"]) == 0
    calls: list[tuple[date, date, tuple[str, ...]]] = []
    real = build.features

    def spy(
        table: pl.DataFrame, first: date, last: date, plans: tuple[str, ...] = tuple(PLANS)
    ) -> pl.DataFrame:
        calls.append((first, last, plans))
        return real(table, first, last, plans)

    monkeypatch.setattr(store, "features", spy)
    day = date(2026, 3, 28)
    assert cli.main(["features", "--from", day.isoformat(), "--to", day.isoformat()]) == 0
    assert calls == [(day, day, tuple(PLANS))]
    clean = read_clean(raw)
    written = store.features_path(raw)
    assert pl.read_parquet_metadata(written)[VERSION_KEY] == clean.version
    assert (
        f"features {clean.version}: 184 rows"
    )  # 29 Mar: 92 quarter-hours, two plans in capsys.readouterr().out
    backtest = features(clean.table, SPRING[0] + timedelta(days=1), SPRING[1] - timedelta(days=1))
    assert_frame_equal(pl.read_parquet(written), backtest.filter(pl.col("decision_day") == day))


# ---------------------------------------------------------------- T-75: by hand


# T-75
def test_t75_every_feature_of_an_ordinary_day_by_hand(spring: pl.DataFrame) -> None:
    first = SPRING[0]
    d, tomorrow = date(2026, 3, 17), date(2026, 3, 18)  # Tuesday, Wednesday
    frame = one_day(spring, tomorrow, tuple(PLANS))
    assert rows_of(frame, tomorrow).height == 96
    got = row(frame, tomorrow, 18, 30)
    day_codes = [code(first, d, h, q) for h in range(24) for q in range(4)]
    week = [
        code(first, d - timedelta(days=k), h, q)
        for k in range(7)
        for h in range(24)
        for q in range(4)
    ]
    residual = [
        forecast(first, DEMAND, tomorrow, h)
        - forecast(first, WIND, tomorrow, h)
        - forecast(first, SOLAR, tomorrow, h)
        for h in range(24)
    ]
    expected = {
        "resolution_min": 15,
        "hour": 18,
        "quarter": 2,
        "weekday": 3,
        "month": 3,
        "weekend": False,
        "holiday_national": False,
        "holiday_share": 0.0,
        "price_lag1": code(first, d, 18, 2),
        "price_lag2": code(first, d - timedelta(days=1), 18, 2),
        "price_lag7": code(first, d - timedelta(days=6), 18, 2),
        "price_lag1_mean": statistics.fmean(day_codes),
        "price_lag1_min": min(day_codes),
        "price_lag1_max": max(day_codes),
        "price_lag1_std": statistics.stdev(day_codes),
        "price_week_mean": statistics.fmean(week),
        "demand_fc": forecast(first, DEMAND, tomorrow, 18),
        "wind_fc": forecast(first, WIND, tomorrow, 18),
        "solar_fc": forecast(first, SOLAR, tomorrow, 18),
        "wind_solar_fc": forecast(first, WIND, tomorrow, 18) + forecast(first, SOLAR, tomorrow, 18),
        "residual_fc": residual[18],
        "residual_fc_mean": statistics.fmean(residual),
        "residual_fc_max": max(residual),
        "demand_fc_lag1": forecast(first, DEMAND, d, 18),
        "wind_fc_lag1": forecast(first, WIND, d, 18),
        "solar_fc_lag1": forecast(first, SOLAR, d, 18),
        "gas_price": 30.0 + (d - first).days,  # delivered on D, known at 09:45 on D
        "gas_age_days": 0,
        "gas_change_7d": 7.0,
        "quarter_hour_market": True,
        "iberian_exception": False,
        "price_pt_lag1": code(first, d, 18, 2),
        "spread_es_pt_lag1_mean": 0.0,
        "spread_es_pt_lag1_periods": 0,
        "price_source_lag1": "omie",
    }
    assert got["decision_at"] == decision_time(d, "official")
    for name, value in expected.items():
        assert got[name] == pytest.approx(value, abs=1e-9), name
    # The fallback plan: 10:00, the same features but REE's forecasts for D+1.
    fallback = row(frame, tomorrow, 18, 30, "fallback")
    assert fallback["decision_at"] == decision_time(d, "fallback")
    for name, value in expected.items():
        if name in OFFICIAL_ONLY:
            assert fallback[name] is None, name
        else:
            assert fallback[name] == pytest.approx(value, abs=1e-9), name


# T-75
def test_t75_portugal_apart_from_spain_by_hand() -> None:
    first = SPRING[0]
    d = date(2026, 3, 17)
    table = coded_table(first, date(2026, 3, 19), pt_apart=(d,))
    got = row(one_day(table, d + timedelta(days=1)), d + timedelta(days=1), 7, 45)
    assert got["price_lag1"] == code(first, d, 7, 3)
    assert got["price_pt_lag1"] == code(first, d, 7, 3) - 1.0
    assert got["spread_es_pt_lag1_mean"] == pytest.approx(1.0)
    assert got["spread_es_pt_lag1_periods"] == 96


# ---------------------------------------------------------------- T-76: clock changes


# T-117
def test_t117_the_columns_of_lear_come_from_the_right_day_in_both_plans(
    spring: pl.DataFrame,
) -> None:
    """The price of T-3 and REE's forecasts for T-7 (D-045), by hand. The forecasts for
    D-6 were published on D-7, so both plans know them; T-73 poisons every column of the
    table, these included, and T-80 checks their rows in features.md."""
    first = SPRING[0]
    d, tomorrow = date(2026, 3, 17), date(2026, 3, 18)
    week_ago = tomorrow - timedelta(days=7)
    frame = one_day(spring, tomorrow, tuple(PLANS))
    for plan in sorted(PLANS):
        got = row(frame, tomorrow, 18, 30, plan)
        assert got["price_lag3"] == pytest.approx(code(first, d - timedelta(days=2), 18, 2))
        assert got["demand_fc_lag7"] == pytest.approx(forecast(first, DEMAND, week_ago, 18))
        both = forecast(first, WIND, week_ago, 18) + forecast(first, SOLAR, week_ago, 18)
        assert got["wind_solar_fc_lag7"] == pytest.approx(both)
    assert {"price_lag3", "demand_fc_lag7", "wind_solar_fc_lag7"} <= set(columns("fallback"))


# T-76
def test_t76_spring_clock_change_2026(spring: pl.DataFrame) -> None:
    first, short = SPRING[0], date(2026, 3, 29)
    # The short day itself: 92 rows, no 02:00 to 03:00; 03:00 looks up 03:00 of the day before.
    frame = one_day(spring, short)
    assert rows_of(frame, short).height == 92
    assert 2 not in rows_of(frame, short)["hour"].to_list()
    assert row(frame, short, 3, 0)["price_lag1"] == code(first, date(2026, 3, 28), 3, 0)
    # The day after: 02:00 to 03:00 of the short day does not exist, 01:00 stands in.
    after = date(2026, 3, 30)
    frame = one_day(spring, after)
    got = row(frame, after, 2, 15)
    assert got["price_lag1"] == code(first, short, 1, 1)
    assert got["demand_fc_lag1"] == forecast(first, DEMAND, short, 1)
    assert got["price_lag2"] == code(first, date(2026, 3, 28), 2, 1)
    # Two and seven days later the short day is lag2 and lag7.
    assert row(one_day(spring, date(2026, 3, 31)), date(2026, 3, 31), 2, 30)["price_lag2"] == code(
        first, short, 1, 2
    )
    assert row(one_day(spring, date(2026, 4, 5)), date(2026, 4, 5), 2, 45)["price_lag7"] == code(
        first, short, 1, 3
    )
    # Its statistics use its 92 quarter-hours.
    codes = [code(first, short, h, q) for h in range(24) if h != 2 for q in range(4)]
    assert got["price_lag1_mean"] == pytest.approx(statistics.fmean(codes))
    assert got["price_lag1_std"] == pytest.approx(statistics.stdev(codes))


# T-76
def test_t76_autumn_clock_change_2026() -> None:
    first, long = AUTUMN_2026[0], date(2026, 10, 25)
    table = coded_table(*AUTUMN_2026)
    # The long day itself: 100 rows; both 02:00 to 03:00 look up 02:00 of the day before.
    frame = one_day(table, long)
    rows = rows_of(frame, long)
    assert rows.height == 100
    twice = rows.filter((pl.col("hour") == 2) & (pl.col("quarter") == 1))
    assert twice["price_lag1"].to_list() == [code(first, date(2026, 10, 24), 2, 1)] * 2
    assert twice["demand_fc"].to_list() == [forecast(first, DEMAND, long, 2)] * 2
    # The day after: the two 02:15 of the long day are averaged.
    after = date(2026, 10, 26)
    got = row(one_day(table, after), after, 2, 15)
    assert got["price_lag1"] == pytest.approx(code(first, long, 2, 1) + 0.25)
    assert got["demand_fc_lag1"] == forecast(first, DEMAND, long, 2)
    codes = [code(first, long, h, q) for h in range(24) for q in range(4)]
    codes += [code(first, long, 2, q, second=True) for q in range(4)]
    assert got["price_lag1_mean"] == pytest.approx(statistics.fmean(codes))


# T-76
def test_t76_clock_changes_of_2025_on_hourly_and_quarter_hour_days(
    autumn_2025: pl.DataFrame,
) -> None:
    # Spring 2025, hourly market: the 23-hour day; 02:00 the day after takes 01:00.
    first, short = SPRING_2025[0], date(2025, 3, 30)
    table = coded_table(*SPRING_2025)
    frame = one_day(table, short)
    assert rows_of(frame, short).height == 23
    assert set(rows_of(frame, short)["resolution_min"].to_list()) == {60}
    after = date(2025, 3, 31)
    got = row(one_day(table, after), after, 2)
    assert got["price_lag1"] == code(first, short, 1, 0)
    assert got["quarter"] == 0
    # Autumn 2025, quarter-hour market: 100 rows, then the average of the two 02:15.
    first, long = AUTUMN_2025[0], date(2025, 10, 26)
    assert rows_of(one_day(autumn_2025, long), long).height == 100
    after = date(2025, 10, 27)
    got = row(one_day(autumn_2025, after), after, 2, 15)
    assert got["price_lag1"] == pytest.approx(code(first, long, 2, 1) + 0.25)


# ---------------------------------------------------------------- T-77: hours to quarters


# T-77
def test_t77_from_hours_to_quarter_hours_on_1_october_2025(autumn_2025: pl.DataFrame) -> None:
    first = AUTUMN_2025[0]
    last_hourly, first_quarter = date(2025, 9, 30), date(2025, 10, 1)
    frame = features(autumn_2025, date(2025, 9, 29), date(2025, 10, 3), ("official",))

    hourly = rows_of(frame, last_hourly)
    assert hourly.height == 24
    assert set(hourly["resolution_min"].to_list()) == {60}
    assert set(hourly["quarter"].to_list()) == {0}
    assert not hourly["quarter_hour_market"].any()

    quarters = rows_of(frame, first_quarter)
    assert quarters.height == 96
    assert set(quarters["resolution_min"].to_list()) == {15}
    assert quarters["quarter_hour_market"].all()
    # The hourly day before gives its hour to the four quarters.
    for minute in (0, 15, 30, 45):
        got = row(frame, first_quarter, 20, minute)
        assert got["price_lag1"] == code(first, last_hourly, 20, 0)
        assert got["price_lag2"] == code(first, date(2025, 9, 29), 20, 0)
    assert row(frame, first_quarter, 20)["price_lag1_mean"] == pytest.approx(
        statistics.fmean(code(first, last_hourly, h) for h in range(24))
    )

    # The week mean weighs each period by its length: 4 hourly days and 3 quarter-hour days.
    d = date(2025, 10, 3)
    hourly_days = [d - timedelta(days=k) for k in range(3, 7)]
    quarter_days = [d - timedelta(days=k) for k in range(3)]
    means = [statistics.fmean(code(first, x, h) for h in range(24)) for x in hourly_days]
    means += [
        statistics.fmean(code(first, x, h, q) for h in range(24) for q in range(4))
        for x in quarter_days
    ]
    got = row(frame, d + timedelta(days=1), 12)
    assert got["price_week_mean"] == pytest.approx(statistics.fmean(means))
    assert row(frame, d + timedelta(days=1), 12, 45)["price_lag7"] == code(
        first, d - timedelta(days=6), 12, 0
    )


# ---------------------------------------------------------------- T-78: the two plans


# T-78
def test_t78_the_fallback_plan_lacks_only_the_forecasts_for_the_delivery_day(
    spring: pl.DataFrame,
) -> None:
    frame = features(spring, date(2026, 3, 20), date(2026, 3, 27))
    fallback = frame.filter(pl.col("plan") == "fallback").drop("plan", "decision_at")
    official = frame.filter(pl.col("plan") == "official").drop("plan", "decision_at")
    assert fallback.height == official.height > 0
    assert fallback.select(OFFICIAL_ONLY).null_count().row(0) == (fallback.height,) * len(
        OFFICIAL_ONLY
    )
    assert official.select(OFFICIAL_ONLY).null_count().row(0) == (0,) * len(OFFICIAL_ONLY)
    assert_frame_equal(fallback.drop(OFFICIAL_ONLY), official.drop(OFFICIAL_ONLY))
    # Each plan at its own hour (D-031).
    hours = frame.select(
        "plan", pl.col("decision_at").dt.convert_time_zone("Europe/Madrid").dt.hour()
    )
    assert set(hours.filter(pl.col("plan") == "fallback")["decision_at"]) == {10}
    assert set(hours.filter(pl.col("plan") == "official")["decision_at"]) == {11}
    # The model's columns follow: the fallback never asks for what it cannot have.
    for groups in (BASE_GROUPS, GROUPS):
        assert set(columns("official", groups)) - set(columns("fallback", groups)) == {
            o for o in OFFICIAL_ONLY if build_group(o) in groups
        }
        assert set(columns("fallback", groups)) <= set(columns("official", groups))


def build_group(name: str) -> str:
    return next(f.group for f in FEATURES if f.name == name)


# T-78
def test_t78_a_revision_between_10_00_and_11_00_reaches_only_the_official_plan() -> None:
    first = SPRING[0]
    table = with_revisions(*SPRING)
    late = first + timedelta(days=14)  # version 2 downloaded at 10:30 on this day
    frame = one_day(table, late + timedelta(days=1), tuple(PLANS))
    tomorrow = late + timedelta(days=1)
    assert row(frame, tomorrow, 9, 0, "fallback")["price_lag1"] == code(first, late, 9)
    assert row(frame, tomorrow, 9, 0, "official")["price_lag1"] == code(first, late, 9) - 1.0


# ---------------------------------------------------------------- T-79: holidays


# T-79
def test_t79_holidays_of_2026() -> None:
    assert holiday(date(2026, 12, 25)) == (True, 1.0)
    assert holiday(date(2026, 1, 1)) == (True, 1.0)
    assert holiday(date(2026, 4, 3)) == (True, 1.0)  # Good Friday
    assert holiday(date(2026, 11, 25)) == (False, 0.0)
    # Maundy Thursday: everywhere but Catalonia and Valencia.
    national, share = holiday(date(2026, 4, 2))
    assert not national
    assert share == pytest.approx(1 - WEIGHTS["CT"] - WEIGHTS["VC"], abs=1e-6)
    # 23 April: Aragon (St George) and Castile and Leon (Villalar); not a public holiday in
    # Catalonia.
    national, share = holiday(date(2026, 4, 23))
    assert not national
    assert share == pytest.approx(WEIGHTS["AR"] + WEIGHTS["CL"], abs=1e-6)


# T-79
def test_t79_weights_are_the_15_peninsular_regions_and_sum_to_1() -> None:
    peninsular = {
        "AN",
        "AR",
        "AS",
        "CB",
        "CL",
        "CM",
        "CT",
        "EX",
        "GA",
        "MC",
        "MD",
        "NC",
        "PV",
        "RI",
        "VC",
    }
    assert set(WEIGHTS) == peninsular  # the islands, Ceuta and Melilla are other systems
    assert sum(WEIGHTS.values()) == pytest.approx(1.0, abs=1e-9)
    assert all(w > 0 for w in WEIGHTS.values())


# T-79
def test_t79_a_national_holiday_means_a_share_of_1_and_shares_stay_between_0_and_1() -> None:
    frame = holiday_frame(days(date(2019, 1, 1), date(2027, 12, 31)))
    assert frame.filter(pl.col("holiday_national"))["holiday_share"].to_list() == [1.0] * int(
        frame["holiday_national"].sum()
    )
    assert frame["holiday_share"].is_between(0.0, 1.0).all()
    # Every year has its national holidays (at least 8) and some regional ones.
    by_year = frame.group_by(pl.col("day").dt.year()).agg(
        pl.col("holiday_national").sum(),
        ((pl.col("holiday_share") > 0) & ~pl.col("holiday_national")).sum().alias("regional"),
    )
    assert (by_year["holiday_national"] >= 8).all()
    assert (by_year["regional"] >= 10).all()


# T-79
def test_t79_the_feature_table_carries_the_holidays_of_the_delivery_day(
    spring: pl.DataFrame,
) -> None:
    frame = features(spring, date(2026, 4, 1), date(2026, 4, 2))
    thursday = rows_of(frame, date(2026, 4, 2))
    assert not thursday["holiday_national"].any()
    assert set(thursday["holiday_share"].to_list()) == {holiday(date(2026, 4, 2))[1]}
    assert rows_of(frame, date(2026, 4, 3))["holiday_national"].all()


# ---------------------------------------------------------------- T-81: the target


# T-81
def test_t81_the_target_is_not_a_feature_and_changing_it_changes_no_feature(
    spring: pl.DataFrame,
) -> None:
    frame = features(spring, date(2026, 3, 16), date(2026, 3, 30))
    assert TARGET not in frame.columns
    assert not any("target" in c for c in frame.columns)
    # No column equals the target, beyond the odd coincidence of made-up numbers.
    labelled = with_labels(frame, spring)
    assert labelled.columns == [*frame.columns, TARGET]
    assert labelled[TARGET].null_count() == 0
    numeric = [c for c, t in frame.schema.items() if t.is_numeric() and c not in KEYS]
    for name in numeric:
        same = labelled.filter((pl.col(name) - pl.col(TARGET)).abs() < 1e-6).height
        assert same <= labelled.height // 100, name
    # Every price of the delivery day changed: the features of its decision day stay.
    prices = pl.col("series").is_in([OMIE_ES.name, OMIE_PT.name, ESIOS_PRICE.name])
    for d in days(date(2026, 3, 16), date(2026, 3, 30)):
        tomorrow = prices & (pl.col("delivery_day") == d + timedelta(days=1))
        shaken = spring.with_columns(
            value=pl.when(tomorrow).then(pl.col("value") * 7 + 1).otherwise(pl.col("value"))
        )
        assert not labels(shaken)[TARGET].equals(labels(spring)[TARGET])
        assert_frame_equal(features(shaken, d, d), frame.filter(pl.col("decision_day") == d))


# T-81
def test_t81_the_target_is_the_last_omie_version_and_joined_apart() -> None:
    table = with_revisions(*SPRING)
    first = SPRING[0]
    late = first + timedelta(days=14)
    start = datetime(late.year, late.month, late.day, 9, tzinfo=MADRID)
    got = labels(table).filter(
        pl.col("delivery_start") == pl.lit(start).dt.convert_time_zone("UTC")
    )
    assert got[TARGET].to_list() == [code(first, late, 9) - 1.0]
    # The feature module never reads the target.
    source = Path(build.__file__).read_text(encoding="utf-8")
    assert "features.labels" not in source
    assert "features import labels" not in source


# ---------------------------------------------------------------- T-82: regimes


# T-82
def test_t82_regimes_are_only_rules_known_before_they_started() -> None:
    regime = [f.name for f in FEATURES if f.group == "regime"]
    assert regime == ["quarter_hour_market", "iberian_exception"]
    assert (date(2022, 6, 15), date(2023, 12, 31)) == IBERIAN_EXCEPTION
    for f in FEATURES:
        text = f"{f.name} {f.formula}".lower()
        for word in ("crisis", "blackout", "outage", "apagon", "war"):
            assert word not in text.split(), (f.name, word)


# T-82
@pytest.mark.parametrize(
    ("first", "last", "inside"),
    [
        (
            date(2022, 6, 13),
            date(2022, 6, 15),
            {date(2022, 6, 14): False, date(2022, 6, 15): True, date(2022, 6, 16): True},
        ),
        (
            date(2023, 12, 29),
            date(2023, 12, 31),
            {date(2023, 12, 31): True, date(2024, 1, 1): False},
        ),
    ],
)
def test_t82_the_iberian_exception_runs_from_15_june_2022_to_31_december_2023(
    first: date, last: date, inside: dict[date, bool]
) -> None:
    table = coded_table(first - timedelta(days=1), last + timedelta(days=1))
    frame = features(table, first, last, ("official",))
    for day, expected in inside.items():
        assert set(rows_of(frame, day)["iberian_exception"].to_list()) == {expected}, day
    assert not frame["quarter_hour_market"].any()


# ---------------------------------------------------------------- T-83: missing data


def coded_without(
    first: date,
    last: date,
    *,
    omie: tuple[date, ...] = (),
    esios_price: tuple[date, ...] = (),
    gas: tuple[date, ...] = (),
    demand: tuple[date, ...] = (),
) -> pl.DataFrame:
    data = coded_data(first, last)
    out = Data(
        data.omie_raw.filter(~pl.col("delivery_day").is_in(list(omie))),
        data.esios_raw.filter(
            ~(
                (pl.col("indicator") == PRICE) & pl.col("delivery_day").is_in(list(esios_price))
                | (pl.col("indicator") == DEMAND) & pl.col("delivery_day").is_in(list(demand))
            )
        ),
        data.gas_raw.filter(~pl.col("delivery_day").is_in(list(gas))),
    )
    return build_table(out.omie_raw, out.esios_raw, out.gas_raw)


# T-83
def test_t83_without_omie_the_prices_come_from_esios_and_say_so() -> None:
    first, d = SPRING[0], date(2026, 3, 20)
    table = coded_without(*SPRING, omie=(d,))
    frame = features(table, d, d + timedelta(days=1), ("official",))
    got = row(frame, d + timedelta(days=1), 8, 15)
    assert got["price_lag1"] == code(first, d, 8, 1) + ESIOS_APART
    assert got["price_source_lag1"] == "esios"
    assert got["price_lag1_max"] == code(first, d, 23, 3) + ESIOS_APART
    # Portugal has no fallback: missing, never made up.
    assert got["price_pt_lag1"] is None
    next_day = row(frame, d + timedelta(days=2), 8, 15)
    assert next_day["price_source_lag1"] == "omie"
    assert next_day["price_lag2"] == code(first, d, 8, 1) + ESIOS_APART


# T-83
def test_t83_with_no_price_at_all_the_row_stays_with_empty_prices() -> None:
    first, d = SPRING[0], date(2026, 3, 20)
    table = coded_without(*SPRING, omie=(d,), esios_price=(d,))
    frame = one_day(table, d + timedelta(days=1))
    rows = rows_of(frame, d + timedelta(days=1))
    assert rows.height == 96
    for name in (
        "price_lag1",
        "price_lag1_mean",
        "price_lag1_min",
        "price_lag1_std",
        "price_source_lag1",
    ):
        assert rows[name].null_count() == 96, name
    assert rows["price_lag2"].to_list()[:4] == [
        code(first, d - timedelta(days=1), 0, q) for q in range(4)
    ]
    # The week mean uses the six days that have prices.
    assert rows["price_week_mean"].null_count() == 0


# T-83
def test_t83_old_gas_is_carried_with_its_age_and_too_old_gas_is_missing() -> None:
    first = SPRING[0]
    d = date(2026, 3, 27)
    gone = tuple(days(date(2026, 3, 24), d))
    table = coded_without(*SPRING, gas=gone)
    got = row(one_day(table, d + timedelta(days=1)), d + timedelta(days=1), 12)
    assert got["gas_price"] == 30.0 + (date(2026, 3, 23) - first).days
    assert got["gas_age_days"] == 4
    assert got["gas_change_7d"] == 7.0
    # Nothing in the 17 days before: missing, not zero.
    table = coded_without(*SPRING, gas=tuple(days(SPRING[0], d)))
    got = row(one_day(table, d + timedelta(days=1)), d + timedelta(days=1), 12)
    assert got["gas_price"] is None
    assert got["gas_age_days"] is None


# T-83
def test_t83_a_missing_forecast_leaves_only_its_features_empty() -> None:
    first, tomorrow = SPRING[0], date(2026, 3, 21)
    table = coded_without(*SPRING, demand=(tomorrow,))
    got = row(one_day(table, tomorrow), tomorrow, 12)
    for name in ("demand_fc", "residual_fc", "residual_fc_mean", "residual_fc_max"):
        assert got[name] is None, name
    assert got["wind_fc"] == forecast(first, WIND, tomorrow, 12)
    assert got["demand_fc_lag1"] == forecast(first, DEMAND, tomorrow - timedelta(days=1), 12)


# ---------------------------------------------------------------- T-84: groups


# T-84
def test_t84_each_feature_has_one_known_group_and_portugal_is_off_by_default() -> None:
    names = [f.name for f in FEATURES]
    assert len(names) == len(set(names))
    assert {f.group for f in FEATURES} == set(GROUPS)
    assert tuple(g for g in GROUPS if g not in ("portugal", "france")) == BASE_GROUPS  # D-097
    for plan in PLANS:
        base = columns(plan)
        assert not any(build_group(n) == "portugal" for n in base)
        with_pt = columns(plan, (*BASE_GROUPS, "portugal"))
        # Switching a group on only adds its columns; the others keep their order.
        assert [n for n in with_pt if build_group(n) != "portugal"] == base
        assert set(with_pt) - set(base) == {f.name for f in FEATURES if f.group == "portugal"}
    with pytest.raises(ValueError, match="unknown feature groups"):
        columns("official", ("calendar", "belgium"))


# T-84
def test_t84_the_table_has_every_feature_of_every_group_and_nothing_else(
    spring: pl.DataFrame,
) -> None:
    frame = one_day(spring, date(2026, 3, 20), tuple(PLANS))
    assert frame.columns == [*KEYS, *(f.name for f in FEATURES), *CONTROLS]
    assert set(columns("official", GROUPS)) | set(KEYS) | set(CONTROLS) == set(frame.columns)
