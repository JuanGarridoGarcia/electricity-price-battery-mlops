"""T-299 to T-302: the drift of the inputs (D-088), on made-up years. Four inputs with a
season, a daily shape and noise, from 2023, as hourly rows of the feature table."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import numpy as np
import polars as pl
import pytest

from electricity_battery.features.catalogue import FEATURES
from electricity_battery.live.daily import day_periods
from electricity_battery.monitoring import drift
from electricity_battery.monitoring.metrics import WINDOWS
from electricity_battery.registry.forecaster import IDENTITY, signature_columns

FIRST, LAST = date(2023, 1, 1), date(2026, 1, 31)
SCHEMA = dict.fromkeys(("solar_fc", "demand_fc", "wind_fc", "price_lag1"), "Float64")
DAYS = [FIRST + timedelta(days=k) for k in range((LAST - FIRST).days + 1)]
WATCH = [LAST - timedelta(days=k * 11) for k in range(4)]


def values(name: str, noise: float, seed: int) -> np.ndarray:
    """Days x 24 Madrid hours of an input: every year the same season, plus noise that
    lasts a few days, as weather does. With `noise` 0 a day equals the one 364 days before."""
    rng = np.random.default_rng([seed, *name.encode()])
    n, hours = len(DAYS), np.arange(24)
    season = np.cos(2 * np.pi * ((np.arange(n) % 364) - 172) / 364)[:, None]  # 1 in June
    slow = np.zeros(n)
    for i in range(1, n):
        slow[i] = 0.7 * slow[i - 1] + rng.normal(0, noise)
    wobble = slow[:, None] + rng.normal(0, noise / 2, (n, 24))
    sun = np.clip(np.sin((hours - 7) / 13 * np.pi), 0, None) * ((hours >= 7) & (hours <= 20))
    shapes = {
        "solar_fc": sun * (12_000 + 6_000 * season) * (1 + 0.3 * wobble),
        "demand_fc": 26_000 - 1_500 * season + 4_000 * np.sin((hours - 9) / 24 * 2 * np.pi)
        + 1_200 * wobble,
        "wind_fc": np.clip(7_000 - 1_500 * season + 3_000 * wobble, 0, None),
        "price_lag1": 60 - 10 * season - 25 * sun + 10 * wobble,
    }  # fmt: skip
    return np.broadcast_to(shapes[name], (n, 24)).copy()


def rows(cubes: dict[str, np.ndarray]) -> pl.DataFrame:
    """The hourly rows of the feature table that hold `cubes`, clock changes included."""
    grid = (
        pl.concat(
            [
                pl.DataFrame({"delivery_day": d}).join(
                    pl.DataFrame({"hour": range(24)}), how="cross"
                )
                for d in DAYS
            ]
        )
        .with_columns(**{k: pl.Series(v.ravel()) for k, v in cubes.items()})
        .cast({"hour": pl.Int8})
    )
    starts = pl.datetime_range(
        day_periods(FIRST)["delivery_start"][0],
        day_periods(LAST)["delivery_start"][-1],
        interval="1h",
        eager=True,
    )
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid")
    return (
        pl.DataFrame({"delivery_start": starts})
        .with_columns(delivery_day=local.dt.date(), hour=local.dt.hour())
        .join(grid, on=["delivery_day", "hour"], how="inner")
    )


def signals(cubes: dict[str, np.ndarray], days: list[date], **kwargs: Any) -> pl.DataFrame:
    schema = kwargs.get("schema", dict.fromkeys(cubes, "Float64"))
    return drift.signals(rows(cubes), "official", schema, days)


@pytest.fixture(scope="module")
def noisy() -> dict[str, np.ndarray]:
    return {name: values(name, 0.3, 1) for name in SCHEMA}


# T-299
def test_t299_what_is_watched_is_the_champions_own_list() -> None:
    for plan, count in (("official", 24), ("fallback", 17)):
        schema = dict.fromkeys(signature_columns(plan), "Float64")
        found = drift.watched(schema)
        in_advance = {f.name for f in FEATURES if f.group in ("calendar", "regime")}
        assert set(found) == set(schema) - set(IDENTITY) - in_advance
        assert len(found) == count
        assert {"price_lag1", "gas_price", "demand_fc_lag1"} <= set(found)
        # An input of France or Portugal that joins the model is watched on its own, known
        # to the feature list or not; one that leaves is not watched any more.
        joined = drift.watched({**schema, "price_pt_lag1": "Float64", "fr_nuclear": "Float64"})
        assert set(joined) - set(found) == {"price_pt_lag1", "fr_nuclear"}
        left = {name: kind for name, kind in schema.items() if name != "gas_price"}
        assert set(found) - set(drift.watched(left)) == {"gas_price"}


# T-299
def test_t299_a_french_input_gets_its_signals_like_any_other(
    noisy: dict[str, np.ndarray],
) -> None:
    found = signals({"fr_nuclear": noisy["wind_fc"]}, [LAST])
    assert found["input"].to_list() == ["fr_nuclear"] * 2
    assert found["group"].to_list() == ["other"] * 2
    assert found["window"].to_list() == [7, 28]
    assert found["distance"].null_count() == 0


# T-300
def test_t300_without_a_change_there_is_hardly_a_signal(noisy: dict[str, np.ndarray]) -> None:
    found = signals(noisy, WATCH)
    assert found.height == len(WATCH) * len(SCHEMA) * 2
    assert found["signal"].null_count() == 0
    assert float(found["signal"].cast(pl.Float64).mean()) <= 0.10  # type: ignore[arg-type]


# T-300
def test_t300_a_stretch_already_seen_is_at_distance_zero() -> None:
    found = signals({"wind_fc": values("wind_fc", 0.0, 1)}, [LAST])
    assert found["distance"].to_list() == pytest.approx([0.0, 0.0], abs=1e-12)
    assert not found["signal"].any()
    assert (LAST - found["alike_to"][1]).days % 364 == 0


FAULTS: dict[str, tuple[str, Callable[[np.ndarray], np.ndarray], float]] = {
    "solar at zero": ("solar_fc", lambda x: x * 0, 0.8),
    "solar three hours late": ("solar_fc", lambda x: np.roll(x, 3, axis=1), 0.8),
    "prices three times as high": ("price_lag1", lambda x: x * 3, 0.8),
    "demand flat all day": (
        "demand_fc",
        lambda x: np.repeat(x.mean(axis=1, keepdims=True), 24, axis=1),
        0.7,
    ),
}


# T-301
@pytest.mark.parametrize("fault", FAULTS)
def test_t301_an_injected_fault_is_seen(noisy: dict[str, np.ndarray], fault: str) -> None:
    """Of the same length as the window, and then, while it lasts, by one window or the
    other: the 7-day one when it appears and the 28-day one from the second week on."""
    name, change, share = FAULTS[fault]
    as_long: list[bool] = []
    lasting: list[bool] = []
    for day in WATCH:
        end = (day - FIRST).days + 1
        cubes = {}
        for age in (7, 14, 21, 28):
            cube = cubes[f"{name}_{age}"] = noisy[name].copy()
            cube[end - age : end] = change(cube[end - age : end])
        found = signals(cubes, [day])
        for age in (7, 14, 21, 28):
            of_age = found.filter(pl.col("input") == f"{name}_{age}").sort("window")
            seen = of_age["signal"].to_list()  # of 7 and of 28 days
            lasting.append(any(seen))
            if age in WINDOWS:
                as_long.append(seen[WINDOWS.index(age)])
    assert np.mean(as_long) >= share
    assert np.mean(lasting) >= share


# T-302
def test_t302_only_earlier_stretches_that_do_not_overlap_are_compared(
    noisy: dict[str, np.ndarray],
) -> None:
    day = WATCH[2]
    end = (day - FIRST).days + 1
    before = signals(noisy, [day])
    for row in before.iter_rows(named=True):
        assert row["alike_to"] <= day - timedelta(days=row["window"])
        assert (row["alike_to"] - row["alike_from"]).days + 1 == row["window"]
    # Nothing after the day matters.
    later = {k: v.copy() for k, v in noisy.items()}
    for cube in later.values():
        cube[end:] = 1e6
    assert signals(later, [day]).equals(before)


# T-302 (extension approved on 22 December 2026)
@pytest.mark.parametrize("size", [7, 28])
def test_t302_a_fault_does_not_raise_its_own_limit(noisy: dict[str, np.ndarray], size: int) -> None:
    day = LAST
    end = (day - FIRST).days + 1
    broken = noisy["price_lag1"].copy()
    broken[end - 28 : end] *= 3  # it has lasted four weeks, also for the 7-day window
    healthy, faulty = (
        signals({"price_lag1": cube}, [day]).filter(pl.col("window") == size)
        for cube in (noisy["price_lag1"], broken)
    )
    assert faulty["limit"][0] == pytest.approx(healthy["limit"][0], rel=1e-9)
    if size == 28:  # the 7-day window already has a faulty week behind it
        assert faulty["signal"][0]


# T-302
@pytest.mark.parametrize("day", [date(2025, 3, 30), date(2025, 10, 26)])
def test_t302_a_clock_change_is_not_drift(day: date) -> None:
    cubes = {name: values(name, 0.0, 1) for name in ("demand_fc", "solar_fc")}
    found = signals(cubes, [day + timedelta(days=k) for k in (0, 3)])
    assert not found["signal"].any()
    assert found["signal"].null_count() == 0


# T-302
def test_t302_with_too_much_missing_it_says_not_measurable(noisy: dict[str, np.ndarray]) -> None:
    end = (LAST - FIRST).days + 1
    cube = noisy["wind_fc"].copy()
    cube[end - 5 : end] = np.nan  # 5 of 7 days (too many) and 5 of 28 (18 %)
    found = signals({"wind_fc": cube}, [LAST])
    assert found["signal"].is_null().to_list() == [True, False]
    assert found["note"].to_list() == ["not measurable: too much data missing", ""]
    # A day the table does not reach, and an input with less than a year of history.
    unknown = signals({"wind_fc": noisy["wind_fc"]}, [LAST + timedelta(days=9)])
    assert unknown["signal"].null_count() == 2
    cube = noisy["wind_fc"].copy()
    cube[: end - 300] = np.nan
    young = signals({"wind_fc": cube}, [LAST])
    assert young["note"].to_list() == ["not measurable: not enough history"] * 2


# T-302
def test_t302_a_table_that_starts_late_or_is_empty() -> None:
    cubes = {"wind_fc": values("wind_fc", 0.0, 1)}
    short = rows(cubes).filter(pl.col("delivery_day") > LAST - timedelta(days=10))
    found = drift.signals(short, "official", {"wind_fc": "Float64"}, [LAST])
    assert found["note"].to_list() == ["not measurable: not enough history"] * 2
    assert drift.signals(short, "official", {"hour": "Int8"}, [LAST]).is_empty()
    with pytest.raises(ValueError, match="no rows"):
        drift.signals(short.clear(), "official", {"wind_fc": "Float64"}, [LAST])
