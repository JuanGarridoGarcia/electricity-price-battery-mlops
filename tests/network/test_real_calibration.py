"""T-153 to T-155: the calibration (D-054) and the scenarios (D-055) on the real validation
period, both plans, both windows (56 and 182 days).

Like T-141, they read the run folders that `make calibrate` leaves in DATA_DIR (about half a
minute each), so they run with the network tests, outside the CI. The calibrated recipes
are the best of each family in each plan and both combinations (as in step 3.4). The
test period is never run.

Coverage is the done-when of the playbook's step 3.5: on the calibrated days (the 29th day
on), each central interval of the official plan holds the actual price within 3 points of
its size. The fallback plan only warns: its tolerance was not measured before this test was
approved.
"""

import json
import random
import warnings
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest import calibrate, compare, engine, metrics
from electricity_battery.backtest.calibration_run import (
    CORRELATION_GAP,
    correlation_check,
    name_of,
    source_days,
)
from electricity_battery.backtest.combine import COMBINATIONS
from electricity_battery.backtest.engine import load_data
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import MADRID
from tests.network.test_real_mlp import best
from tests.network.test_real_models import DATA, DOCS, _fmt, _run_folder

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(not (DATA / "features").exists(), reason="no real data: make features"),
]
PLANS = ["fallback", "official"]
TOLERANCE_POINTS = 3.0
SIZES = (50, 80, 90)
SAMPLE_DAYS = 2
SEGMENT_RUN = ("combination_with_mlp", "official", 56)


class CoverageWarning(UserWarning):
    """An interval of the fallback plan held the price outside the tolerance."""


class ScenarioWarning(UserWarning):
    """The empirical copula did not beat independent scenarios on the energy score."""


SLOTS = ("lear", "lightgbm", "mlp", *COMBINATIONS)


def source_of(slot: str, plan: str) -> str:
    """The run calibrated for `slot` in `plan`: the best of a family, or a combination.
    Resolved inside the tests: without the real data the folders are not there."""
    return slot if slot in COMBINATIONS else best(slot, plan)


def sources(plan: str) -> list[str]:
    return [source_of(slot, plan) for slot in SLOTS]


def runs() -> list[tuple[str, str, int]]:
    """(slot, plan, window) of every calibrated run."""
    return [(slot, p, w) for p in PLANS for slot in SLOTS for w in calibrate.WINDOWS]


def calibrated_days(folder: Path) -> list[date]:
    adjustments = pl.read_parquet(folder / "adjustments.parquet")
    return adjustments.filter(pl.col("calibrated")).get_column("delivery_day").to_list()


def scores(predictions: pl.DataFrame, days: list[date]) -> dict[str, float | None]:
    """The held shares and the pinball loss of `predictions` on `days`."""
    overall = metrics.summary(predictions.filter(pl.col("delivery_day").is_in(days)))["overall"]
    assert isinstance(overall, dict)
    return overall


def calibration_row(source: str, plan: str, window: int) -> list[str]:
    """Before and after: the held share of each interval and the pinball loss."""
    folder = _run_folder(name_of(source, window), plan)
    days = calibrated_days(folder)
    before = scores(pl.read_parquet(_run_folder(source, plan) / "predictions.parquet"), days)
    after = scores(pl.read_parquet(folder / "predictions.parquet"), days)
    cells = []
    for size in SIZES:
        cells += [
            _fmt(before[f"interval_{size}"], percent=True),
            _fmt(after[f"interval_{size}"], percent=True),
        ]
    return [*cells, _fmt(before["pinball"]), _fmt(after["pinball"])]


