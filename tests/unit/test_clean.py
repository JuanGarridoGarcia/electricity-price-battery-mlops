"""Step 2.3: the clean table with the time each value became known, and the query "what was
known at hour H" (D-032, D-033, D-034). Every test here guards against temporal leakage:
a decision must never see a value that was not known at its hour."""

import random
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from electricity_battery.clean.calendar import (
    ESIOS_PRICE,
    GAS_PRICE,
    OMIE_ES,
    REE_DEMAND,
    REE_WIND,
    SERIES,
    Known,
    calendar_frame,
)
from electricity_battery.clean.query import (
    PLANS,
    as_of,
    calendar_gaps,
    decision_time,
    gas_at,
    inputs,
    missing_at,
    price_at,
)
from electricity_battery.clean.table import (
    CLEAN_SCHEMA,
    FIRST_VERSION_NOT_SEEN,
    CleanError,
    data_version,
)
from electricity_battery.quality.validate import QUARANTINE_SCHEMA
from electricity_battery.quality.views import DEMAND, PRICE, WIND, Data
from tests.unit.clean_samples import ALL_DAYS, SPRING, raw, table, without
from tests.unit.quality_samples import esios_rows, gas_rows, omie_rows

MADRID = ZoneInfo("Europe/Madrid")
DAY = date(2026, 3, 30)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=MADRID)


def with_omie_revision(downloaded: datetime, day: date = DAY) -> Data:
    """`raw()` plus OMIE version 2 of `day`, one euro lower, downloaded at `downloaded`."""
    data = raw()
    revised = omie_rows(day, version=2, shift=-1.0).with_columns(
        downloaded_at=pl.lit(downloaded).dt.convert_time_zone("UTC")
    )
    return Data(pl.concat([data.omie_raw, revised]), data.esios_raw, data.gas_raw)


# ---------------------------------------------------------------- T-65: calendar hours


# T-65
@pytest.mark.parametrize(
    ("series", "day", "expected"),
    [
        (OMIE_ES, date(2026, 1, 15), datetime(2026, 1, 14, 14, 30, tzinfo=UTC)),
        (OMIE_ES, date(2026, 7, 15), datetime(2026, 7, 14, 13, 30, tzinfo=UTC)),
        (ESIOS_PRICE, date(2026, 1, 15), datetime(2026, 1, 14, 13, 30, tzinfo=UTC)),
        (REE_WIND, date(2026, 1, 15), datetime(2026, 1, 14, 10, 0, tzinfo=UTC)),
        (REE_WIND, date(2026, 7, 15), datetime(2026, 7, 14, 9, 0, tzinfo=UTC)),
        (GAS_PRICE, date(2026, 1, 15), datetime(2026, 1, 15, 8, 45, tzinfo=UTC)),
        (GAS_PRICE, date(2026, 7, 15), datetime(2026, 7, 15, 7, 45, tzinfo=UTC)),
        # 29 Mar 2026: clocks go forward at 02:00. Known on 28 Mar (CET) / 29 Mar (CEST).
        (OMIE_ES, date(2026, 3, 29), datetime(2026, 3, 28, 14, 30, tzinfo=UTC)),
        (OMIE_ES, date(2026, 3, 30), datetime(2026, 3, 29, 13, 30, tzinfo=UTC)),
        (GAS_PRICE, date(2026, 3, 29), datetime(2026, 3, 29, 7, 45, tzinfo=UTC)),
        # 25 Oct 2026: clocks go back at 03:00. Known on 24 Oct (CEST) / 25 Oct (CET).
        (OMIE_ES, date(2026, 10, 25), datetime(2026, 10, 24, 13, 30, tzinfo=UTC)),
        (OMIE_ES, date(2026, 10, 26), datetime(2026, 10, 25, 14, 30, tzinfo=UTC)),
        (REE_DEMAND, date(2026, 10, 26), datetime(2026, 10, 25, 10, 0, tzinfo=UTC)),
        # Gas delivered on 1 Jan, traded on 31 Dec: known on 1 Jan.
        (GAS_PRICE, date(2027, 1, 1), datetime(2027, 1, 1, 8, 45, tzinfo=UTC)),
    ],
)
def test_t65_known_hours_follow_the_madrid_calendar(
    series: object, day: date, expected: datetime
) -> None:
    assert series.known_at(day) == expected  # type: ignore[attr-defined]


