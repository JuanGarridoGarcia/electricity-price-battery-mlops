"""Step 4.3: the decision backtest in euros (D-066). T-210 the euros of a forecast by hand;
T-211 euros recomputed from the stored plans; T-212 paired comparisons on the same days;
T-213 the block bootstrap's interval; T-214 the segments of D-066; T-215 days a forecast
misses; T-216 the battery scenarios; T-217 the lock of the test period. The real-data
parts (T-211, T-218, T-219) are in tests/network/test_real_euros.py."""

import json
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery import cli
from electricity_battery.backtest.periods import LockedPeriodError
from electricity_battery.battery import baselines, euros
from electricity_battery.battery.model import REFERENCE
from tests.unit.test_strategies import ZoneMadrid, periods, price_table, wobbly

FIRST, LAST = date(2025, 9, 25), date(2025, 10, 5)  # hourly days, then quarter-hours
HAND = (date(2025, 6, 10), date(2025, 6, 11))


def actual_with_hand_days(day: date, hour: int) -> float:
    """`wobbly`, except on the hand days: 50 EUR/MWh, 10 at 03:00 and 90 at 20:00."""
    if day in HAND:
        return {3: 10.0, 20: 90.0}.get(hour, 50.0)
    return wobbly(day, hour)


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    """December 2023 to April 2026 (the fixed rule needs the year before)."""
    return price_table(date(2023, 12, 1), date(2026, 4, 5), actual_with_hand_days)


def forecast(first: date, last: date, price: object) -> pl.DataFrame:
    """A forecast frame `price(day, madrid_hour)` for every period of `first` to `last`."""
    rows = []
    day = first
    while day <= last:
        for start, _ in periods(day):
            hour = start.astimezone(ZoneMadrid).hour
            rows.append((day, start, float(price(day, hour))))  # type: ignore[operator]
        day = date.fromordinal(day.toordinal() + 1)
    return pl.DataFrame(
        rows,
        schema={
            "delivery_day": pl.Date(),
            "delivery_start": pl.Datetime("us", "UTC"),
            "price": pl.Float64(),
        },
        orient="row",
    )


def euros_of(run: euros.EuroRun, strategy: str, battery: str = "reference") -> pl.DataFrame:
    return run.days.filter((pl.col("battery") == battery) & (pl.col("strategy") == strategy))


# T-210
def test_t210_the_euros_of_a_forecast_by_hand(table: pl.DataFrame) -> None:
    """The forecast says 0 at 03:00 and 100 at 20:00 (50 elsewhere): the battery buys 1 MWh
    at 03:00 and the rest of 1 / 0.88 MWh at 50, and sells 1 MWh at 20:00. At the actual
    prices: 90 - 10 - 0.13636 x 50 - 15 degradation = 58.18 EUR a day."""
    guess = forecast(*HAND, lambda d, h: {3: 0.0, 20: 100.0}.get(h, 50.0))
    run = euros.run_euros(table, *HAND, {"guess": guess}, batteries={"reference": REFERENCE})
    mine = euros_of(run, "guess")
    expected = 90 - 10 - (1 / 0.88 - 1) * 50 - 15
    assert mine["euros"].to_list() == pytest.approx([expected, expected], abs=0.005)
    assert mine["planned_euros"].to_list() == pytest.approx([100 - 0 - 6.818 - 15] * 2, abs=0.01)


