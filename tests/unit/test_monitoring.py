"""T-292, T-294 to T-298 and T-303 to T-305 on made-up days: the scores of a live day, their
means over 7 and 28 days, what is normal, and the health of the flow (step 6.1). The daily
flow with them inside is in `test_daily.py`; the real history in `tests/network`."""

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from electricity_battery.backtest import probabilistic
from electricity_battery.backtest.metrics import summary
from electricity_battery.battery.baselines import run_baselines
from electricity_battery.cli import main
from electricity_battery.live.daily import plan_rows
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import commands, limits, metrics, run
from electricity_battery.monitoring.health import health
from electricity_battery.monitoring.store import DRIFT, MEANS, METRICS, MonitoringStore
from electricity_battery.registry import forecaster as fc
from tests.unit import registry_samples as rs
from tests.unit.site_samples import madrid
from tests.unit.test_strategies import price_table, wobbly
from tests.unit.watch_samples import DAY, SPEC, history, limits_of_history

LEVELS = dict(zip(probabilistic.COLUMNS, (-6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0), strict=True))

# ---------------------------------------------------------------- T-292


def by_hand() -> pl.DataFrame:
    """Two hours and four quarters: prices, forecasts and levels around them."""
    start = datetime(2026, 12, 16, tzinfo=UTC)
    minutes = [60, 60, 15, 15, 15, 15]
    starts = [start + timedelta(minutes=sum(minutes[:i])) for i in range(6)]
    return pl.DataFrame(
        {
            "delivery_day": [DAY] * 6,
            "strategy": ["official"] * 6,
            "delivery_start": starts,
            "resolution_min": minutes,
            "price": [10.0, 20.0, 30.0, 30.0, 30.0, 30.0],
            "forecast": [12.0, 17.0, 30.0, 40.0, 30.0, 30.0],
        }
    ).with_columns(**{c: pl.col("forecast") + gap for c, gap in LEVELS.items()})


# T-292
def test_t292_the_scores_of_a_day_worked_out_by_hand() -> None:
    found = metrics.scores(by_hand()).row(0, named=True)
    # Errors +2 and -3 for an hour each, +10 for a quarter, 0 for three: 180 minutes.
    assert found["mae"] == pytest.approx((60 * 2 + 60 * 3 + 15 * 10) / 180)
    assert found["bias"] == pytest.approx((60 * 2 - 60 * 3 + 15 * 10) / 180)
    # The price is inside +-2 in an hour and three quarters, inside +-4 in all but one.
    assert found["held_50"] == pytest.approx(105 / 180)
    assert found["held_80"] == pytest.approx(165 / 180)
    assert found["held_90"] == pytest.approx(165 / 180)
    loss = 0.0
    for minutes, error in ((60, 2.0), (60, -3.0), (15, 10.0), (45, 0.0)):
        for level, gap in zip(probabilistic.QUANTILES, LEVELS.values(), strict=True):
            short = -(error + gap)  # price minus level
            loss += minutes * (level * short if short >= 0 else (level - 1) * short)
    assert found["pinball"] == pytest.approx(loss / 180 / 7)


# T-292
def test_t292_the_scores_are_those_of_the_backtest() -> None:
    day = by_hand()
    frame = day.rename({"price": "target_price", "forecast": "prediction"}).with_columns(
        error=pl.col("prediction") - pl.col("target_price"),
        iberian_exception=pl.lit(False),
        quarter_hour_market=pl.lit(True),
    )
    backtest: Any = summary(frame)["overall"]
    ours = metrics.scores(day).row(0, named=True)
    for here, there in {"mae": "mae", "bias": "bias", "pinball": "pinball",
                        "held_50": "interval_50", "held_80": "interval_80",
                        "held_90": "interval_90"}.items():  # fmt: skip
        assert ours[here] == pytest.approx(backtest[there], abs=1e-9), here


# T-292
# T-294
def test_a_day_with_a_missing_value_is_not_scored() -> None:
    holed = by_hand().with_columns(
        price=pl.when(pl.col("price") == 20).then(None).otherwise(pl.col("price"))
    )
    found = metrics.scores(holed).row(0, named=True)
    assert all(found[name] is None for name in metrics.SCORES)
    one_level = by_hand().with_columns(q10=pl.lit(None, pl.Float64))
    found = metrics.scores(one_level).row(0, named=True)
    assert found["pinball"] is None
    assert found["held_80"] is None
    assert found["mae"] is not None
    assert found["held_50"] is not None