# T-65
def test_t65_first_values_get_their_calendar_hour_on_short_and_long_days() -> None:
    tab = table()
    # French realised values and demand forecast have their own times (T-263, T-265).
    on_calendar = [s.name for s in SERIES.values() if s.known is Known.CALENDAR]
    tab_calendar = tab.filter(pl.col("series").is_in(on_calendar))
    first = tab_calendar.filter(pl.col("revision") == 0).join(
        calendar_frame(tab["delivery_day"]), on=["series", "delivery_day"]
    )
    assert first.height == tab_calendar.height
    assert (first["known_at"] == first["calendar_at"]).all()
    counts = dict(
        tab.filter(pl.col("series") == OMIE_ES.name).group_by("delivery_day").len().iter_rows()
    )
    assert counts[date(2026, 3, 29)] == 92
    assert counts[date(2026, 10, 25)] == 100
    assert counts[date(2026, 3, 27)] == 96
    assert set(tab["series"].unique()) == set(SERIES)


# ---------------------------------------------------------------- T-66: the query at hour H


# T-66
def test_t66_a_value_known_exactly_at_h_is_seen_one_minute_later_is_not() -> None:
    tab = table()
    hour = REE_WIND.known_at(DAY)  # 11:00 on 29 Mar, the hour of the official plan
    wind = (pl.col("series") == REE_WIND.name) & (pl.col("delivery_day") == DAY)
    assert as_of(tab, hour).filter(wind).height == 24
    assert as_of(tab, hour - timedelta(minutes=1)).filter(wind).is_empty()


# T-66
def test_t66_two_versions_give_the_last_one_known_before_h_and_one_row_per_period() -> None:
    late = at(DAY, 9, 0)  # version 2 downloaded on the delivery day itself
    tab = table(with_omie_revision(late))
    omie = (pl.col("series") == OMIE_ES.name) & (pl.col("delivery_day") == DAY)
    before = as_of(tab, late - timedelta(seconds=1)).filter(omie)
    after = as_of(tab, late).filter(omie)
    assert before.height == after.height == 96
    assert (before["revision"] == 0).all()
    assert (after["revision"] == 1).all()
    assert ((before["value"] - after["value"]) == 1.0).all()
    for seen in (before, after, as_of(tab, at(date(2026, 12, 1), 0))):
        assert seen.select("series", "delivery_start").is_duplicated().sum() == 0


# ---------------------------------------------------------------- T-07: leakage


# T-07
def test_t07_nothing_known_after_h_is_ever_returned_and_the_canary_never_appears() -> None:
    tab = table(with_omie_revision(at(DAY, 9, 0)))
    rng = random.Random(20261207)  # noqa: S311 (reproducible test hours, not secrets)
    times: list[datetime] = tab["known_at"].to_list()
    earliest, latest = min(times), max(times)
    span = int((latest - earliest).total_seconds())
    canary_value = -123456.789
    for _ in range(500):
        hour = earliest - timedelta(days=1) + timedelta(seconds=rng.randrange(span + 2 * 86400))
        seen = as_of(tab, hour)
        assert all(known <= hour for known in seen["known_at"].to_list())
        # A value planted one minute after H, on a random existing period.
        row = tab.row(rng.randrange(tab.height), named=True)
        canary = pl.DataFrame(
            [
                {
                    **row,
                    "value": canary_value,
                    "known_at": hour + timedelta(minutes=1),
                    "revision": 99,
                }
            ],
            schema=CLEAN_SCHEMA,
        )
        planted = pl.concat([tab, canary])
        assert canary_value not in as_of(planted, hour)["value"].to_list()
        assert canary_value in as_of(planted, hour + timedelta(minutes=1))["value"].to_list()


# T-07
@pytest.mark.parametrize("plan", sorted(PLANS))
def test_t07_the_target_is_never_among_the_inputs(plan: str) -> None:
    tab = table()
    prices = {OMIE_ES.name, "omie_price_pt", ESIOS_PRICE.name}
    for day in ALL_DAYS:
        seen = inputs(tab, day, plan)
        assert all(known <= seen.at for known in seen.known["known_at"].to_list())
        known_prices = seen.known.filter(pl.col("series").is_in(prices))
        assert known_prices.filter(pl.col("delivery_day") > day).is_empty(), day
        assert seen.known.filter(pl.col("delivery_day") > day + timedelta(days=1)).is_empty()
        if plan == "fallback":  # 10:00: REE's forecasts for D+1 are not out yet; of
            # France, only the forecast capacity of the border (08:00, D-076)
            tomorrow = seen.known.filter(pl.col("delivery_day") > day)
            assert set(tomorrow["series"].unique()) <= FORECAST_CAPACITY, day


