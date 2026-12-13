"""T-141: the network runs end to end on the real validation period, both plans, and its
combinations (D-053) are what their members say. T-142: Diebold-Mariano for step 3.4: does
the network beat the naive forecasts, the best LEAR and the best LightGBM, does it add
something to the classical models, and how much of LightGBM's lead is the algorithm?

Like T-123, they read the run folders left in DATA_DIR by `make backtest` (about 2 h per
network run) and `make combine`, so they run with the network tests, outside the CI. The
test period is never run.

Reproducing a run is checked by fitting again, from scratch, two of its days with the
tuning the run stored. The network works in 32 bits, so the forecasts must agree within
1e-4 EUR/MWh rather than to the bit.
"""

import json
import random
import re
import warnings
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from electricity_battery.backtest import compare, engine
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.combine import COMBINATIONS
from electricity_battery.backtest.engine import (
    BUDGET_SECONDS,
    _Fitter,
    forecast_day,
    forecast_quantiles,
    load_data,
    prediction_rows,
)
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.ingest.tables import RawStore
from tests.network.test_real_models import (
    DATA,
    NotBetterWarning,
    _fmt,
    _run_folder,
    _table,
    active_seconds,
)

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data: make features"),
]
NETWORKS = sorted(name for name in RECIPES if name.startswith("mlp_"))
ABLATION = "lightgbm_from_2023_lear_information"
SAMPLE_DAYS = 2
TOLERANCE = 1e-4  # EUR/MWh: the network works in 32 bits
PLANS = ["fallback", "official"]


class SlowRunWarning(UserWarning):
    """A run took longer than the 2 h of D-041: a cost to review, not a wrong forecast."""


def _mae(name: str, plan: str) -> float:
    summary = json.loads((_run_folder(name, plan) / "summary.json").read_text())
    return float(summary["overall"]["mae"])


def best(family: str, plan: str) -> str:
    """The recipe of a family with the lowest validation MAE in `plan` (D-053): `lear`,
    `lightgbm` (without the ablation) or `mlp`; the refit policies of step 3.7 left out."""
    names = [
        n for n in RECIPES if n.startswith(f"{family}_") and n != ABLATION and "_refit" not in n
    ]
    return min(names, key=lambda n: _mae(n, plan))


def _check_table_row(name: str, plan: str, summary: dict[str, object]) -> None:
    overall = summary["overall"]
    assert isinstance(overall, dict)
    assert _table("## 8. Results")[name, plan] == [
        _fmt(overall["mae"]),
        _fmt(overall["rmse"]),
        _fmt(overall.get("pinball")),
        _fmt(overall.get("interval_80"), percent=True),
    ]


# T-141
@pytest.mark.filterwarnings("default::tests.network.test_real_mlp.SlowRunWarning")
@pytest.mark.parametrize("plan", PLANS)
@pytest.mark.parametrize("name", NETWORKS)
def test_t141_the_network_runs_end_to_end_on_validation_and_reproduces(
    name: str, plan: str
) -> None:
    folder = _run_folder(name, plan)
    summary = json.loads((folder / "summary.json").read_text())
    overall = summary["overall"]
    assert overall["days"] == len(VALIDATION.days())
    assert overall["coverage"] >= 0.995
    assert summary["leak_audit"]["result"] == "passed"
    assert summary["members"]["spread"]["std"] is not None  # five seeds scored (T-137)
    seconds = max(float(summary["seconds"]), active_seconds(folder))
    assert seconds > 0
    if seconds >= BUDGET_SECONDS:
        warnings.warn(
            f"{name} ({plan}) took {seconds / 3600:.1f} h, over the 2 h of D-041",
            SlowRunWarning,
            stacklevel=1,
        )
    assert not any("-test-" in p.name for p in (DATA / "backtests").iterdir())
    # Fitting two days again, with the stored tuning, gives the same forecasts.
    recipe = RECIPES[name]
    data = load_data(RawStore(DATA))
    days = VALIDATION.days()
    fitter = _Fitter(recipe, data, plan, days, folder)
    for index in sorted(random.Random(141).sample(range(len(days)), SAMPLE_DAYS)):  # noqa: S311
        day: date = days[index]
        stored = pl.read_parquet(folder / "days" / f"{day.isoformat()}.parquet")
        model = fitter.model_for(index)
        assert model is not None
        rows = prediction_rows(data, day - timedelta(days=1), plan)
        again = forecast_day(model, rows).to_numpy()
        assert np.allclose(again, stored.get_column("prediction").to_numpy(), atol=TOLERANCE)
        levels = forecast_quantiles(model, rows)
        assert levels is not None
        for c in levels.columns:
            assert np.allclose(
                levels.get_column(c).to_numpy(), stored.get_column(c).to_numpy(), atol=TOLERANCE
            ), (day, c)
    _check_table_row(name, plan, summary)