# ---------------------------------------------------------------- a live state


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    """Made-up OMIE prices from December 2023 to 17 December 2026."""
    return price_table(date(2023, 12, 1), date(2026, 12, 17), wobbly)


def make_day(
    live: LiveStore, table: pl.DataFrame, day: date, used: str = "official", off: float = 5.0
) -> None:
    """What the flow saves of a day: plans, forecast, choice and evaluation. The official
    forecast is `off` EUR/MWh too high in every period."""
    base = run_baselines(table, day, day, "official")
    actual = base.plans.filter(pl.col("strategy") == "perfect_foresight")
    keys = ["delivery_day", "delivery_start", "resolution_min"]
    official = actual.select(*keys, forecast_price=pl.col("actual_price") + off)
    mean7 = base.plans.filter(pl.col("strategy") == "mean7").select(*keys, "forecast_price")
    eve = day - timedelta(days=1)
    euros = dict(zip(base.days["strategy"], base.days["euros"], strict=True))
    if used == "official":
        forecast = official.rename({"forecast_price": "prediction"}).with_columns(
            **{f"calibrated_{c}": pl.col("prediction") + gap for c, gap in LEVELS.items()}
        )
        live.save_forecast("official", day, forecast, {})
        live.save_plan("official", day, plan_rows(official), madrid(eve, 11, 2), {})
        euros["official"] = euros["perfect_foresight"]  # a level shift plans the same
    live.save_plan("safety", day, plan_rows(mean7), madrid(eve - timedelta(days=1), 16, 20), {})
    euros["safety"] = euros["mean7"]
    live.save_choice(day, {"used": used})
    rows = [{"strategy": k, "euros": v, "used": None} for k, v in euros.items()]
    rows.append({"strategy": "used", "euros": euros.get(used, 0.0), "used": used})
    live.save_evaluation(
        day,
        pl.DataFrame(rows, schema_overrides={"used": pl.String}).with_columns(
            delivery_day=pl.lit(day), max_euros=pl.lit(euros["perfect_foresight"])
        ),
        {},
    )


def row(frame: pl.DataFrame | None, strategy: str) -> dict[str, Any]:
    assert frame is not None
    return frame.filter(pl.col("strategy") == strategy).row(0, named=True)


# T-292
@pytest.mark.parametrize(
    ("day", "periods"),
    [(DAY, 96), (date(2026, 3, 29), 92), (date(2026, 10, 25), 100), (date(2025, 3, 30), 23)],
)
def test_t292_a_live_day_of_every_length(
    table: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: date, periods: int
) -> None:
    # The made-up days of the test year: only its lock is lifted here.
    monkeypatch.setattr("electricity_battery.battery.baselines.check_lock", lambda *a, **k: None)
    live = LiveStore(tmp_path)
    make_day(live, table, day)
    forecast = live.forecast("official", day)
    assert forecast is not None
    assert forecast.height == periods
    found = metrics.day_metrics(live, table, day)
    official = row(found, "official")
    assert official["mae"] == pytest.approx(5.0)
    assert official["bias"] == pytest.approx(5.0)
    assert official["held_80"] == 0.0  # +-4 around a forecast 5 too high
    assert official["held_90"] == 1.0
    base = run_baselines(table, day, day, "official")
    for name in ("mean7", "naive", "fixed_rule"):
        plan = base.plans.filter(pl.col("strategy") == name)
        error = float((plan["forecast_price"] - plan["actual_price"]).abs().mean())  # type: ignore[arg-type]
        ours = row(found, name)
        assert ours["mae"] == pytest.approx(error, abs=1e-9), name
        euros = base.days.filter(pl.col("strategy") == name)["euros"][0]
        assert ours["euros"] == pytest.approx(euros, abs=0.005), name


# ---------------------------------------------------------------- T-294


