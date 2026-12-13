"""Tests of step 3.4: the quantile network (T-130 to T-138), the combination of runs (T-139)
and the LightGBM ablation (T-140). Made-up data only (T-14)."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
import torch

from electricity_battery.backtest import combine, engine, gbm, lear, mlp
from electricity_battery.backtest.engine import (
    forecast_quantiles,
    leak_audit,
    prediction_rows,
    run,
    training_rows,
)
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, check, pinball
from electricity_battery.backtest.quarters import TARGET
from electricity_battery.backtest.recipes import Expanding, Rolling
from tests.unit.model_samples import model_data

SMALL = {"layers": 2, "width": 32, "dropout": 0.1, "learning_rate": 3e-3, "weight_decay": 0.0}


def _quick(monkeypatch: pytest.MonkeyPatch, candidates: int = 2, epochs: int = 12) -> None:
    """Fewer candidates and epochs, for speed."""
    monkeypatch.setattr(mlp, "CANDIDATES", candidates)
    monkeypatch.setattr(mlp, "MAX_EPOCHS", epochs)
    monkeypatch.setattr(mlp, "PATIENCE", 5)


def _days(n: int, inputs: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Made-up days: prices that depend on the inputs, plus noise."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, inputs))
    y = x[:, :1] * np.linspace(1, 3, 24)[None, :] + rng.normal(scale=0.3, size=(n, 24))
    return x, y


# ---------------------------------------------------------------- T-130 shapes


# T-130
@pytest.mark.parametrize(("plan", "extended", "count"), [
    ("official", False, 247), ("fallback", False, 199),
    ("official", True, 303), ("fallback", True, 207),
])  # fmt: skip
def test_t130_inputs_and_outputs_have_the_declared_shapes(
    plan: str, extended: bool, count: int
) -> None:
    data = model_data(date(2024, 1, 1), date(2024, 1, 20), seed=130)
    rows = data.features.filter(pl.col("plan") == plan)
    official = plan == "official"
    names = mlp.input_names(official, extended)
    assert len(names) == count == len(set(names))
    assert names[: len(lear.input_names(official))] == lear.input_names(official)
    if extended:
        extras = names[len(lear.input_names(official)) :]
        hourly = [f"{s}_h{h:02d}" for s in mlp.HOURLY_EXTRAS for h in range(24)]
        assert extras == [*mlp.DAILY_EXTRAS, *mlp.MONTH, *(hourly if official else [])]
    frame = mlp.input_frame(rows, official, extended)
    assert set(names) <= set(frame.columns)
    assert frame.height == 20
    net = mlp.QuantileMLP(count, 2, 16, 0.1)
    out = net(torch.zeros(5, count))
    assert tuple(out.shape) == (5, 24, 7)


def test_t130_a_day_with_a_missing_input_is_not_trained_on_and_gets_no_forecast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick(monkeypatch)
    data = model_data(date(2023, 9, 1), date(2024, 1, 31), seed=131)
    recipe = mlp.Mlp("mlp_t130", Expanding(date(2023, 9, 1)), extended=False)
    train = training_rows(data, recipe, date(2024, 1, 30), "official")
    gap = date(2024, 1, 31)
    holed = data.features.with_columns(
        pl.when(pl.col("delivery_day") == gap)
        .then(None)
        .otherwise(pl.col("price_lag2"))
        .alias("price_lag2")
    )
    model = recipe.fit(train, {"settings": SMALL})
    rows = holed.filter(
        (pl.col("decision_day") == gap - timedelta(days=1)) & (pl.col("plan") == "official")
    )
    assert model.predict(rows).null_count() == rows.height
    assert forecast_quantiles(model, rows) is not None  # null levels are accepted, not NaN
    # Training drops incomplete days: a hole in the training rows changes nothing else.
    hole = train.with_columns(
        pl.when(pl.col("delivery_day") == date(2023, 12, 1)).then(None)
        .otherwise(pl.col("price_lag1")).alias("price_lag1")
    )  # fmt: skip
    frame = mlp.input_frame(hole, True, False)
    names = mlp.input_names(True, False)
    assert frame.drop_nulls([*names, *mlp.TARGETS]).height == frame.height - 1


def test_t130_the_spring_clock_change_day_gets_a_forecast_with_extended_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 23-hour day: the extra hourly inputs fill 02:00 like LEAR's (E-042)."""
    _quick(monkeypatch)
    data = model_data(date(2023, 12, 1), date(2024, 4, 2), seed=1300)
    day = date(2024, 3, 31)
    rows = data.features.filter(
        (pl.col("decision_day") == day - timedelta(days=1)) & (pl.col("plan") == "official")
    )
    assert rows.height == 23
    frame = mlp.input_frame(rows, True, True)
    names = mlp.input_names(True, True)
    assert frame.select(names).null_count().sum_horizontal().item() == 0
    for series in mlp.HOURLY_EXTRAS:
        around = (frame.item(0, f"{series}_h01") + frame.item(0, f"{series}_h03")) / 2
        assert frame.item(0, f"{series}_h02") == pytest.approx(around, abs=1e-12)
    recipe = mlp.Mlp("mlp_t130_spring", Expanding(date(2023, 12, 1)), extended=True)
    model = recipe.fit(training_rows(data, recipe, day, "official"), {"settings": SMALL})
    assert model.predict(rows).null_count() == 0