FORECAST_CAPACITY = {"capacity_forecast_fr_es", "capacity_forecast_es_fr"}


# ---------------------------------------------------------------- T-71: knowledge only grows


# T-71
def test_t71_what_is_known_at_h1_is_still_known_at_any_later_h2() -> None:
    tab = table(with_omie_revision(at(DAY, 9, 0)))
    rng = random.Random(71)  # noqa: S311 (reproducible test hours, not secrets)
    earliest: datetime = min(tab["known_at"].to_list())
    for _ in range(100):
        h1 = earliest + timedelta(hours=rng.randrange(24 * 40))
        h2 = h1 + timedelta(minutes=rng.randrange(1, 60 * 24 * 10))
        early, later = as_of(tab, h1), as_of(tab, h2)
        joined = early.join(later, on=["series", "delivery_start"], how="left", suffix="_later")
        assert joined["known_at_later"].null_count() == 0
        assert (joined["known_at_later"] >= joined["known_at"]).all()
        assert (joined["revision_later"] >= joined["revision"]).all()


# ---------------------------------------------------------------- T-67: revisions


# T-67
def test_t67_a_revision_is_known_from_our_download_never_before_the_calendar() -> None:
    calendar = OMIE_ES.known_at(DAY)
    late = calendar + timedelta(hours=5)
    tab = table(with_omie_revision(late))
    revised = tab.filter((pl.col("series") == OMIE_ES.name) & (pl.col("revision") == 1))
    assert revised.height == 96
    assert (revised["known_at"] == late).all()

    early = calendar - timedelta(hours=1)  # a revision downloaded before the calendar hour
    tab = table(with_omie_revision(early))
    revised = tab.filter((pl.col("series") == OMIE_ES.name) & (pl.col("revision") == 1))
    assert (revised["known_at"] == calendar).all()
    seen = as_of(tab, calendar).filter(
        (pl.col("series") == OMIE_ES.name) & (pl.col("delivery_day") == DAY)
    )
    assert (seen["revision"] == 1).all()  # a tie goes to the later revision


# T-67
def test_t67_an_esios_value_downloaded_again_adds_a_row_only_if_it_changed() -> None:
    data = raw(SPRING)
    first = data.esios_raw.filter(pl.col("delivery_day") == DAY)
    later = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    same = first.with_columns(downloaded_at=pl.lit(later).dt.convert_time_zone("UTC"))
    changed = same.with_columns(
        value=pl.when(pl.col("indicator") == DEMAND)
        .then(pl.col("value") + 500.0)
        .otherwise(pl.col("value")),
        downloaded_at=pl.lit(later + timedelta(days=1)).dt.convert_time_zone("UTC"),
    )
    tab = table(Data(data.omie_raw, pl.concat([data.esios_raw, same, changed]), data.gas_raw))
    revised = tab.filter(pl.col("revision") > 0)
    assert set(revised["series"].unique()) == {REE_DEMAND.name}
    assert (revised["known_at"] == later + timedelta(days=1)).all()


# T-67
def test_t67_an_omie_day_without_version_1_is_flagged_and_counted() -> None:
    data = raw(SPRING)
    only_v2 = omie_rows(DAY, version=2, shift=-1.0)
    omie = pl.concat([data.omie_raw.filter(pl.col("delivery_day") != DAY), only_v2])
    tab = table(Data(omie, data.esios_raw, data.gas_raw))
    flagged = tab.filter(pl.col("flag") == FIRST_VERSION_NOT_SEEN)
    assert set(flagged["delivery_day"].unique()) == {DAY}
    assert set(flagged["series"].unique()) == {OMIE_ES.name, "omie_price_pt"}
    assert (flagged["known_at"] == OMIE_ES.known_at(DAY)).all()
    assert (flagged["revision"] == 0).all()


# ---------------------------------------------------------------- T-08: rolling forecasts