def segment_rows() -> dict[str, list[str]]:
    """The 80 % interval and the pinball loss by segment, before and after, for one run."""
    source, plan, window = SEGMENT_RUN
    folder = _run_folder(name_of(source, window), plan)
    days = calibrated_days(folder)
    frames = {
        "before": pl.read_parquet(_run_folder(source, plan) / "predictions.parquet"),
        "after": pl.read_parquet(folder / "predictions.parquet"),
    }
    hour = pl.col("delivery_start").dt.convert_time_zone(str(MADRID)).dt.hour()
    segments: dict[str, pl.Expr] = {
        "all calibrated days": pl.lit(True),
        "solar hours (10:00 to 17:59)": hour.is_between(10, 17),
        "other hours": ~hour.is_between(10, 17),
        "price at or below 0": pl.col("target_price") <= 0,
    }
    for month in sorted({(d.year, d.month) for d in days}):
        segments[f"{month[0]}-{month[1]:02d}"] = (pl.col("delivery_day").dt.year() == month[0]) & (
            pl.col("delivery_day").dt.month() == month[1]
        )
    out = {}
    for name, mask in segments.items():
        parts = {k: scores(v.filter(mask), days) for k, v in frames.items()}
        out[name] = [
            _fmt(parts["before"]["interval_80"], percent=True),
            _fmt(parts["after"]["interval_80"], percent=True),
            _fmt(parts["before"]["pinball"]),
            _fmt(parts["after"]["pinball"]),
        ]
    return out


def scenario_row(source: str, plan: str, window: int) -> list[str]:
    folder = _run_folder(name_of(source, window), plan)
    summary = json.loads((folder / "summary.json").read_text())["scenarios"]
    methods = ("empirical_copula", "independent", "comonotone", "error_days")
    gaps = correlation_check(folder)["empirical_copula"]
    return [
        *(_fmt(summary[m]["energy"]) for m in methods),
        *(f"{summary[m]['variogram']:.0f}" for m in methods),
        _fmt(gaps["mean_gap"]),
        _fmt(gaps["consecutive_gap"]),
    ]


def energy_loss(folder: Path, method: str) -> pl.DataFrame:
    frame = pl.read_parquet(folder / "scenario_scores.parquet")
    return frame.filter(pl.col("method") == method).select(
        "delivery_day", pl.col("energy").alias("loss")
    )


def comparisons(plan: str) -> list[tuple[str, str, str, compare.DmResult]]:
    """The comparisons of step 3.5 in `plan`: (candidate, reference, loss, result)."""
    out = []
    for source in sources(plan):
        raw = _run_folder(source, plan)
        short = _run_folder(name_of(source, 56), plan)
        long = _run_folder(name_of(source, 182), plan)
        out.append(
            (name_of(source, 56), source, "pinball", compare.compare_runs(short, raw, "pinball"))
        )
        out.append(
            (name_of(source, 182), source, "pinball", compare.compare_runs(long, raw, "pinball"))
        )
        out.append(
            (
                name_of(source, 182),
                name_of(source, 56),
                "pinball",
                compare.compare_runs(long, short, "pinball"),
            )
        )
        for window, folder in ((56, short), (182, long)):
            result = compare.diebold_mariano(
                energy_loss(folder, "empirical_copula"),
                energy_loss(folder, "independent"),
                "energy",
            )
            out.append((name_of(source, window), "independent", "energy", result))
    return out


def _docs_table(header: str, key_cells: int) -> dict[tuple[str, ...], list[str]]:
    text = DOCS.read_text()
    part = text[text.index(header) :]
    part = part[: part.index("\n\n", part.index("|"))]
    lines = [line for line in part.splitlines() if line.startswith("|")]
    out = {}
    for line in lines[2:]:  # after the header and its rule
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        out[tuple(cells[:key_cells])] = cells[key_cells:]
    return out