# ---------------------------------------------------------------- T-131 the pinball loss


# T-131
def test_t131_the_training_loss_is_the_pinball_loss_by_hand_and_the_scoring_one() -> None:
    rng = np.random.default_rng(131)
    actual = rng.normal(50, 20, size=(3, 24))
    levels = np.sort(rng.normal(50, 20, size=(3, 24, 7)), axis=-1)
    by_hand = 0.0
    for d in range(3):
        for h in range(24):
            for i, q in enumerate(QUANTILES):
                diff = actual[d, h] - levels[d, h, i]
                by_hand += q * diff if diff >= 0 else (q - 1) * diff
    by_hand /= 3 * 24 * 7
    loss = mlp.pinball_loss(torch.tensor(levels), torch.tensor(actual))
    assert float(loss) == pytest.approx(by_hand, abs=1e-9)
    # The scoring loss of D-043 on the same numbers, averaged the same way.
    frame = pl.DataFrame(
        {
            "actual": np.repeat(actual.ravel(), 7),
            "forecast": levels.ravel(),
            "level": np.tile(QUANTILES, 3 * 24),
        }
    )
    scored = [
        frame.filter(pl.col("level") == q).select(pinball(pl.col("forecast"), pl.col("actual"), q))
        for q in QUANTILES
    ]
    assert float(np.mean([s.to_series().mean() for s in scored])) == pytest.approx(
        by_hand, abs=1e-9
    )


# ---------------------------------------------------------------- T-132 no crossing


# T-132
def test_t132_levels_never_cross_whatever_the_weights_and_inputs() -> None:
    torch.manual_seed(132)
    for layers, width in ((1, 8), (2, 64), (3, 128)):
        net = mlp.QuantileMLP(40, layers, width, 0.2)
        for p in net.parameters():
            torch.nn.init.normal_(p, std=3.0)
        x = torch.randn(200, 40) * 1000
        out = net(x).detach()
        assert (out.diff(dim=-1) >= 0).all()
    # The mean of ordered levels is ordered.
    nets = [mlp.QuantileMLP(10, 2, 16, 0.0) for _ in range(5)]
    mean = torch.stack([n(torch.randn(30, 10)).detach() for n in nets]).mean(0)
    assert (mean.diff(dim=-1) >= 0).all()


# ---------------------------------------------------------------- T-133 it learns


# T-133
def test_t133_the_network_can_memorise_a_small_batch() -> None:
    x, y = _days(16, 10, 133)
    settings = {**SMALL, "width": 64, "dropout": 0.0, "weight_decay": 0.0, "learning_rate": 1e-2}
    torch.manual_seed(mlp.SEED)
    start = mlp.QuantileMLP(10, 2, 64, 0.0)
    tx, ty = torch.tensor(x, dtype=torch.float32), torch.tensor(y, dtype=torch.float32)
    trained = mlp.train(x, y, settings, mlp.SEED, epochs=500)
    with torch.no_grad():
        before = float(mlp.pinball_loss(start(tx), ty))
        after = float(mlp.pinball_loss(trained.net(tx), ty))
    assert after < 0.05 * before


# ---------------------------------------------------------------- T-134 seeds


# T-134
def test_t134_the_same_seed_gives_the_same_network_and_dropout_is_off_to_forecast() -> None:
    x, y = _days(120, 12, 134)
    a = mlp.train(x, y, SMALL, 7, epochs=15)
    b = mlp.train(x, y, SMALL, 7, epochs=15)
    c = mlp.train(x, y, SMALL, 8, epochs=15)
    for key, value in a.net.state_dict().items():
        assert torch.equal(value, b.net.state_dict()[key])
    assert any(not torch.equal(v, c.net.state_dict()[k]) for k, v in a.net.state_dict().items())
    tx = torch.tensor(x, dtype=torch.float32)
    a.net.eval()
    with torch.no_grad():
        first, second = a.net(tx), a.net(tx)
        assert torch.equal(first, second)
        a.net.train()
        assert not torch.equal(a.net(tx), first)  # dropout on while training
    a.net.eval()


