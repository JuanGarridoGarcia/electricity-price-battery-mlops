"""T-158, T-161, T-167 and T-168: the model tests of step 3.6 on the real validation period.

T-158 reads the calibrated run folders of step 3.5 (seconds). T-161 and T-167 fit the three
members of the official combination again, with the tuning their runs stored, on the 8
sample days of D-057 and on Tuesday 16 September 2025 (about 2 minutes a day, mostly the
network), so the module takes about 20 minutes; it runs with the network tests, outside
the CI. The test period is never run (E-045: the weeks of the importance stop at the end of
validation). Every figure is in `docs/backtest.md` or `docs/model_card.md`.
"""

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import behaviour, engine, explain, metrics, model_tests
from electricity_battery.backtest.calibrate import WINDOWS
from electricity_battery.backtest.calibration_run import name_of
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.engine import FittedMember, load_data
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.backtest.probabilistic import COLUMNS
from electricity_battery.ingest.tables import RawStore
from tests.network.test_real_calibration import _docs_table
from tests.network.test_real_models import DATA, _fmt, _run_folder

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data: make features"),
]
PLANS = ["fallback", "official"]
CANDIDATE = "combination_with_mlp"
EXAMPLE = (date(2025, 9, 16), 21)  # Tuesday, 21:00 Madrid
MODEL_CARD = Path(__file__).resolve().parents[2] / "docs" / "model_card.md"
NAIVES = ("naive_daily", "naive_mixed")


@pytest.fixture(scope="module")
def data() -> engine.BacktestData:
    return load_data(RawStore(DATA))


def _calendar(data: engine.BacktestData, plan: str) -> pl.DataFrame:
    return engine.calendar(data, plan)


def _check(
    data: engine.BacktestData, plan: str, window: int, candidate: pl.DataFrame | None = None
) -> list[model_tests.SegmentResult]:
    """D-056 for the calibrated candidate (or `candidate`, made from it) in `plan`."""
    root = DATA / "backtests"
    references = {
        name_of(best, window): model_tests.predictions_of(_run_folder(name_of(best, window), plan))
        for best in (
            model_tests.best_recipe(root, list(RECIPES), f, plan, VALIDATION.name)
            for f in model_tests.FAMILIES
        )
    }
    own = model_tests.predictions_of(_run_folder(name_of(CANDIDATE, window), plan))
    return model_tests.check_segments(
        own if candidate is None else candidate,
        references,
        model_tests.predictions_of(_run_folder(model_tests.NAIVE, plan)),
        model_tests.predictions_of(_run_folder(model_tests.NAIVE_QUANTILES, plan)),
        _calendar(data, plan),
    )


def _broken_at_noon(plan: str, window: int) -> pl.DataFrame:
    """The candidate with its solar hours (10:00 to 17:59) taken from the naive quantiles."""
    own = model_tests.predictions_of(_run_folder(name_of(CANDIDATE, window), plan))
    naive = pl.read_parquet(_run_folder(model_tests.NAIVE_QUANTILES, plan) / "predictions.parquet")
    values = ["prediction", *COLUMNS]
    joined = own.join(
        naive.select("delivery_start", *[pl.col(c).alias(f"{c}_naive") for c in values]),
        on="delivery_start",
    )
    hour = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour()
    solar = hour.is_between(*model_tests.SOLAR)
    return (
        joined.with_columns(
            [
                pl.when(solar).then(pl.col(f"{c}_naive")).otherwise(pl.col(c)).alias(c)
                for c in values
            ]
        )
        .with_columns(error=pl.col("prediction") - pl.col("target_price"))
        .select(own.columns)
    )


def summary_row(results: list[model_tests.SegmentResult]) -> list[str]:
    deciding = [r for r in results if r.decides]
    failed = [r.segment for r in deciding if r.verdict == "fail"]
    warned = [r.segment for r in deciding if r.verdict == "warn"]
    return [
        ", ".join(failed) or "none",
        ", ".join(warned) or "none",
        "passes" if model_tests.passed(results) else "fails",
    ]


def segment_rows(results: list[model_tests.SegmentResult]) -> dict[str, list[str]]:
    return {
        r.segment: [
            str(r.days),
            _fmt(r.mae),
            "-" if r.mae_ratio is None else f"{r.mae_ratio:+.1%}",
            "-" if r.pinball_ratio is None else f"{r.pinball_ratio:+.1%}",
            _fmt(r.interval_80, percent=True),
            r.verdict + ("" if r.decides else " (does not decide)"),
        ]
        for r in results
    }