# T-294
def test_t294_a_day_without_all_its_prices_is_pending_never_zero(
    table: pl.DataFrame, tmp_path: Path
) -> None:
    live = LiveStore(tmp_path)
    assert metrics.day_metrics(live, table, DAY) is None  # not evaluated yet
    make_day(live, table, DAY)
    assert metrics.day_metrics(live, table, DAY) is not None
    none = table.filter(pl.col("delivery_day") != DAY)
    last = table.filter(pl.col("delivery_day") == DAY)["delivery_start"].max()
    for prices in (none, table.filter(pl.col("delivery_start") != last)):
        assert metrics.day_metrics(live, prices, DAY) is None
        text = run.save_metrics(tmp_path, prices, [DAY], {})
        assert f"pending {DAY}" in text
    store = MonitoringStore(tmp_path)
    assert not store.has(METRICS, DAY)
    assert not store.has(MEANS, DAY)


# T-294
def test_t294_nothing_after_a_day_changes_it(table: pl.DataFrame, tmp_path: Path) -> None:
    live = LiveStore(tmp_path)
    make_day(live, table, DAY)
    before = metrics.day_metrics(live, table, DAY)
    later = table.with_columns(
        value=pl.when(pl.col("delivery_day") > DAY).then(9999.0).otherwise(pl.col("value"))
    )
    after = metrics.day_metrics(live, later, DAY)
    assert before is not None
    assert after is not None
    # To the last digits: the fixed rule's table is a mean whose order polars does not fix.
    assert_frame_equal(after, before, abs_tol=1e-9)
    # Nor a later day its means.
    days = history(40)
    end = DAY + timedelta(days=30)
    cut = days.filter(pl.col("delivery_day") <= end)
    for size in metrics.WINDOWS:
        assert metrics.window(days, "official", end, size) == metrics.window(
            cut, "official", end, size
        )


# ---------------------------------------------------------------- T-295


# T-295
def test_t295_the_means_are_sums_over_sums() -> None:
    days = [DAY + timedelta(days=k) for k in range(7)]
    rows = []
    for k, day in enumerate(days):
        ours, other = (30.0, 20.0) if k == 0 else (1.0, 10.0)
        rows += [
            {"delivery_day": day, "strategy": "official", "mae": ours, "euros": 100.0 + k},
            {"delivery_day": day, "strategy": "mean7", "mae": other, "euros": 100.0},
        ]
    daily = pl.DataFrame(rows).with_columns(
        max_euros=pl.lit(200.0), pinball=pl.lit(2.0), held_80=pl.lit(0.8), origin=pl.lit("live")
    )
    found = metrics.window(daily, "official", days[-1], 7)
    assert found.relative_error == pytest.approx(36 / 80, abs=1e-9)
    ratios = [1.5] + [0.1] * 6
    assert found.relative_error != pytest.approx(sum(ratios) / 7, abs=1e-3)
    assert found.gain == pytest.approx(3.0, abs=1e-9)
    assert found.capture == pytest.approx(721 / 1400, abs=1e-9)
    assert found.complete
    assert found.missing == ()
    month = metrics.window(daily, "official", days[-1], 28)
    assert (month.days, month.complete, month.enough) == (7, False, False)
    assert month.relative_error == pytest.approx(36 / 80, abs=1e-9)


# T-295
def test_t295_a_missing_day_is_named_and_not_filled() -> None:
    daily = history(28)
    last = DAY + timedelta(days=27)
    gone = DAY + timedelta(days=24)
    holed = daily.filter(~((pl.col("delivery_day") == gone) & (pl.col("strategy") == "official")))
    found = metrics.window(holed, "official", last, 7)
    assert found.missing == (gone,)
    assert not found.complete
    assert found.enough  # 6 of 7
    # The benchmark's same day is left out as well: the same days for both.
    left = daily.filter(
        pl.col("delivery_day") > last - timedelta(days=7), pl.col("delivery_day") != gone
    )
    mae = {
        str(s): float(part["mae"].sum())
        for (s,), part in left.partition_by("strategy", as_dict=True).items()
    }
    assert found.relative_error == pytest.approx(mae["official"] / mae["mean7"], abs=1e-9)
    judged = metrics.judge(found, limits_of_history())
    assert "1 days missing" in judged["note"]
    assert judged["outside"] is not None
    nothing = metrics.window(pl.DataFrame(), "official", last, 7)
    assert nothing.days == 0
    assert len(nothing.missing) == 7
    assert nothing.relative_error is None