# ---------------------------------------------------------------- T-135 early stopping


# T-135
def test_t135_early_stopping_keeps_the_best_epoch_and_stops_after_the_patience() -> None:
    x, y = _days(200, 12, 135)
    y = y + np.random.default_rng(1).normal(scale=3.0, size=y.shape)  # noisy: overfits early
    stopped = mlp.train(x, y, {**SMALL, "width": 128, "dropout": 0.0}, 3, max_epochs=300,
                        patience=10, inner_days=56)  # fmt: skip
    curve = list(stopped.curve)
    assert stopped.epochs == curve.index(min(curve)) + 1  # the first best on a tie
    assert len(curve) - stopped.epochs == 10 or len(curve) == 300
    assert len(curve) < 300  # noise: it stopped
    # The kept network is the best one: its inner loss is the minimum of the curve.
    tx, ty = (torch.tensor(a[-56:], dtype=torch.float32) for a in (x, y))
    with torch.no_grad():
        assert float(mlp.pinball_loss(stopped.net(tx), ty)) == pytest.approx(min(curve), abs=1e-6)


def test_t135_the_final_network_learns_from_the_last_days_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick(monkeypatch)
    data = model_data(date(2023, 9, 1), date(2024, 1, 31), seed=135)
    recipe = mlp.Mlp("mlp_t135", Expanding(date(2023, 9, 1)), extended=False)
    decision = date(2024, 1, 30)
    train = training_rows(data, recipe, decision, "official")
    rows = prediction_rows(data, decision, "official")
    base = recipe.fit(train, {"settings": SMALL}).predict(rows)
    recent = train.with_columns(
        pl.when(pl.col("delivery_day") > decision - timedelta(days=10))
        .then(pl.col(TARGET) + 40.0)
        .otherwise(pl.col(TARGET))
    )
    assert not recipe.fit(recent, {"settings": SMALL}).predict(rows).equals(base)


# ---------------------------------------------------------------- T-136 tuning


# T-136
def test_t136_twelve_candidates_drawn_with_a_fixed_seed_from_the_grid() -> None:
    drawn = mlp.candidates()
    assert len(drawn) == 12
    assert len({tuple(sorted(c.items())) for c in drawn}) == 12
    for settings in drawn:
        assert settings.keys() == mlp.GRID.keys()
        assert all(settings[k] in mlp.GRID[k] for k in settings)
    assert mlp.candidates() == drawn
    assert mlp.candidates(seed=1) != drawn


def test_t136_tuning_scores_each_candidate_on_the_last_56_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick(monkeypatch, candidates=3)
    seen: list[tuple[int, int, int]] = []
    real = mlp.train

    def spy(x: np.ndarray, y: np.ndarray, settings: Any, seed: int, **kw: Any) -> mlp.Trained:
        seen.append((x.shape[0], seed, kw.get("inner_days", 56)))
        return real(x, y, settings, seed, **kw)

    monkeypatch.setattr(mlp, "train", spy)
    x, y = _days(150, 8, 136)
    result = mlp.tune(x, y)
    assert seen == [(150, mlp.SEEDS[0], 56)] * 3  # one seed per candidate, 56 inner days
    assert result["settings"] in mlp.candidates()[:3]
    assert (result["inner_days"], result["candidates"]) == (56, 3)
    changed = y.copy()
    changed[-56:] *= 3  # only the inner days change: the score changes
    assert mlp.tune(x, changed)["inner_pinball"] != result["inner_pinball"]


def test_t136_retuning_every_91_days_and_weekly_refits_reuse_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch)
    tunes: list[int] = []
    real = mlp.tune

    def spy(x: np.ndarray, y: np.ndarray) -> dict[str, Any]:
        tunes.append(x.shape[0])
        return real(x, y)

    monkeypatch.setattr(mlp, "tune", spy)
    recipe = mlp.Mlp("mlp_t136", Expanding(date(2023, 9, 1)), extended=False, retune_every=14)
    first, last = date(2024, 1, 1), date(2024, 1, 21)
    data = model_data(date(2023, 9, 1), last, seed=136)
    result = run(recipe, data, "official", first, last, tmp_path, commit="t136", audit_days=0)
    assert len(tunes) == 2  # delivery days 0 and 14
    assert result.fits == 3  # days 0, 7 and 14
    choices = result.summary["tuning_choices"]
    assert [c["day"] for c in choices] == [first.isoformat(), (first + timedelta(14)).isoformat()]
    assert all(c["settings"] in mlp.candidates()[:2] for c in choices)
    assert mlp.Mlp("x", Expanding(date(2023, 1, 1)), extended=False).retune_every == 91