def bad_runs(data: engine.BacktestData) -> dict[str, list[model_tests.SegmentResult]]:
    """The models that must fail (official plan, 56 days): the naive daily forecast, the
    best LightGBM without calibration, and the candidate broken in the solar hours."""
    lightgbm = model_tests.best_recipe(
        DATA / "backtests", list(RECIPES), "lightgbm", "official", VALIDATION.name
    )
    return {
        model_tests.NAIVE: _check(
            data,
            "official",
            56,
            pl.read_parquet(_run_folder(model_tests.NAIVE, "official") / "predictions.parquet"),
        ),
        f"{lightgbm} (not calibrated)": _check(
            data,
            "official",
            56,
            model_tests.predictions_of(_run_folder(lightgbm, "official")).filter(
                pl.col("delivery_day").is_in(
                    model_tests.predictions_of(_run_folder(name_of(CANDIDATE, 56), "official"))
                    .get_column("delivery_day")
                    .unique()
                    .implode()
                )
            ),
        ),
        "candidate with the naive in the solar hours": _check(
            data, "official", 56, _broken_at_noon("official", 56)
        ),
    }


# T-158
@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("plan", PLANS)
def test_t158_the_candidate_passes_the_model_tests(
    data: engine.BacktestData, plan: str, window: int
) -> None:
    results = _check(data, plan, window)
    assert len(results) == 14
    assert model_tests.passed(results), [model_tests.describe(r) for r in results]
    table = _docs_table("### Model tests by segment (step 3.6)", 3)
    assert table[name_of(CANDIDATE, window), plan, str(window)] == summary_row(results)


# T-158
def test_t158_deliberately_bad_models_fail(data: engine.BacktestData) -> None:
    table = _docs_table("### Model tests by segment (step 3.6)", 3)
    for name, results in bad_runs(data).items():
        assert not model_tests.passed(results), name
        assert table[name, "official", "56"] == summary_row(results)
    segments = _docs_table("### Segments of the candidate (step 3.6)", 1)
    expected = segment_rows(_check(data, "official", 56))
    assert {k[0]: v for k, v in segments.items()} == expected


# ---------------------------------------------------------------- T-161, T-167


@pytest.fixture(scope="module")
def fitted(data: engine.BacktestData) -> dict[date, list[FittedMember]]:
    """The members of the official combination fitted for the 8 sample days of D-057 and
    the example day of D-058."""
    folder = _run_folder(CANDIDATE, "official")
    days = [*behaviour.sample_days(VALIDATION.days()), EXAMPLE[0]]
    return {d: engine.fitted_members(data, folder, d, RECIPES) for d in days}


def _sample(fitted: dict[date, list[FittedMember]]) -> dict[date, list[FittedMember]]:
    picked = behaviour.sample_days(VALIDATION.days())
    return {d: fitted[d] for d in picked}


def behaviour_rows(results: list[behaviour.BehaviourResult]) -> dict[tuple[str, str], list[str]]:
    return {
        (r.change, r.model): [
            f"{r.mean:+.2f}",
            f"{r.wrong_days} of {r.days}",
            "passes" if r.passed else "fails",
        ]
        for r in results
    }


# T-161
def test_t161_the_forecast_moves_the_way_the_market_does(
    data: engine.BacktestData, fitted: dict[date, list[FittedMember]]
) -> None:
    table = engine.behaviour_changes(data, "official", _sample(fitted))
    results = behaviour.judge(behaviour.daily_changes(table))
    models = {r.model for r in results}
    assert len(models) == 4  # three members and their mean
    for r in results:
        assert r.days == 8
        assert r.passed, r
    assert {r.change for r in results if r.model == behaviour.COMBINATION} == set(behaviour.CHANGES)
    documented = _docs_table("### Behaviour (step 3.6)", 2)
    assert documented == behaviour_rows(results)


def holiday_row(data: engine.BacktestData) -> list[str]:
    result = behaviour.holiday_check(
        model_tests.predictions_of(_run_folder(name_of(CANDIDATE, 56), "official")),
        {n: pl.read_parquet(_run_folder(n, "official") / "predictions.parquet") for n in NAIVES},
        _calendar(data, "official"),
    )
    return [
        ", ".join(d.isoformat() for d in result.days),
        _fmt(result.candidate_mae),
        *[_fmt(result.naive_mae[n]) for n in NAIVES],
        "passes" if result.passed else "fails",
    ]


# T-161
def test_t161_weekday_holidays_beat_the_naive_forecasts(data: engine.BacktestData) -> None:
    row = holiday_row(data)
    assert row[-1] == "passes"
    assert _docs_table("### Holidays (step 3.6)", 1)[(name_of(CANDIDATE, 56),)] == row


