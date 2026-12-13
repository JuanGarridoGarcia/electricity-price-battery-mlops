"""T-123: LEAR and LightGBM run end to end on the real validation period, both plans. T-124:
do they beat the naive forecasts by more than noise (Diebold-Mariano at 5 %)?

They read the run folders that `make backtest RECIPE=<recipe> PERIOD=validation` left in
DATA_DIR (each takes 10 to 60 minutes per plan), so they run with the network tests,
outside the CI, after those runs. The test period is never run.

Two runs giving the same metrics (T-123) is checked by fitting again, from scratch, a sample
of days of each run, with the tuning the run stored: their forecasts must be the same to
the bit. Every metric is a fixed function of the forecasts, so equal forecasts give equal
metrics without spending hours on a second run.
"""

import itertools
import json
import os
import random
import re
import warnings
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import compare
from electricity_battery.backtest.catalogue import RECIPES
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

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOCS = Path(__file__).resolve().parents[2] / "docs" / "backtest.md"
# The refit policies of step 3.7 have their own table and test (T-185).
MODELS = sorted(n for n in RECIPES if n.startswith(("lear_", "lightgbm_")) and "_refit" not in n)
SAMPLE_DAYS = 3


class NotBetterWarning(UserWarning):
    """A model did not beat the naive forecast by more than noise: a result, not a bug."""


def _run_folder(name: str, plan: str) -> Path:
    try:
        return compare.latest_run(DATA / "backtests", name, plan, VALIDATION.name)
    except compare.CompareError:
        pytest.skip(f"no validation run of {name} ({plan}): make backtest RECIPE={name}")


def active_seconds(folder: Path) -> float:
    """The time a run spent forecasting, from the times its day files were written: the
    gaps between them, leaving out any over 10 minutes (the machine stopped and the run was
    resumed; `summary.json` of runs made before the fix of E-033 counts only their last part)."""
    times = sorted(p.stat().st_mtime for p in (folder / "days").glob("*.parquet"))
    return sum(b - a for a, b in itertools.pairwise(times) if b - a <= 600)


def _table(header: str) -> dict[tuple[str, str], list[str]]:
    """The rows of the table of docs/backtest.md that follows `header`."""
    text = DOCS.read_text()
    part = text[text.index(header) :]
    part = part[: part.index("\n\n", part.index("|"))]
    rows = re.findall(r"^\| `(\w+)` \| (fallback|official) \|(.*)\|$", part, re.M)
    return {(r, p): [c.strip() for c in cells.split("|")] for r, p, cells in rows}


def _fmt(value: object, percent: bool = False) -> str:
    if value is None:
        return "-"
    return f"{float(value):.1%}" if percent else f"{float(value):.2f}"  # type: ignore[arg-type]


# T-123
@pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data here: make features")
@pytest.mark.parametrize("plan", ["fallback", "official"])
@pytest.mark.parametrize("name", MODELS)
def test_t123_the_models_run_end_to_end_on_validation_and_reproduce(name: str, plan: str) -> None:
    folder = _run_folder(name, plan)
    summary = json.loads((folder / "summary.json").read_text())
    overall = summary["overall"]
    assert overall["days"] == len(VALIDATION.days())
    assert overall["coverage"] >= 0.995
    assert summary["leak_audit"]["result"] == "passed"
    assert summary["seconds"] < BUDGET_SECONDS
    assert active_seconds(folder) < BUDGET_SECONDS
    assert not any("-test-" in p.name for p in (DATA / "backtests").iterdir())
    # Fitting a sample of days again gives the same forecasts.
    recipe = RECIPES[name]
    data = load_data(RawStore(DATA))
    days = VALIDATION.days()
    fitter = _Fitter(recipe, data, plan, days, folder)
    for index in sorted(random.Random(123).sample(range(len(days)), SAMPLE_DAYS)):  # noqa: S311
        day: date = days[index]
        stored = pl.read_parquet(folder / "days" / f"{day.isoformat()}.parquet")
        model = fitter.model_for(index)
        assert model is not None
        rows = prediction_rows(data, day - timedelta(days=1), plan)
        again = forecast_day(model, rows)
        assert again.equals(stored.get_column("prediction")), day
        levels = forecast_quantiles(model, rows)
        assert levels is not None
        for c in levels.columns:
            assert levels.get_column(c).equals(stored.get_column(c)), (day, c)
    # The results table of docs/backtest.md says the same.
    assert _table("## 8. Results")[name, plan] == [
        _fmt(overall["mae"]),
        _fmt(overall["rmse"]),
        _fmt(overall.get("pinball")),
        _fmt(overall.get("interval_80"), percent=True),
    ]


# T-124
@pytest.mark.filterwarnings("default::tests.network.test_real_models.NotBetterWarning")
@pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data here: make features")
@pytest.mark.parametrize("plan", ["fallback", "official"])
@pytest.mark.parametrize("name", MODELS)
def test_t124_the_models_beat_the_naive_forecasts_by_more_than_noise(name: str, plan: str) -> None:
    """A warning, not a failure, when a model does not win; the docs table must record the
    verdict either way."""
    folder = _run_folder(name, plan)
    point = compare.compare_runs(folder, _run_folder("naive_daily", plan), "mae")
    spread = compare.compare_runs(folder, _run_folder("naive_quantiles", plan), "pinball")
    written = _table("### Against the naive forecasts")[name, plan]
    assert written == [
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