# T-153
@pytest.mark.filterwarnings("default::tests.network.test_real_calibration.CoverageWarning")
@pytest.mark.parametrize(("slot", "plan", "window"), runs())
def test_t153_calibration_holds_the_nominal_coverage_and_reproduces(
    slot: str, plan: str, window: int
) -> None:
    source = source_of(slot, plan)
    folder = _run_folder(name_of(source, window), plan)
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["spec"]["params"]["source"] == _run_folder(source, plan).name
    assert summary["leak_audit"]["result"] == "passed"
    days = VALIDATION.days()
    assert summary["overall"]["days"] == len(days)
    calibrated = calibrated_days(folder)
    assert len(calibrated) >= 0.995 * (len(days) - calibrate.MIN_DAYS)
    after = scores(pl.read_parquet(folder / "predictions.parquet"), calibrated)
    for size in SIZES:
        gap = abs(100 * float(after[f"interval_{size}"]) - size)  # type: ignore[arg-type]
        if gap <= TOLERANCE_POINTS:
            continue
        message = f"{source} ({plan}, {window} days): the {size} % interval is {gap:.1f} points off"
        if plan == "official":
            pytest.fail(message)
        warnings.warn(message, CoverageWarning, stacklevel=1)
    assert not any("-test-" in p.name for p in (DATA / "backtests").iterdir())
    # Two days again, alone, from the saved calibrated days before them.
    data = load_data(RawStore(DATA))
    saved = source_days(_run_folder(source, plan), days)
    for day in sorted(random.Random(153).sample(calibrated, SAMPLE_DAYS)):  # noqa: S311
        worker = engine.calibrator(saved, data, plan, window)
        worker.calibrated = {
            d: pl.read_parquet(folder / "days" / f"{d.isoformat()}.parquet")
            for d in days if d < day and d >= day.replace(year=day.year - 1)
        }  # fmt: skip
        frame, _, draws, _ = worker.day(day)
        stored = pl.read_parquet(folder / "days" / f"{day.isoformat()}.parquet")
        assert frame.equals(stored)
        assert draws is not None
        assert draws.equals(pl.read_parquet(folder / "scenarios" / f"{day.isoformat()}.parquet"))
    table = _docs_table("### Calibration (step 3.5)", 3)
    assert table[name_of(source, window), source, plan] == calibration_row(source, plan, window)


def test_t153_the_coverage_by_segment_is_in_the_docs() -> None:
    table = _docs_table("### Coverage by segment (step 3.5)", 1)
    expected = segment_rows()
    assert {k[0]: v for k, v in table.items()} == expected


# T-154
@pytest.mark.filterwarnings("default::tests.network.test_real_calibration.ScenarioWarning")
@pytest.mark.parametrize(("slot", "plan", "window"), runs())
def test_t154_scenarios_keep_the_correlation_between_hours(
    slot: str, plan: str, window: int
) -> None:
    source = source_of(slot, plan)
    folder = _run_folder(name_of(source, window), plan)
    gaps = correlation_check(folder)
    assert gaps["empirical_copula"]["mean_gap"] <= CORRELATION_GAP, gaps
    assert gaps["empirical_copula"]["consecutive_gap"] <= CORRELATION_GAP, gaps
    for bad in ("independent", "comonotone"):  # the check tells bad scenarios
        assert max(gaps[bad]["mean_gap"], gaps[bad]["consecutive_gap"]) > CORRELATION_GAP, bad
    summary = json.loads((folder / "summary.json").read_text())["scenarios"]
    if summary["empirical_copula"]["energy"] >= summary["independent"]["energy"]:
        warnings.warn(
            f"{source} ({plan}, {window} days): the copula does not beat independent "
            "scenarios on the energy score",
            ScenarioWarning,
            stacklevel=1,
        )
    table = _docs_table("### Scenarios (step 3.5)", 2)
    assert table[name_of(source, window), plan] == scenario_row(source, plan, window)


# T-155
@pytest.mark.parametrize("plan", PLANS)
def test_t155_the_comparisons_of_step_3_5_are_recorded_whoever_wins(plan: str) -> None:
    table = _docs_table("### Calibration and scenario comparisons (step 3.5)", 4)
    for a, b, loss, result in comparisons(plan):
        assert table[a, b, plan, loss] == [
            f"{result.statistic:.2f}",
            f"{result.p_value:.4f}",
            "yes" if result.better else "no",
        ], (a, b, loss)