# T-210
def test_t210_the_actual_prices_give_the_ceiling_and_the_naive_gives_step_4_2s_euros(
    table: pl.DataFrame,
) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    naive = baselines.recent_mean_prices(table, actual, "official", 1)
    run = euros.run_euros(
        table,
        FIRST,
        LAST,
        {"oracle": actual.select("delivery_day", "delivery_start", "price"), "naive_copy": naive},
        batteries={"reference": REFERENCE},
    )
    oracle = euros_of(run, "oracle")
    assert (oracle["euros"] - oracle["max_euros"]).abs().to_numpy().max() < 1e-6
    assert oracle["capture_rate"].to_list() == pytest.approx([1.0] * oracle.height)
    step_4_2 = baselines.run_baselines(table, FIRST, LAST).days
    for mine, theirs in (("naive_copy", "naive"), *((s, s) for s in baselines.STRATEGIES)):
        here = euros_of(run, mine).select("delivery_day", "euros")
        there = step_4_2.filter(pl.col("strategy") == theirs).select("delivery_day", "euros")
        joined = here.join(there, on="delivery_day", suffix="_4_2")
        assert joined.height == (LAST - FIRST).days + 1
        assert (joined["euros"] - joined["euros_4_2"]).abs().to_numpy().max() < 0.005


# T-211
def test_t211_stored_plans_give_back_the_euros_of_every_battery(
    table: pl.DataFrame, tmp_path: Path
) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    naive = baselines.recent_mean_prices(table, actual, "official", 1)
    shifted = naive.with_columns(pl.col("price") + 3.0)
    run = euros.run_euros(table, FIRST, LAST, {"shifted": shifted})
    tags = euros.day_tags(
        actual,
        calendar(actual),
        euros_of(run, "perfect_foresight").select("delivery_day", "max_euros"),
    )
    folder = euros.save(run, tags, tmp_path, "official", "data-test")
    again = euros.resettle(pl.read_parquet(folder / "plans.parquet"))
    keys = ["battery", "strategy", "delivery_day"]
    joined = run.days.join(again, on=keys, suffix="_again")
    assert joined.height == run.days.height == 3 * 5 * 11
    assert (joined["euros"] - joined["euros_again"]).abs().to_numpy().max() < 0.005
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["plan"] == "official"
    assert summary["days"] == 11


# T-212
def days_frame(values: dict[str, list[float]], start: date = date(2025, 1, 1)) -> pl.DataFrame:
    rows = [
        ("reference", name, date.fromordinal(start.toordinal() + i), v, 100.0)
        for name, series in values.items()
        for i, v in enumerate(series)
    ]
    return pl.DataFrame(
        rows,
        schema={
            "battery": pl.String(),
            "strategy": pl.String(),
            "delivery_day": pl.Date(),
            "euros": pl.Float64(),
            "max_euros": pl.Float64(),
        },
        orient="row",
    )


# T-212
def test_t212_identical_and_constant_differences() -> None:
    rng = np.random.default_rng(1)
    base = list(rng.normal(130, 28, 60))
    days = days_frame({"a": base, "b": base, "c": [v + 5 for v in base]})
    same = euros.paired(days, "a", "b")
    assert (same.mean, same.low, same.high) == (0.0, 0.0, 0.0)
    assert not same.clear
    plus = euros.paired(days, "c", "a")
    assert (plus.mean, plus.low, plus.high) == pytest.approx((5.0, 5.0, 5.0))
    assert plus.clear
    assert plus.days == 60


# T-212
def test_t212_only_common_days_are_compared_and_the_seed_fixes_the_interval() -> None:
    rng = np.random.default_rng(2)
    a, b = list(rng.normal(130, 28, 40)), list(rng.normal(125, 28, 40))
    days = days_frame({"a": a, "b": b}).filter(
        ~((pl.col("strategy") == "b") & (pl.col("delivery_day") == date(2025, 1, 5)))
    )
    result = euros.paired(days, "a", "b")
    assert result.days == 39
    kept = [x - y for i, (x, y) in enumerate(zip(a, b, strict=True)) if i != 4]
    assert result.mean == pytest.approx(float(np.mean(kept)))
    assert euros.paired(days, "a", "b") == result
    assert result.low < result.mean < result.high