# ---------------------------------------------------------------- T-137 seeds averaged


# T-137
def test_t137_the_forecast_is_the_mean_of_five_seeds_and_each_seed_is_scored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch)
    # Quarter-hour days, so the profile of D-044 is applied too.
    data = model_data(date(2025, 6, 1), date(2025, 11, 10), seed=137)
    recipe = mlp.Mlp("mlp_t137", Expanding(date(2025, 6, 1)), extended=True, retune_every=7)
    decision = date(2025, 11, 7)
    train = training_rows(data, recipe, decision, "official")
    model = recipe.fit(train, {"settings": SMALL})
    assert len(model.nets) == 5
    assert len(model.tuning["epochs"]) == 5
    rows = prediction_rows(data, decision, "official")
    matrix = mlp.input_frame(rows, True, True)
    mean, members = model.levels(matrix)
    assert model.scaling is not None
    x = model.scaling.inputs(matrix.select(model.inputs).to_numpy().astype(float))
    by_hand = []
    with torch.no_grad():
        for net in model.nets:
            by_hand.append(
                model.scaling.back(net(torch.tensor(x, dtype=torch.float32)).numpy().astype(float))
            )
    assert np.allclose(mean, np.mean(by_hand, axis=0), atol=1e-9)
    assert np.allclose(members, np.stack([b[..., 3] for b in by_hand], axis=-1), atol=1e-9)
    levels = forecast_quantiles(model, rows)
    assert levels is not None
    assert check(levels) is None  # ordered after the mean and the profile
    assert [c for c in levels.columns if c.startswith("member_")] == list(mlp.MEMBERS)
    result = run(recipe, data, "official", date(2025, 11, 8), date(2025, 11, 10), tmp_path,
                 commit="t137", audit_days=0)  # fmt: skip
    members_summary = result.summary["members"]
    assert set(members_summary["mae"]) == set(mlp.MEMBERS)
    values = list(members_summary["mae"].values())
    assert members_summary["spread"]["min"] == min(values)
    assert members_summary["spread"]["max"] == max(values)
    assert members_summary["spread"]["std"] == pytest.approx(float(np.std(values)), abs=1e-9)


# ---------------------------------------------------------------- T-138 no leak


# T-138
@pytest.mark.parametrize("extended", [False, True])
def test_t138_both_network_recipes_pass_the_leak_audit(
    extended: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mlp, "AUDIT_MAX_EPOCHS", 4)
    data = model_data(date(2023, 10, 1), date(2024, 2, 10), seed=138)
    recipe = mlp.Mlp("mlp_t138", Expanding(date(2023, 10, 1)), extended=extended)
    days = [date(2024, 2, 1) + timedelta(days=i) for i in range(10)]
    for plan in ("official", "fallback"):
        assert leak_audit(recipe, data, plan, days, n=2)["result"] == "passed"
    # The scaling is fitted on the training days only.
    train = training_rows(data, recipe, date(2024, 2, 1), "official")
    model = recipe.fit(train, {"settings": SMALL, "max_epochs": 3})
    later = training_rows(data, recipe, date(2024, 2, 9), "official")
    other = recipe.fit(later, {"settings": SMALL, "max_epochs": 3})
    assert model.scaling is not None
    assert other.scaling is not None
    assert not np.array_equal(model.scaling.y.median, other.scaling.y.median)


# ---------------------------------------------------------------- T-139 combination


def _two_runs(tmp_path: Path) -> tuple[engine.BacktestData, Path, Path]:
    from electricity_battery.backtest.catalogue import RECIPES

    data = model_data(date(2023, 10, 1), date(2024, 3, 10), seed=139)
    first, last = date(2024, 3, 1), date(2024, 3, 5)
    naive = run(RECIPES["naive_quantiles"], data, "official", first, last, tmp_path,
                commit="t139", audit_days=2)  # fmt: skip
    small_lear = lear.Lear("lear_t139", (40,), Rolling(120))  # 40 days + 56 days of errors
    other = run(small_lear, data, "official", first, last, tmp_path, commit="t139",
                audit_days=2)  # fmt: skip
    return data, naive.folder, other.folder


