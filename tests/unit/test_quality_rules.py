"""Validation rules (step 2.2, D-029): every rule has a case that passes and one that fails
(T-58), with the approved T-01 (periods per day), T-03 (OMIE against ESIOS), T-04 (price
limits by date), T-06 (forecasts) and the "no missing day" part of T-11."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.quality.rules import RULES, Level
from electricity_battery.quality.validate import Finding, check_rules
from electricity_battery.quality.views import DEMAND, PRICE, SOLAR, WIND, WIND_SOLAR, Data
from tests.unit.quality_samples import clean_data, context, gas_rows, omie_rows

D = date(2026, 3, 10)  # an ordinary day in quarter-hours


def run(data: Data, first: date, last: date, tmp_path: Path) -> list[Finding]:
    return check_rules(context(data, first, last, tmp_path))


def found(findings: list[Finding], rule: str) -> list[Finding]:
    return [f for f in findings if f.rule == rule]


def on_day(frame: pl.DataFrame, day: date) -> pl.Expr:
    return pl.col("delivery_day") == day


def set_value(frame: pl.DataFrame, where: pl.Expr, column: str, value: object) -> pl.DataFrame:
    return frame.with_columns(
        pl.when(where).then(pl.lit(value)).otherwise(pl.col(column)).alias(column)
    )


def at(day: date, hour_utc: int, minute: int = 0) -> pl.Expr:
    start = datetime(day.year, day.month, day.day, hour_utc, minute, tzinfo=UTC)
    return pl.col("delivery_start") == start


# T-58: every rule passes on clean data, including the clock changes and the switch to
# quarter-hours (T-01: 26 Oct 2025 has 100 quarter-hours from 22:00 UTC on the 25th).
@pytest.mark.parametrize(
    ("first", "last"),
    [
        (date(2025, 10, 24), date(2025, 10, 27)),  # clock back: 100 quarter-hours
        (date(2026, 3, 28), date(2026, 3, 30)),  # clock forward: 92 quarter-hours
        (date(2025, 9, 29), date(2025, 10, 2)),  # hours, then quarter-hours
        (date(2024, 3, 30), date(2024, 4, 1)),  # 23 hours
        (date(2026, 5, 27), date(2026, 5, 30)),  # the minimum price limit changes
    ],
)
def test_clean_data_passes_every_rule(first: date, last: date, tmp_path: Path) -> None:
    data = clean_data(first, last)
    assert run(data, first, last, tmp_path) == []
    if first == date(2025, 10, 24):
        day = data.omie.filter(on_day(data.omie, date(2025, 10, 26)))
        assert day.height == 100
        assert day["delivery_start"].min() == datetime(2025, 10, 25, 22, 0, tzinfo=UTC)


# T-01, R-01
def test_r01_a_missing_quarter_hour_on_a_clock_change_day(tmp_path: Path) -> None:
    first, last = date(2025, 10, 25), date(2025, 10, 27)
    data = clean_data(first, last)
    omie = data.omie_raw.filter(~at(date(2025, 10, 26), 5, 15))
    findings = run(replace(data, omie_raw=omie), first, last, tmp_path)
    (finding,) = found(findings, "R-01")
    assert (finding.series, finding.delivery_day) == ("omie_price", date(2025, 10, 26))
    assert finding.detail == "99 periods, expected 100"
    assert finding.level is Level.CRITICAL


# T-01, R-01 and R-04: the switch to quarter-hours on 1 Oct 2025, both ways.
def test_r01_periods_follow_the_switch_to_quarter_hours(tmp_path: Path) -> None:
    first, last = date(2025, 9, 30), date(2025, 10, 1)
    data = clean_data(first, last)
    # 30 Sep in quarter-hours (too early) and 1 Oct in hours (too late).
    early = omie_rows(date(2025, 10, 2)).with_columns(
        delivery_day=pl.lit(date(2025, 9, 30)),
        delivery_start=pl.col("delivery_start") - pl.duration(days=2),
    )
    late = omie_rows(date(2025, 9, 29)).with_columns(
        delivery_day=pl.lit(date(2025, 10, 1)),
        delivery_start=pl.col("delivery_start") + pl.duration(days=2),
    )
    omie = pl.concat(
        [data.omie_raw.filter(~pl.col("delivery_day").is_in([first, last])), early, late]
    )
    findings = run(replace(data, omie_raw=omie), first, last, tmp_path)
    details = {f.delivery_day: f.detail for f in found(findings, "R-01")}
    assert details == {
        date(2025, 9, 30): "96 periods, expected 24",
        date(2025, 10, 1): "24 periods, expected 96",
    }
    assert {f.delivery_day for f in found(findings, "R-04")} == {first, last}


# T-06, R-02: a forecast hour missing on the 23-hour day.
def test_r02_a_missing_forecast_hour(tmp_path: Path) -> None:
    first = last = date(2026, 3, 29)
    data = clean_data(first, last)
    esios = data.esios_raw.filter(~((pl.col("indicator") == DEMAND) & at(first, 10)))
    (finding,) = found(run(replace(data, esios_raw=esios), first, last, tmp_path), "R-02")
    assert (finding.series, finding.detail) == ("esios_1775", "22 periods, expected 23")


# T-58, R-03
def test_r03_two_gas_prices_for_one_day_in_one_file(tmp_path: Path) -> None:
    data = clean_data(D, D)
    gas = pl.concat([data.gas_raw, gas_rows(D, price=31.0)])
    (finding,) = found(run(replace(data, gas_raw=gas), D, D, tmp_path), "R-03")
    assert (finding.series, finding.delivery_day) == ("mibgas_gas", D)


# T-58, R-04: a time zone shift keeps the count but moves the day.
def test_r04_periods_shifted_by_an_hour(tmp_path: Path) -> None:
    data = clean_data(D, D)
    esios = data.esios_raw.with_columns(
        delivery_start=pl.when((pl.col("indicator") == PRICE) & on_day(data.esios_raw, D))
        .then(pl.col("delivery_start") + pl.duration(hours=1))
        .otherwise(pl.col("delivery_start"))
    )
    findings = run(replace(data, esios_raw=esios), D, D, tmp_path)
    assert {(f.rule, f.series) for f in findings if f.level is Level.CRITICAL} == {
        ("R-04", "esios_600")
    }


def test_r04_a_period_of_the_wrong_length(tmp_path: Path) -> None:
    data = clean_data(D, D)
    omie = set_value(data.omie_raw, on_day(data.omie_raw, D), "resolution_min", 60)
    (finding,) = found(run(replace(data, omie_raw=omie), D, D, tmp_path), "R-04")
    assert finding.rows == 96


# T-58, R-05
def test_r05_the_same_fact_twice(tmp_path: Path) -> None:
    data = clean_data(D, D)
    omie = pl.concat([data.omie_raw, data.omie_raw.filter(on_day(data.omie_raw, D)).head(1)])
    findings = run(replace(data, omie_raw=omie), D, D, tmp_path)
    (finding,) = found(findings, "R-05")
    assert (finding.series, finding.rows) == ("omie_price", 2)


# T-58, R-06
def test_r06_an_empty_price(tmp_path: Path) -> None:
    data = clean_data(D, D)
    omie = set_value(data.omie_raw, at(D, 12), "price_pt", None)
    (finding,) = found(run(replace(data, omie_raw=omie), D, D, tmp_path), "R-06")
    assert finding.detail == "no value at 2026-03-10 12:00 UTC (PT)"


# T-04, R-07 and R-08: limits by date, and the usual range as a warning.
@pytest.mark.parametrize(
    ("day", "price", "critical", "warning"),
    [
        (date(2026, 5, 27), -550.0, True, True),  # minimum still -500
        (date(2026, 5, 30), -550.0, False, True),  # minimum -600 from 29 May 2026
        (date(2021, 6, 1), 3500.0, True, True),  # maximum 3,000 before May 2022
        (date(2023, 6, 1), 3500.0, False, True),  # maximum 4,000 from then on
        (date(2023, 6, 1), 4000.5, True, True),
        (date(2023, 6, 1), 750.0, False, True),  # possible, but never seen
        (date(2023, 6, 1), -15.0, False, False),  # the lowest price seen
    ],
)
def test_r07_r08_price_limits_by_date(
    day: date, price: float, critical: bool, warning: bool, tmp_path: Path
) -> None:
    data = clean_data(day, day)
    omie = set_value(data.omie_raw, at(day, 10), "price_es", price)
    findings = run(replace(data, omie_raw=omie), day, day, tmp_path)
    assert bool(found(findings, "R-07")) is critical
    assert bool(found(findings, "R-08")) is warning


# T-06, R-09
@pytest.mark.parametrize(("indicator", "value"), [(WIND, -1.0), (DEMAND, 150_000.0)])
def test_r09_impossible_forecasts(indicator: int, value: float, tmp_path: Path) -> None:
    data = clean_data(D, D)
    where = (pl.col("indicator") == indicator) & at(D, 10)
    esios = set_value(data.esios_raw, where, "value", value)
    (finding,) = found(run(replace(data, esios_raw=esios), D, D, tmp_path), "R-09")
    assert finding.series == f"esios_{indicator}"


# T-58, R-10
def test_r10_unusual_demand_is_a_warning(tmp_path: Path) -> None:
    data = clean_data(D, D)
    where = (pl.col("indicator") == DEMAND) & at(D, 10)
    esios = set_value(data.esios_raw, where, "value", 55_000.0)
    findings = run(replace(data, esios_raw=esios), D, D, tmp_path)
    assert [(f.rule, f.level) for f in findings] == [("R-10", Level.WARNING)]


# T-06, R-11: 01:00 UTC is 02:00 in Madrid in March.
def test_r11_sun_at_night_is_a_warning(tmp_path: Path) -> None:
    data = clean_data(D, D)
    where = pl.col("indicator").is_in([SOLAR]) & at(D, 1)
    esios = set_value(data.esios_raw, where, "value", 500.0)
    esios = set_value(
        esios, (pl.col("indicator") == WIND_SOLAR) & at(D, 1), "value", 8500.0
    )  # keep R-12 quiet
    findings = run(replace(data, esios_raw=esios), D, D, tmp_path)
    assert [(f.rule, f.level) for f in findings] == [("R-11", Level.WARNING)]


# T-58, R-12
@pytest.mark.parametrize(("offset", "warns"), [(5.0, True), (0.5, False)])
def test_r12_wind_plus_solar_is_their_sum(offset: float, warns: bool, tmp_path: Path) -> None:
    data = clean_data(D, D)
    where = (pl.col("indicator") == WIND_SOLAR) & at(D, 12)
    esios = data.esios_raw.with_columns(
        value=pl.when(where).then(pl.col("value") + offset).otherwise(pl.col("value"))
    )
    assert bool(found(run(replace(data, esios_raw=esios), D, D, tmp_path), "R-12")) is warns


# T-03, R-13: a warning above 0.01 EUR/MWh; periods missing in ESIOS are not a failure.
@pytest.mark.parametrize(("offset", "warns"), [(0.02, True), (0.005, False)])
def test_r13_omie_equals_esios(offset: float, warns: bool, tmp_path: Path) -> None:
    data = clean_data(D, D)
    where = (pl.col("indicator") == PRICE) & at(D, 12)
    esios = data.esios_raw.with_columns(
        value=pl.when(where).then(pl.col("value") + offset).otherwise(pl.col("value"))
    )
    findings = found(run(replace(data, esios_raw=esios), D, D, tmp_path), "R-13")
    assert bool(findings) is warns
    assert all(f.level is Level.WARNING for f in findings)


def test_r13_periods_missing_in_esios_are_not_a_difference(tmp_path: Path) -> None:
    data = clean_data(D, D)
    esios = data.esios_raw.filter(~((pl.col("indicator") == PRICE) & at(D, 12)))
    findings = run(replace(data, esios_raw=esios), D, D, tmp_path)
    assert not found(findings, "R-13")
    assert [f.rule for f in findings] == ["R-01"]  # the count catches it instead


# T-58, R-14
@pytest.mark.parametrize("price", [-1.0, 1500.0])
def test_r14_impossible_gas_price(price: float, tmp_path: Path) -> None:
    data = clean_data(D, D)
    gas = set_value(data.gas_raw, on_day(data.gas_raw, D), "last_price", price)
    (finding,) = found(run(replace(data, gas_raw=gas), D, D, tmp_path), "R-14")
    assert finding.level is Level.CRITICAL


# T-58, R-15: more than 30 % and more than 5 EUR/MWh.
@pytest.mark.parametrize(
    ("before", "after", "warns"), [(30.0, 40.0, True), (10.0, 14.0, False), (30.0, 38.0, False)]
)
def test_r15_gas_jump(before: float, after: float, warns: bool, tmp_path: Path) -> None:
    data = clean_data(D, D)
    gas = set_value(data.gas_raw, pl.col("delivery_day") < D, "last_price", before)
    gas = set_value(gas, on_day(gas, D), "last_price", after)
    findings = found(run(replace(data, gas_raw=gas), D, D, tmp_path), "R-15")
    assert bool(findings) is warns


# T-11 (no missing day), R-16: a missing gas day sets aside only the gas.
def test_r16_a_missing_day(tmp_path: Path) -> None:
    first, last = date(2026, 3, 9), date(2026, 3, 11)
    data = clean_data(first, last)
    gas = data.gas_raw.filter(~on_day(data.gas_raw, D))
    findings = run(replace(data, gas_raw=gas), first, last, tmp_path)
    assert [(f.rule, f.series, f.delivery_day) for f in findings] == [("R-16", "mibgas_gas", D)]


def test_r16_series_are_not_expected_before_they_exist(tmp_path: Path) -> None:
    day = date(2018, 6, 1)  # REE forecasts start in 2019
    data = clean_data(day, day)
    data = replace(data, esios_raw=data.esios_raw.filter(pl.col("indicator") == PRICE))
    assert run(data, day, day, tmp_path) == []


# T-58, R-17
@pytest.mark.parametrize(("shift", "warns"), [(1.0, True), (0.0, False)])
def test_r17_a_new_omie_version(shift: float, warns: bool, tmp_path: Path) -> None:
    data = clean_data(D, D)
    omie = pl.concat([data.omie_raw, omie_rows(D, version=2, shift=shift)])
    findings = run(replace(data, omie_raw=omie), D, D, tmp_path)
    assert bool(found(findings, "R-17")) is warns
    assert all(f.level is Level.WARNING for f in findings)


# T-58, R-19: a gas day without trades is a warning, not a stop.
def test_r19_gas_day_without_a_price(tmp_path: Path) -> None:
    data = clean_data(D, D)
    gas = set_value(data.gas_raw, on_day(data.gas_raw, D), "last_price", None)
    findings = run(replace(data, gas_raw=gas), D, D, tmp_path)
    assert [(f.rule, f.level) for f in findings] == [("R-19", Level.WARNING)]


# ---------------------------------------------------------------- T-262: France


def french(
    data: Data, query: str, where: pl.Expr, value: float, psr_type: str | None = None
) -> Data:
    """`data` with the French `query` (and generation type) set to `value` where `where`."""
    chosen = pl.col("query") == query
    if psr_type is not None:
        chosen &= pl.col("psr_type") == psr_type
    return replace(data, entsoe_raw=set_value(data.entsoe_raw, chosen & where, "value", value))


def rules_found(findings: list[Finding]) -> list[tuple[str, str, Level]]:
    return sorted({(f.rule, f.series, f.level) for f in findings})


# T-262, R-20 and R-21: periods per day and their grid, clock changes included.
def test_t262_r20_r21_french_periods_per_day_and_time_grid(tmp_path: Path) -> None:
    first, last = date(2026, 3, 28), date(2026, 3, 30)  # 29 Mar: 92 quarter-hours
    data = clean_data(first, last)
    assert run(data, first, last, tmp_path) == []
    short = replace(
        data,
        entsoe_raw=data.entsoe_raw.filter(
            ~((pl.col("query") == "price") & at(date(2026, 3, 29), 5, 15))
        ),
    )
    (finding,) = found(run(short, first, last, tmp_path), "R-20")
    assert (finding.series, finding.delivery_day) == ("entsoe_fr_price", date(2026, 3, 29))
    assert finding.detail == "91 periods of 15 min, expected 92"
    assert finding.level is Level.CRITICAL
    one_day = clean_data(D, D)
    shifted = one_day.entsoe_raw.with_columns(
        delivery_start=pl.when((pl.col("query") == "load_actual") & at(D, 3))
        .then(pl.col("delivery_start") + pl.duration(minutes=7))
        .otherwise(pl.col("delivery_start"))
    )
    findings = run(replace(one_day, entsoe_raw=shifted), D, D, tmp_path)
    assert rules_found(findings) == [("R-21", "entsoe_fr_load_actual", Level.CRITICAL)]


# T-262, R-20: a day of realised values still being published is not short.
def test_t262_r20_realised_values_of_today_are_not_counted_yet(tmp_path: Path) -> None:
    data = clean_data(D, D)
    noon = datetime(2026, 3, 10, 11, 0, tzinfo=UTC)
    partial = data.entsoe_raw.filter(
        ~(pl.col("query").str.ends_with("_actual") & (pl.col("delivery_start") >= noon))
    )
    today = context(replace(data, entsoe_raw=partial), D, D, tmp_path)
    assert check_rules(replace(today, now=noon + timedelta(hours=1))) == []
    done = replace(today, now=datetime(2026, 3, 11, 1, 0, tzinfo=UTC))  # day end + 2 h
    assert {f.rule for f in check_rules(done)} == {"R-20"}


# T-262, R-22: the French price inside the harmonised limits of its day (-500 to 4,000
# EUR/MWh in March 2026).
@pytest.mark.parametrize(
    ("price", "fails"), [(4500.0, True), (-550.0, True), (-450.0, False), (3900.0, False)]
)
def test_t262_r22_french_price_limits(price: float, fails: bool, tmp_path: Path) -> None:
    data = french(clean_data(D, D), "price", at(D, 12), price)
    findings = run(data, D, D, tmp_path)
    assert bool(found(findings, "R-22")) is fails
    assert all(f.rule == "R-22" for f in findings)


# T-262, R-23 and R-24: capacity, 0 included, and unusually large.
@pytest.mark.parametrize(
    ("capacity", "expected"),
    [
        (-1.0, [("R-23", "entsoe_capacity_offered_fr_es", Level.CRITICAL)]),
        (0.0, []),
        (6000.0, []),
        (7000.0, [("R-24", "entsoe_capacity_offered_fr_es", Level.WARNING)]),
    ],
)
def test_t262_r23_r24_capacity(
    capacity: float, expected: list[tuple[str, str, Level]], tmp_path: Path
) -> None:
    data = clean_data(D, D)
    where = (pl.col("direction") == "FR>ES") & at(D, 12)
    findings = run(french(data, "capacity_offered", where, capacity), D, D, tmp_path)
    assert rules_found(findings) == expected


# T-262, R-25 and R-26: French demand possible, then usual.
LOAD_CRITICAL = ("R-25", "entsoe_fr_load_forecast", Level.CRITICAL)
LOAD_WARNING = ("R-26", "entsoe_fr_load_forecast", Level.WARNING)


@pytest.mark.parametrize(
    ("demand", "expected"),
    [
        (9000.0, [LOAD_CRITICAL, LOAD_WARNING]),
        (140000.0, [LOAD_CRITICAL, LOAD_WARNING]),
        (25000.0, [LOAD_WARNING]),
        (105000.0, [LOAD_WARNING]),
        (95000.0, []),
    ],
)
def test_t262_r25_r26_french_demand(
    demand: float, expected: list[tuple[str, str, Level]], tmp_path: Path
) -> None:
    findings = run(french(clean_data(D, D), "load_forecast", at(D, 12), demand), D, D, tmp_path)
    assert rules_found(findings) == expected


# T-262, R-27: generation is never negative.
@pytest.mark.parametrize(("value", "fails"), [(-5.0, True), (0.0, False)])
def test_t262_r27_french_generation(value: float, fails: bool, tmp_path: Path) -> None:
    data = french(clean_data(D, D), "generation_actual", at(D, 12), value, psr_type="B14")
    expected = [("R-27", "entsoe_fr_nuclear_actual", Level.CRITICAL)] if fails else []
    assert rules_found(run(data, D, D, tmp_path)) == expected


# T-262, R-28: no French sun at night.
@pytest.mark.parametrize(("value", "warns"), [(80.0, True), (40.0, False)])
def test_t262_r28_french_sun_at_night(value: float, warns: bool, tmp_path: Path) -> None:
    data = french(clean_data(D, D), "wind_solar_forecast", at(D, 1), value, psr_type="B16")
    expected = [("R-28", "entsoe_fr_solar_forecast", Level.WARNING)] if warns else []
    assert rules_found(run(data, D, D, tmp_path)) == expected


# T-262, R-16: no French day missing from a series' first day.
def test_t262_r16_a_missing_french_day_and_series_that_did_not_exist(tmp_path: Path) -> None:
    first, last = date(2026, 3, 9), date(2026, 3, 11)
    data = clean_data(first, last)
    missing = (pl.col("query") == "capacity_forecast") & (pl.col("direction") == "ES>FR")
    gone = replace(data, entsoe_raw=data.entsoe_raw.filter(~(missing & on_day(data.entsoe_raw, D))))
    findings = run(gone, first, last, tmp_path)
    assert [(f.rule, f.series, f.delivery_day) for f in findings] == [
        ("R-16", "entsoe_capacity_forecast_es_fr", D)
    ]
    # Offshore wind is only expected once it exists (June and August 2023).
    early = date(2023, 5, 1)
    data = clean_data(early, early)
    offshore = pl.col("psr_type") == "B18"
    assert (
        run(replace(data, entsoe_raw=data.entsoe_raw.filter(~offshore)), early, early, tmp_path)
        == []
    )


def test_every_rule_has_a_test_here() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    untested = [r.id for r in RULES if f"_{r.id.lower().replace('-', '')}_" not in source]
    # R-18 (damaged original files) needs files on disk: tests/unit/test_quality_validate.py.
    assert untested == ["R-18"], untested