# T-213
def test_t213_the_block_bootstrap_covers_the_true_mean() -> None:
    """200 series of 365 days, each day's difference following the one before (AR(1),
    phi 0.5, sd 28 EUR): the 95 % interval holds the true mean in 88 % to 99 % of them."""
    rng = np.random.default_rng(3)
    phi, mean, sd, n = 0.5, 4.0, 28.0, 365
    held = 0
    for k in range(200):
        noise = rng.normal(0, sd * np.sqrt(1 - phi**2), n)
        series = np.empty(n)
        series[0] = rng.normal(0, sd)
        for t in range(1, n):
            series[t] = phi * series[t - 1] + noise[t]
        low, high = euros.block_bootstrap(series + mean, draws=1000, seed=k)
        held += low <= mean <= high
    assert 0.88 <= held / 200 <= 0.99


# T-214
def calendar(actual: pl.DataFrame) -> pl.DataFrame:
    """Weekend from the Madrid day; 1 October 2025 made a national holiday for the test."""
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid")
    return actual.select(
        "delivery_start",
        weekend=local.dt.weekday() >= 6,
        holiday_national=pl.col("delivery_day") == date(2025, 10, 1),
    )


# T-214
def test_t214_every_day_falls_in_its_segments() -> None:
    first, last = date(2025, 11, 20), date(2025, 12, 4)  # autumn into winter, quarter-hours

    def prices(day: date, hour: int) -> float:
        if day == date(2025, 11, 23) and hour == 14:
            return -1.0  # a day with a price at or below 0
        if day == date(2025, 12, 2) and hour == 20:
            return 500.0  # the spike day
        return wobbly(day, hour)

    actual = baselines.actual_prices(price_table(first, last, prices), first, last)
    n = (last - first).days + 1
    ceiling = pl.DataFrame(
        {"delivery_day": [date.fromordinal(first.toordinal() + i) for i in range(n)]}
    ).with_columns(max_euros=pl.Series([float((7 * i) % n) for i in range(n)]))
    tags = euros.day_tags(actual, calendar(actual), ceiling)
    assert tags.height == n == 15
    row = {r["delivery_day"]: r for r in tags.iter_rows(named=True)}
    assert row[date(2025, 11, 30)]["season"] == "autumn 2025"
    assert row[date(2025, 12, 1)]["season"] == "winter 2025-26"
    assert not row[date(2025, 11, 22)]["working"]  # Saturday
    assert row[date(2025, 11, 24)]["working"]
    assert [d for d, r in row.items() if r["price_at_or_below_0"]] == [date(2025, 11, 23)]
    spikes = [d for d, r in row.items() if r["spike"]]
    assert len(spikes) == 2  # the top 10 % of 15 days, rounded up
    assert date(2025, 12, 2) in spikes
    assert {r["resolution_min"] for r in row.values()} == {15}
    sizes = tags["stake"].value_counts()
    assert dict(sizes.iter_rows()) == dict.fromkeys(euros.THIRDS, 5)
    by_rank = ceiling.join(tags, on="delivery_day").sort("max_euros")["stake"].to_list()
    assert by_rank == [euros.THIRDS[0]] * 5 + [euros.THIRDS[1]] * 5 + [euros.THIRDS[2]] * 5


# T-214
def test_t214_thirds_differ_by_at_most_one_day_and_small_segments_do_not_decide(
    table: pl.DataFrame,
) -> None:
    for n in (10, 11, 365):
        ceiling = pl.DataFrame(
            {
                "delivery_day": [
                    date.fromordinal(date(2025, 1, 1).toordinal() + i) for i in range(n)
                ],
                "max_euros": [float(i) for i in range(n)],
            }
        )
        days = ceiling["delivery_day"].to_list()
        actual = baselines.actual_prices(table, days[0], days[-1])
        tags = euros.day_tags(actual, calendar(actual), ceiling)
        sizes = tags["stake"].value_counts()["count"].to_list()
        assert sum(sizes) == n
        assert max(sizes) - min(sizes) <= 1
    run = euros.run_euros(table, FIRST, LAST, {}, batteries={"reference": REFERENCE})
    actual = baselines.actual_prices(table, FIRST, LAST)
    tags = euros.day_tags(
        actual,
        calendar(actual),
        euros_of(run, "perfect_foresight").select("delivery_day", "max_euros"),
    )
    segments = euros.by_segment(run.days, tags)
    assert not segments["decides"].any()  # 11 days: nothing decides
    every = segments.filter(pl.col("segment") == "all days")
    assert every["days"].to_list() == [11] * 4
    assert set(segments["segment"]) >= {"hourly days", "quarter-hour days", *euros.THIRDS}