# T-139
def test_t139_the_combination_is_the_mean_of_the_saved_forecasts(tmp_path: Path) -> None:
    data, a, b = _two_runs(tmp_path)
    result = engine.run_combination("combination_classics", [a, b], data, tmp_path)
    combined = result.predictions.sort("delivery_start")
    left = pl.read_parquet(a / "predictions.parquet").sort("delivery_start")
    right = pl.read_parquet(b / "predictions.parquet").sort("delivery_start")
    assert left.select(COLUMNS).null_count().sum_horizontal().item() == 0
    assert right.select(COLUMNS).null_count().sum_horizontal().item() == 0
    for c in ("prediction", *COLUMNS):
        expected = (left.get_column(c) + right.get_column(c)) / 2
        assert np.allclose(combined.get_column(c).to_numpy(), expected.to_numpy(), atol=1e-9)
    assert check(combined) is None
    spec = json.loads((result.folder / "spec.json").read_text())
    assert spec["params"]["members"] == [a.name, b.name]
    assert result.summary["leak_audit"]["result"] == "passed"
    assert result.folder.name.startswith("combination_classics-official-custom-")


def test_t139_a_missing_member_forecast_is_missing_and_mixed_runs_are_refused(
    tmp_path: Path,
) -> None:
    data, a, b = _two_runs(tmp_path)
    holed = tmp_path / "holed" / b.name
    shutil.copytree(b, holed)
    day = holed / "days" / "2024-03-02.parquet"
    frame = pl.read_parquet(day)
    gap = frame.get_column("delivery_start")[5]
    frame.with_columns(
        pl.when(pl.col("delivery_start") == gap).then(None).otherwise(pl.col("prediction"))
        .alias("prediction")
    ).write_parquet(day)  # fmt: skip
    result = engine.run_combination("combination_classics", [a, holed], data, tmp_path / "c")
    missing = result.predictions.filter(pl.col("prediction").is_null())
    assert missing.get_column("delivery_start").to_list() == [gap]
    assert result.summary["overall"]["missing_prediction"] == 1
    # Runs of different plans (or periods, or data) are refused.
    spec = json.loads((holed / "spec.json").read_text())
    spec["plan"] = "fallback"
    (holed / "spec.json").write_text(json.dumps(spec))
    with pytest.raises(combine.CombineError, match="differ in plan"):
        engine.run_combination("combination_classics", [a, holed], data, tmp_path / "d")
    with pytest.raises(combine.CombineError, match="at least two"):
        engine.run_combination("combination_classics", [a], data, tmp_path / "e")


# ---------------------------------------------------------------- T-140 ablation


# T-140
@pytest.mark.parametrize("plan", ["official", "fallback"])
def test_t140_the_ablation_uses_exactly_lears_information(plan: str) -> None:
    data = model_data(date(2024, 1, 1), date(2024, 2, 15), seed=140)
    train = training_rows(data, gbm.Gbm("x", Expanding(date(2024, 1, 1))), date(2024, 2, 14), plan)
    inputs = gbm.inputs_of(train, lear_information=True)
    expected = ["hour", "weekday", "price_lag1", "price_lag2", "price_lag3", "price_lag7",
                "demand_fc", "demand_fc_lag1", "demand_fc_lag7", "wind_solar_fc",
                "wind_solar_fc_lag1", "wind_solar_fc_lag7"]  # fmt: skip
    if plan == "fallback":
        expected = [c for c in expected if c not in ("demand_fc", "wind_solar_fc")]
    assert inputs == expected
    recipe = gbm.Gbm("lightgbm_t140", Expanding(date(2024, 1, 1)), lear_information=True)
    model = recipe.fit(train, {"settings": gbm.AUDIT_SETTINGS, "trees": dict.fromkeys(COLUMNS, 10)})
    assert all(b.feature_name() == expected for b in model.boosters)
    hourly = gbm.hourly_rows(train, inputs)
    sums = gbm.hourly_rows(train, ["wind_fc_lag1", "solar_fc_lag1"])
    assert np.allclose(
        hourly.get_column("wind_solar_fc_lag1").to_numpy(),
        (sums.get_column("wind_fc_lag1") + sums.get_column("solar_fc_lag1")).to_numpy(),
    )
    full = gbm.Gbm("lightgbm_t140_full", Expanding(date(2024, 1, 1)))
    assert recipe.params()["features"] != full.params()["features"]