# T-295
def test_t295_live_days_never_mix_with_backtest_days() -> None:
    mixed = pl.concat([history(4, origin="backtest", first=DAY - timedelta(days=4)), history(3)])
    with pytest.raises(metrics.MonitoringError, match="mix live days with backtest"):
        metrics.window(mixed, "official", DAY + timedelta(days=2), 7)


# ---------------------------------------------------------------- T-296


# T-296
def test_t296_the_model_and_the_battery_are_judged_apart(
    table: pl.DataFrame, tmp_path: Path
) -> None:
    live = LiveStore(tmp_path)
    make_day(live, table, DAY)
    # The same day, but the battery used the safety plan: the model's scores stay.
    normal = metrics.day_metrics(live, table, DAY)
    evaluation = live.evaluation(DAY)
    assert evaluation is not None
    safety = float(row(evaluation, "safety")["euros"])
    is_used = pl.col("strategy") == "used"
    live.save_evaluation(
        DAY,
        evaluation.with_columns(
            used=pl.when(is_used).then(pl.lit("safety")).otherwise(pl.col("used")),
            euros=pl.when(is_used).then(safety).otherwise(pl.col("euros")),
        ),
        {},
    )
    found = metrics.day_metrics(live, table, DAY)
    assert row(found, "official") == row(normal, "official")
    assert row(normal, "used")["mae"] == pytest.approx(5.0)
    assert row(found, "used")["mae"] == row(found, "safety")["mae"]
    # The safety plan is the 7-day mean: ratio 1 and no gain.
    assert found is not None
    week = metrics.window(found, "used", DAY, 7)
    assert week.relative_error == pytest.approx(1.0, abs=0.01)
    assert week.gain == pytest.approx(0.0, abs=0.01)


# T-296
def test_t296_an_idle_day_counts_for_the_battery_and_not_for_the_model(
    table: pl.DataFrame, tmp_path: Path
) -> None:
    live = LiveStore(tmp_path)
    make_day(live, table, DAY, used="idle")
    found = metrics.day_metrics(live, table, DAY)
    assert found is not None
    used = row(found, "used")
    assert (used["euros"], used["mae"]) == (0.0, None)
    assert "official" not in found["strategy"].to_list()
    battery = metrics.window(found, "used", DAY, 7)
    assert battery.days == 1
    assert battery.relative_error is None
    assert battery.gain == pytest.approx(-row(found, "mean7")["euros"])
    assert metrics.window(found, "official", DAY, 7).days == 0


# ---------------------------------------------------------------- T-297


# T-297
def test_t297_the_limits_are_the_quantiles_of_the_full_windows() -> None:
    daily = history(60, seed=1, origin="backtest", first=date(2024, 12, 1))
    found = limits.limits_of(daily, "official", SPEC)
    assert (found["first"], found["last"], found["days"]) == ("2024-12-01", "2025-01-29", 60)
    assert found["recipe_spec"] == SPEC
    ours = daily.filter(pl.col("strategy") == "official")
    other = daily.filter(pl.col("strategy") == "mean7")
    for size in (7, 28):
        ratios, gains = [], []
        for k in range(60 - size + 1):
            a, b = ours[k : k + size], other[k : k + size]
            ratios.append(sum(a["mae"].to_list()) / sum(b["mae"].to_list()))
            gains.append((sum(a["euros"].to_list()) - sum(b["euros"].to_list())) / size)
        assert len(ratios) == 60 - size + 1
        held = [sum(ours["held_80"][k : k + size].to_list()) / size for k in range(60 - size + 1)]
        limit = found["windows"][str(size)]
        for values, share, given in (
            (ratios, 0.975, limit["relative_error"]),
            (gains, 0.025, limit["gain"]),
            (held, 0.025, limit["held_80"][0]),
            (held, 0.975, limit["held_80"][1]),
        ):
            place = share * (len(values) - 1)  # by hand: between two sorted values
            low, high = sorted(values)[math.floor(place)], sorted(values)[math.ceil(place)]
            expected = low + (place - math.floor(place)) * (high - low)
            assert given == pytest.approx(expected, abs=1e-9)