# T-215
def test_t215_a_day_a_forecast_misses_leaves_the_comparison_for_everyone(
    table: pl.DataFrame,
) -> None:
    actual = baselines.actual_prices(table, FIRST, LAST)
    full = actual.select("delivery_day", "delivery_start", "price")
    hole = full.filter(pl.col("delivery_start") != full["delivery_start"][30])  # 26 Sept
    blank = full.with_columns(
        price=pl.when(pl.col("delivery_day") == date(2025, 10, 3)).then(None).otherwise("price")
    )
    run = euros.run_euros(
        table, FIRST, LAST, {"full": full, "hole": hole, "blank": blank},
        batteries={"reference": REFERENCE},
    )  # fmt: skip
    assert run.excluded == {"full": [], "hole": ["2025-09-26"], "blank": ["2025-10-03"]}
    counts = run.days.group_by("strategy").len()["len"].unique().to_list()
    assert counts == [9]
    assert date(2025, 9, 26) not in run.days["delivery_day"].to_list()
    with pytest.raises(euros.EuroError, match="every forecast complete"):
        euros.run_euros(table, FIRST, FIRST, {"hole": full.filter(pl.col("delivery_day") != FIRST)})


# T-216
def test_t216_more_energy_never_lowers_the_ceiling_and_tax_never_raises_it(
    table: pl.DataFrame,
) -> None:
    run = euros.run_euros(table, FIRST, LAST, {})
    ceiling = {
        b: euros_of(run, "perfect_foresight", b)["euros"].to_numpy() for b in euros.BATTERIES
    }
    assert (ceiling["four_hours"] >= ceiling["reference"] - 1e-6).all()
    assert (ceiling["taxed"] <= ceiling["reference"] + 1e-6).all()
    assert (ceiling["taxed"] < ceiling["reference"]).any()


# T-216
def test_t216_a_day_without_sales_at_a_positive_price_pays_no_tax() -> None:
    def negative(day: date, hour: int) -> float:
        if day == date(2025, 6, 10):
            return {3: -60.0, 20: -5.0}.get(hour, -20.0)  # spread 55 > degradation and losses
        return wobbly(day, hour)

    table = price_table(date(2023, 12, 1), date(2025, 6, 12), negative)
    run = euros.run_euros(table, date(2025, 6, 10), date(2025, 6, 10), {})
    plain, taxed = (
        euros_of(run, "perfect_foresight", b)["euros"][0] for b in ("reference", "taxed")
    )
    assert plain > 0
    assert taxed == pytest.approx(plain)


# T-217
def test_t217_the_test_period_is_locked(
    table: pl.DataFrame,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(LockedPeriodError, match="D-039"):
        euros.run_euros(table, date(2025, 11, 28), date(2025, 12, 2), {})
    run = euros.run_euros(table, date(2026, 1, 10), date(2026, 1, 11), {}, final=True)
    assert run.days["delivery_day"].n_unique() == 2
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "read_clean", lambda store: type("C", (), {"table": table})())
    monkeypatch.setattr("electricity_battery.cli.compare.latest_run", lambda *args: tmp_path)
    monkeypatch.setattr(
        "electricity_battery.cli.euros.forecast_prices", lambda folder: pl.DataFrame()
    )
    assert cli.main(["euros", "--period", "test"]) == 1
    assert "D-039" in capsys.readouterr().err