# T-08
@pytest.mark.parametrize("indicator", [460, 541, 542, 1293])
def test_t08_rolling_or_unknown_esios_indicators_are_refused(indicator: int) -> None:
    data = raw(SPRING)
    extra = (
        esios_rows(DAY)
        .filter(pl.col("indicator") == DEMAND)
        .with_columns(indicator=pl.lit(indicator, pl.Int32))
    )
    with pytest.raises(CleanError, match=str(indicator)):
        table(Data(data.omie_raw, pl.concat([data.esios_raw, extra]), data.gas_raw))


# ---------------------------------------------------------------- T-09: gas at decision time


# T-09
@pytest.mark.parametrize(
    ("decision_day", "age", "level"),
    [
        (date(2026, 4, 3), 3, None),  # a weekend without trading is no warning
        (date(2026, 4, 4), 4, "warning"),
        (date(2026, 4, 7), 7, "warning"),
        (date(2026, 4, 8), 8, "critical"),
    ],
)
def test_t09_old_gas_prices_warn_then_stop(decision_day: date, age: int, level: str | None) -> None:
    gas = gas_at(table(raw(SPRING)), decision_time(decision_day, "official"))
    assert gas.delivery_day == date(2026, 3, 31)
    assert (gas.age_days, gas.level) == (age, level)


# T-09
def test_t09_gas_is_the_last_day_with_a_price_known_at_h() -> None:
    data = raw(SPRING)
    gas = data.gas_raw.filter(pl.col("delivery_day") != DAY)
    gas = pl.concat([gas, gas_rows(DAY, price=None)])  # no trading for 30 Mar
    tab = table(Data(data.omie_raw, data.esios_raw, gas))
    assert gas_at(tab, at(DAY, 11)).delivery_day == date(2026, 3, 29)
    tab = table(data)
    assert gas_at(tab, at(DAY, 9, 44)).delivery_day == date(2026, 3, 29)  # before 09:45
    assert gas_at(tab, at(DAY, 9, 45)).delivery_day == DAY


# ---------------------------------------------------------------- T-11: missing at H


# T-11
def test_t11_nothing_is_missing_when_everything_was_published() -> None:
    tab = table(raw(SPRING))
    for plan in PLANS:
        assert missing_at(tab, date(2026, 3, 28), plan) == []


# T-11
def test_t11_the_official_plan_names_a_missing_forecast_the_fallback_does_not_need_it() -> None:
    tab = table(without(raw(SPRING), indicator=WIND, esios_day=DAY))
    decision_day = DAY - timedelta(days=1)
    assert missing_at(tab, decision_day, "official") == [f"ree_wind {DAY}"]
    assert missing_at(tab, decision_day, "fallback") == []


# T-11
def test_t11_missing_prices_and_gas_are_named() -> None:
    data = without(raw(SPRING), indicator=PRICE, esios_day=DAY, omie_day=DAY)
    data = Data(data.omie_raw, data.esios_raw, data.gas_raw.filter(pl.col("delivery_day") != DAY))
    missing = missing_at(table(data), DAY, "fallback")
    assert missing == [f"omie_price_es {DAY}", f"gas_price {DAY}"]


# ---------------------------------------------------------------- T-12: UTC


# T-12
def test_t12_clean_times_are_utc_and_an_hour_without_time_zone_is_refused() -> None:
    tab = table()
    assert tab.schema["delivery_start"] == pl.Datetime("us", "UTC")
    assert tab.schema["known_at"] == pl.Datetime("us", "UTC")
    with pytest.raises(ValueError, match="no time zone"):
        as_of(tab, datetime(2026, 3, 30, 11, 0))
    madrid = as_of(tab, at(DAY, 11))
    assert madrid.equals(as_of(tab, datetime(2026, 3, 30, 9, 0, tzinfo=UTC)))


# ---------------------------------------------------------------- T-15: price fallback


# T-15
def test_t15_omie_is_used_when_it_is_there() -> None:
    price = price_at(table(raw(SPRING)), DAY, at(DAY - timedelta(days=1), 15, 30))
    assert (price.source, price.warning) == ("omie", None)
    assert price.rows.height == 96