def _signed(value: float, digits: int) -> str:
    """With its sign; a value that rounds to zero is +0 (no "-0.00" from rounding noise)."""
    return f"{round(value, digits) + 0.0:+.{digits}f}"


def explanation_rows(
    mean: explain.Explanation, parts: list[explain.Explanation]
) -> dict[str, list[str]]:
    every = [*parts, mean]
    rows = {"base": [f"{e.base:.1f}" for e in every]}
    rows |= {g: [_signed(e.groups[g], 1) for e in every] for g in explain.GROUPS}
    rows["rest of the method"] = [_signed(e.gap, 2) for e in every]
    rows["forecast"] = [f"{e.prediction:.1f}" for e in every]
    return rows


# T-167
def test_t167_the_high_price_of_tuesday_at_21_is_explained(
    data: engine.BacktestData, fitted: dict[date, list[FittedMember]]
) -> None:
    day, hour = EXAMPLE
    mean, parts = engine.explain_forecast(data, "official", day, hour, fitted[day])
    saved = pl.read_parquet(_run_folder(CANDIDATE, "official") / "predictions.parquet")
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour()
    at = saved.filter((pl.col("delivery_day") == day) & (local == hour))
    assert mean.prediction == pytest.approx(at.get_column("prediction")[0], abs=1e-3)
    for e in [*parts, mean]:
        assert abs(e.gap) <= 0.01 * abs(e.prediction - e.base), e.model
    table = _docs_table("### Explanation of Tuesday 16 September 2025 at 21:00 (step 3.6)", 1)
    assert {k[0]: v for k, v in table.items()} == explanation_rows(mean, parts)


def importance_rows(table: pl.DataFrame, members: list[str]) -> dict[str, list[str]]:
    order = [behaviour.COMBINATION, *members]
    out = {}
    for family in explain.GROUPS:
        part = table.filter(pl.col("family") == family)
        value = dict(zip(part["model"], part["increase"], strict=True))
        out[family] = [_signed(value[m], 2) for m in order]
    return out


# T-167
def test_t167_the_global_importance_is_in_the_docs(
    data: engine.BacktestData, fitted: dict[date, list[FittedMember]]
) -> None:
    sample = _sample(fitted)
    table = engine.importance(data, "official", sample, VALIDATION.last)
    members = [m.name for m in next(iter(sample.values()))]
    rows = importance_rows(table, members)
    documented = _docs_table("### Permutation importance (step 3.6)", 1)
    assert {k[0]: v for k, v in documented.items()} == rows


# ---------------------------------------------------------------- T-168 the model card


SECTIONS = (
    "## Intended use",
    "## Data",
    "## Metrics by segment",
    "## Euros",
    "## Explanations",
    "## Model tests",
    "## Limits",
    "## Risks",
)


def card_rows() -> dict[tuple[str, str], list[str]]:
    """The candidate's scores on its calibrated days, by plan and window."""
    out = {}
    for plan in PLANS:
        for window in WINDOWS:
            frame = model_tests.predictions_of(_run_folder(name_of(CANDIDATE, window), plan))
            overall = metrics.summary(frame)["overall"]
            assert isinstance(overall, dict)
            out[plan, str(window)] = [
                str(overall["days"]),
                _fmt(overall["mae"]),
                _fmt(overall["pinball"]),
                _fmt(overall["interval_50"], percent=True),
                _fmt(overall["interval_80"], percent=True),
                _fmt(overall["interval_90"], percent=True),
            ]
    return out


def _card_table(header: str, key_cells: int) -> dict[tuple[str, ...], list[str]]:
    text = MODEL_CARD.read_text()
    part = text[text.index(header) :]
    part = part[: part.index("\n\n", part.index("|"))]
    lines = [line for line in part.splitlines() if line.startswith("|")]
    return {
        tuple(c.strip() for c in cells[:key_cells]): [c.strip() for c in cells[key_cells:]]
        for cells in (line.strip().strip("|").split("|") for line in lines[2:])
    }


# T-168
def test_t168_the_model_card_has_its_sections_and_the_runs_figures() -> None:
    text = MODEL_CARD.read_text()
    positions = [text.index(s) for s in SECTIONS]
    assert positions == sorted(positions)
    assert _card_table("| Plan | Window |", 2) == card_rows()
    for plan in PLANS:
        spec = json.loads((_run_folder(CANDIDATE, plan) / "spec.json").read_text())
        for recipe in spec["params"]["recipes"]:
            assert f"`{recipe}`" in text, recipe