@pytest.mark.parametrize("plan", PLANS)
@pytest.mark.parametrize("name", COMBINATIONS)
def test_t141_the_combinations_are_the_mean_of_the_best_of_each_family(
    name: str, plan: str, tmp_path: Path
) -> None:
    folder = _run_folder(name, plan)
    summary = json.loads((folder / "summary.json").read_text())
    families = ["lear", "lightgbm"] + (["mlp"] if name == "combination_with_mlp" else [])
    expected = [best(f, plan) for f in families]
    assert summary["spec"]["params"]["recipes"] == expected
    assert summary["overall"]["coverage"] >= 0.995
    # Combining the members again gives the stored forecasts.
    members = [DATA / "backtests" / m for m in summary["spec"]["params"]["members"]]
    again = engine.run_combination(name, members, load_data(RawStore(DATA)), tmp_path)
    stored = pl.read_parquet(folder / "predictions.parquet")
    assert again.predictions.equals(stored)
    _check_table_row(name, plan, summary)


def _pairs(plan: str) -> list[tuple[str, str]]:
    """The comparisons of step 3.4 in `plan`: (candidate, reference)."""
    lear, gbm = best("lear", plan), best("lightgbm", plan)
    pairs = [(n, ref) for n in NETWORKS for ref in (lear, gbm)]
    pairs += [
        ("combination_with_mlp", "combination_classics"),  # does the network add something?
        ("combination_classics", gbm),  # is combining worth it without the network?
        ("combination_with_mlp", gbm),  # does anything beat the best single model?
        (ABLATION, "lightgbm_from_2023"),  # what LightGBM loses with LEAR's information
        (ABLATION, "lear_from_2023"),  # the algorithm alone, same information and window
    ]
    return pairs


def _pair_table() -> dict[tuple[str, str, str], list[str]]:
    text = (Path(__file__).resolve().parents[2] / "docs" / "backtest.md").read_text()
    part = text[text.index("### What the network adds") :]
    part = part[: part.index("\n\n", part.index("|"))]
    rows = re.findall(r"^\| `(\w+)` \| `(\w+)` \| (fallback|official) \|(.*)\|$", part, re.M)
    return {(a, b, p): [c.strip() for c in cells.split("|")] for a, b, p, cells in rows}


# T-142
@pytest.mark.filterwarnings("default::tests.network.test_real_models.NotBetterWarning")
@pytest.mark.parametrize("plan", PLANS)
def test_t142_the_comparisons_of_step_3_4_are_recorded_whoever_wins(plan: str) -> None:
    """A warning, not a failure, when a network or a combination does not beat the naive
    forecasts; every comparison is in the docs either way."""
    naive_table = _table("### Against the naive forecasts")
    for name in [*NETWORKS, *COMBINATIONS]:
        folder = _run_folder(name, plan)
        point = compare.compare_runs(folder, _run_folder("naive_daily", plan), "mae")
        spread = compare.compare_runs(folder, _run_folder("naive_quantiles", plan), "pinball")
        assert naive_table[name, plan] == [
            f"{point.p_value:.4f}",
            "yes" if point.better else "no",
            f"{spread.p_value:.4f}",
            "yes" if spread.better else "no",
        ]
        for result, against in ((point, "naive_daily"), (spread, "naive_quantiles")):
            if not result.better:
                warnings.warn(
                    f"{name} ({plan}) does not beat {against} on {result.loss} at 5 % "
                    f"(p = {result.p_value:.3f})",
                    NotBetterWarning,
                    stacklevel=1,
                )
    written = _pair_table()
    for a, b in _pairs(plan):
        mae = compare.compare_runs(_run_folder(a, plan), _run_folder(b, plan), "mae")
        pinball = compare.compare_runs(_run_folder(a, plan), _run_folder(b, plan), "pinball")
        assert written[a, b, plan] == [
            f"{mae.statistic:.2f}",
            f"{mae.p_value:.4f}",
            "yes" if mae.better else "no",
            f"{pinball.statistic:.2f}",
            f"{pinball.p_value:.4f}",
            "yes" if pinball.better else "no",
        ], (a, b, plan)