# T-297
def test_t297_the_limits_of_another_recipe_are_out_of_date(
    tmp_path: Path, table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = []

    def reference(
        live: LiveStore, table: pl.DataFrame, plan: str, recipe: str, window: int
    ) -> pl.DataFrame:
        assert window == 182
        if recipe != "combination_with_mlp":
            raise metrics.MonitoringError(f"0 days of history of {recipe}")
        made.append(recipe)
        return history(400, seed=1, origin="backtest", first=date(2024, 12, 1))

    monkeypatch.setattr(limits, "reference", reference)
    first, why = limits.ensure(tmp_path, table, "official", SPEC)
    assert first is not None
    assert why == ""
    again, _ = limits.ensure(tmp_path, table, "official", SPEC)
    assert again == json.loads(json.dumps(first))
    assert len(made) == 1  # made once and kept
    other = json.dumps({**json.loads(SPEC), "name": "a_new_recipe"}, sort_keys=True)
    nothing, why = limits.ensure(tmp_path, table, "official", other)
    assert nothing is None
    assert "out of date" in why
    judged = metrics.judge(
        metrics.window(history(28), "official", DAY + timedelta(days=27), 28), nothing, why
    )
    assert judged["outside"] is None
    assert "out of date" in judged["note"]
    assert judged["relative_error"] is not None  # still shown, only not judged
    assert limits.ensure(tmp_path, table, "official", None) == (None, "no champion")


def seed(live: LiveStore, table: pl.DataFrame, days: list[date], name: str) -> None:
    for day in days:
        prices = (
            table.filter(pl.col("delivery_day") == day)
            .select(
                "delivery_day", "delivery_start", "resolution_min", prediction=pl.col("value") + 3
            )
            .with_columns(**{c: pl.col("prediction") + gap for c, gap in LEVELS.items()})
        )
        live.save_forecast("official", day, prices, {"seeded_from": f"{name}-official-test-0"})


# T-297
def test_t297_the_reference_is_the_champions_own_history(
    tmp_path: Path, table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = LiveStore(tmp_path)
    days = [date(2026, 11, 20) + timedelta(days=k) for k in range(6)]  # in the test year
    seed(live, table, days, "combination_with_mlp")
    seed(live, table, [date(2026, 11, 26)], "another_recipe")
    live.save_forecast("official", DAY, live.forecast("official", days[0]), {"plan": "official"})  # type: ignore[arg-type]
    assert limits.history_days(live, "official", "combination_with_mlp") == days
    with pytest.raises(metrics.MonitoringError, match="6 days of history"):
        limits.reference(live, table, "official", "combination_with_mlp", 182)
    monkeypatch.setattr(limits, "MIN_DAYS", 5)
    found = limits.reference(live, table, "official", "combination_with_mlp", 182)
    assert set(found["origin"]) == {"backtest"}
    ours = found.filter(pl.col("strategy") == "official")
    assert ours["delivery_day"].to_list() == days
    assert ours["mae"].to_list() == pytest.approx([3.0] * 6)
    assert ours["euros"].to_list() == pytest.approx(ours["max_euros"].to_list(), abs=0.005)
    # Six days are too few to calibrate: the raw levels stay, and +-4 holds a gap of 3.
    assert ours["held_80"].to_list() == pytest.approx([1.0] * 6)
    live.forecast_path("official", days[2]).unlink()
    with pytest.raises(metrics.MonitoringError, match="days missing"):
        limits.reference(live, table, "official", "combination_with_mlp", 182)


# T-323
def test_t323_the_limits_are_fixed_for_a_recipe(
    tmp_path: Path, table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MIN_DAYS", 30)
    live = LiveStore(tmp_path)
    past = [date(2026, 9, 1) + timedelta(days=k) for k in range(35)]
    seed(live, table, past, "combination_with_mlp")
    made, why = limits.ensure(tmp_path, table, "official", SPEC)
    assert made is not None, why
    kept = {p: p.read_bytes() for p in sorted((live.root / "monitoring").rglob("*")) if p.is_file()}
    assert len(kept) == 2
    # Sixty live days with a forecast 80 EUR/MWh off: nothing moves, not even worked out anew.
    for k in range(60):
        day = past[-1] + timedelta(days=1 + k)
        prices = table.filter(pl.col("delivery_day") == day).select(
            "delivery_day", "delivery_start", "resolution_min", prediction=pl.col("value") + 80
        )
        live.save_forecast("official", day, prices, {"plan": "official"})
    assert limits.ensure(tmp_path, table, "official", SPEC) == (made, "")
    assert {p: p.read_bytes() for p in kept} == kept
    for path in kept:
        path.unlink()
    assert limits.ensure(tmp_path, table, "official", SPEC) == (made, "")
    # The same recipe fitted another day has the same specification, so the same limits.
    fits = [
        fc.fit(rs.data(), rs.RECIPE, day, rs.recipes()).describe()["recipe_spec"]
        for day in (rs.LAST - timedelta(days=3), rs.LAST - timedelta(days=2))
    ]
    assert fits[0] == fits[1]
    # Another recipe has its own, from its own history.
    other = json.dumps({**json.loads(SPEC), "name": "a_new_recipe"}, sort_keys=True)
    assert limits.ensure(tmp_path, table, "official", other)[0] is None
    for day in past:  # its history: 9 EUR/MWh off instead of 3
        path = live.forecast_path("official", day)
        rows = pl.read_parquet(path).with_columns(pl.col("prediction") + 6)
        live.save_forecast("official", day, rows, {"seeded_from": "a_new_recipe-official-test-0"})
    own, why = limits.ensure(tmp_path, table, "official", other)
    assert own is not None, why
    assert own["recipe_spec"] == other
    before, after = (w["windows"]["7"]["relative_error"] for w in (made, own))
    assert after == pytest.approx(3 * before)
    assert limits.valid(own, SPEC)[0] is None


# T-297 (extension approved on 22 December 2026)
def test_t297_only_the_reference_reads_the_test_year_and_nothing_chooses_with_it() -> None:
    source = Path(limits.__file__).parents[1]
    opened = {
        p.relative_to(source).as_posix()
        for p in source.rglob("*.py")
        if "final=True" in p.read_text(encoding="utf-8")
    }
    assert opened == {"monitoring/limits.py"}
    for folder in ("backtest", "battery", "registry", "features"):
        for path in (source / folder).rglob("*.py"):
            assert "monitoring" not in path.read_text(encoding="utf-8"), path


# ---------------------------------------------------------------- T-298


# T-298 (made-up history; the real one is in tests/network/test_real_monitoring.py)
def test_t298_a_broken_model_is_told_from_a_healthy_one() -> None:
    normal = limits_of_history()
    healthy = history(365, seed=2)
    broken = history(365, seed=2, ratio=0.95, gain=-6.0)

    def outside(daily: pl.DataFrame, size: int) -> list[bool]:
        ends = [DAY + timedelta(days=k) for k in range(size - 1, 365, 5)]
        return [
            bool(metrics.judge(metrics.window(daily, "official", e, size), normal)["outside"])
            for e in ends
        ]

    for size in metrics.WINDOWS:
        assert np.mean(outside(healthy, size)) <= 0.10
    assert np.mean(outside(broken, 28)) >= 0.75
    # From the day it breaks, the 7-day mean sees it within 10 days (median of the starts).
    waits = []
    for start in range(30, 330, 20):
        cut = DAY + timedelta(days=start)
        daily = pl.concat(
            [
                healthy.filter(pl.col("delivery_day") < cut),
                broken.filter(pl.col("delivery_day") >= cut),
            ]
        )
        seen = (
            k
            for k in range(30)
            if metrics.judge(metrics.window(daily, "official", cut + timedelta(days=k), 7), normal)[
                "outside"
            ]
        )
        waits.append(next(seen, 30) + 1)
    assert np.median(waits) <= 10


# T-298
def test_t298_the_reasons_are_said() -> None:
    normal = limits_of_history()
    end = DAY + timedelta(days=27)
    bad = metrics.judge(
        metrics.window(history(28, ratio=1.6, gain=-60), "official", end, 28), normal
    )
    assert bad["outside"]
    assert bad["note"] == "relative error above its limit; gain below its limit"
    good = metrics.judge(
        metrics.window(history(28, ratio=0.4, gain=20), "official", end, 28), normal
    )
    assert good["outside"] is False
    assert good["note"] == ""
    few = metrics.judge(
        metrics.window(history(10), "official", DAY + timedelta(days=9), 28), normal
    )
    assert few["outside"] is None
    assert few["note"] == "only 10 of 28 days"


# ---------------------------------------------------------------- T-303


# T-303
def test_t303_the_health_says_what_the_records_say(table: pl.DataFrame, tmp_path: Path) -> None:
    live = LiveStore(tmp_path)
    make_day(live, table, DAY)
    eve = (DAY - timedelta(days=1)).isoformat()
    morning = {"run_id": "a", "decision_day": eve, "slot": "morning", "problems": {},
               "download_seconds": 90.0, "compute_seconds": 330.0}  # fmt: skip
    live.save_run("a", morning)
    live.save_run("b", {"run_id": "b", "decision_day": eve, "slot": "evening", "problems": {}})
    found = health(live, [DAY, DAY + timedelta(days=1)])
    ok, none = found.rows(named=True)
    assert ok == {
        "delivery_day": DAY, "status": "ok", "used": "official", "official_in_time": True,
        "official_made_at": "11:02", "fallback_made_at": None, "morning_runs": 1,
        "evening_runs": 1, "download_minutes": 1.5, "compute_minutes": 5.5, "problems": "",
    }  # fmt: skip
    assert none["status"] == "no run"
    assert none["used"] is None
    assert none["official_in_time"] is False
    assert none["download_minutes"] is None
    live.save_run("c", {**morning, "run_id": "c", "problems": {"plan-official": "late"}})
    bad = health(live, [DAY]).row(0, named=True)
    assert (bad["status"], bad["problems"], bad["morning_runs"]) == ("problems", "plan-official", 2)


# ---------------------------------------------------------------- T-304 and T-305


# T-304
def test_t304_saving_twice_changes_nothing(table: pl.DataFrame, tmp_path: Path) -> None:
    live, store = LiveStore(tmp_path), MonitoringStore(tmp_path)
    make_day(live, table, DAY)
    assert "no champion" in run.save_metrics(tmp_path, table, [DAY], {})
    files = {p: p.read_bytes() for p in store.root.rglob("*.parquet")}
    assert len(files) == 2
    assert run.save_metrics(tmp_path, table, [DAY], {}) == "metrics of nothing new"
    assert {p: p.read_bytes() for p in store.root.rglob("*.parquet")} == files
    assert run.save_drift(tmp_path, pl.DataFrame(), [DAY], {"official": None}) == (
        "skipped: no champion"
    )
    with pytest.raises(ValueError, match="unknown kind"):
        store.path("prices", DAY)


# T-305
def test_t305_the_report_accepts_only_days_that_are_all_watched(
    table: pl.DataFrame, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    text, accepted = commands.report(tmp_path, 7)
    assert not accepted
    assert "no live day" in text
    live, store = LiveStore(tmp_path), MonitoringStore(tmp_path)
    make_day(live, table, DAY)
    run.save_metrics(tmp_path, table, [DAY], {})
    text, accepted = commands.report(tmp_path, 7)
    assert not accepted
    assert f"{DAY}: no drift" in text
    assert f"{DAY}: no run recorded" in text
    signal = {"delivery_day": DAY, "plan": "official", "window": 7, "input": "solar_fc",
              "group": "ree_forecasts", "distance": 1.2, "limit": 0.4, "signal": True,
              "mean_now": 4321.5}  # fmt: skip
    from electricity_battery.monitoring.drift import SCHEMA

    store.save(DRIFT, DAY, pl.DataFrame([signal], schema=SCHEMA))
    eve = (DAY - timedelta(days=1)).isoformat()
    live.save_run("a", {"run_id": "a", "decision_day": eve, "slot": "morning"})
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["monitor", "report", "--days", "3"]) == 0
    text = capsys.readouterr().out
    assert "Every evaluated day has been watched" in text
    assert "solar_fc" in text
    assert "4321" not in text  # the values of an input stay in the bucket (T-253)