# T-15
def test_t15_esios_only_once_omie_is_late_spain_native_resolution_and_a_warning() -> None:
    tab = table(without(raw(SPRING), omie_day=DAY))
    eve = DAY - timedelta(days=1)
    # ESIOS is known at 14:30 every day: before OMIE's 15:30 a missing OMIE is normal.
    waiting = price_at(tab, DAY, at(eve, 15, 0))
    assert (waiting.source, waiting.warning) == (None, None)
    late = price_at(tab, DAY, at(eve, 15, 31))
    assert late.source == "esios"
    assert late.warning is not None
    assert f"OMIE price of {DAY} missing" in late.warning
    assert set(late.rows["series"]) == {ESIOS_PRICE.name}
    assert late.rows.height == 96
    assert set(late.rows["resolution_min"]) == {15}


# T-15
def test_t15_when_omie_arrives_the_same_day_uses_omie_again() -> None:
    eve = DAY - timedelta(days=1)
    assert price_at(table(without(raw(SPRING), omie_day=DAY)), DAY, at(eve, 18)).source == "esios"
    assert price_at(table(raw(SPRING)), DAY, at(eve, 18)).source == "omie"


# T-15
def test_t15_both_sources_missing_is_no_price_with_a_warning() -> None:
    tab = table(without(raw(SPRING), indicator=PRICE, esios_day=DAY, omie_day=DAY))
    price = price_at(tab, DAY, at(DAY, 11))
    assert price.source is None
    assert price.warning == f"no price of {DAY} at 2026-03-30 11:00 CEST"


# ---------------------------------------------------------------- T-69: data version


# T-69
def test_t69_same_content_same_version_one_changed_value_another() -> None:
    tab = table()
    version = data_version(tab)
    assert re.fullmatch(r"data-2026-10-27-[0-9a-f]{8}", version)  # the newest day, then the hash
    assert data_version(table()) == version
    assert data_version(tab.reverse()) == version  # row order does not matter
    changed = tab.with_columns(
        value=pl.when(pl.int_range(pl.len()) == 7)
        .then(pl.col("value") + 0.01)
        .otherwise(pl.col("value"))
    )
    assert data_version(changed) != version


# ---------------------------------------------------------------- T-72: calendar watch


# T-72
def test_t72_a_value_missing_after_its_calendar_hour_is_reported() -> None:
    tab = table(without(raw(SPRING), indicator=WIND, esios_day=DAY))
    due = REE_WIND.known_at(DAY)
    assert calendar_gaps(tab, [DAY], due - timedelta(minutes=1)) == []
    gaps = calendar_gaps(tab, [DAY], due + timedelta(minutes=30))
    assert [(g.series, g.delivery_day, g.minutes_late) for g in gaps] == [(REE_WIND.name, DAY, 30)]
    assert "calendar too early?" in gaps[0].line()


# T-72
def test_t72_wrong_values_in_quarantine_are_not_gaps_missing_days_are() -> None:
    tab = table(without(raw(SPRING), indicator=WIND, esios_day=DAY))
    now = at(DAY, 12)

    def quarantine(rule: str) -> pl.DataFrame:
        return pl.DataFrame(
            [("esios_1777", "esios_values", DAY, rule, "x", now)],
            schema=QUARANTINE_SCHEMA,
            orient="row",
        )

    assert calendar_gaps(tab, [DAY], now, quarantine("R-10")) == []
    assert len(calendar_gaps(tab, [DAY], now, quarantine("R-16"))) == 1


# T-72
def test_t72_series_are_not_expected_before_they_exist() -> None:
    gaps = calendar_gaps(table(raw(SPRING)), [date(2018, 6, 1)], at(DAY, 12))
    assert REE_WIND.name not in {g.series for g in gaps}  # REE's forecasts start in 2019
    assert OMIE_ES.name in {g.series for g in gaps}


# T-71
def test_t71_a_later_version_downloaded_earlier_does_not_go_back_in_time() -> None:
    # Version 3 was downloaded before version 2 (two downloads in a different order).
    data = with_omie_revision(at(DAY, 9, 0))
    v3 = omie_rows(DAY, version=3, shift=-2.0).with_columns(
        downloaded_at=pl.lit(at(DAY, 8, 0)).dt.convert_time_zone("UTC")
    )
    tab = table(Data(pl.concat([data.omie_raw, v3]), data.esios_raw, data.gas_raw))
    day = tab.filter((pl.col("series") == OMIE_ES.name) & (pl.col("delivery_day") == DAY))
    period = day.filter(pl.col("delivery_start") == pl.col("delivery_start").min())
    assert period["revision"].to_list() == [0, 1, 2]
    assert period["known_at"].is_sorted()
    assert period["known_at"][2] == at(DAY, 9, 0)
