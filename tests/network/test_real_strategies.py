"""Step 4.2 on the real history (D-063, D-064): T-197 the naive is the feature table's
`price_lag1`; T-199 no strategy beats the ceiling on any day; T-201 the euros measured
before choosing; T-202 euros recomputed from stored plans; T-203 docs/strategies.md says
what the runs say. Needs the real data in DATA_DIR (`make data-pull`), so it runs with the
network tests, outside the CI (about 2 minutes)."""

import os
import re
from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.backtest.periods import DIAGNOSTIC, VALIDATION
from electricity_battery.battery import baselines
from electricity_battery.clean.table import read_clean
from electricity_battery.features.build import features
from electricity_battery.ingest.tables import RawStore

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))
DOC = Path(__file__).resolve().parents[2] / "docs" / "strategies.md"
needs_data = pytest.mark.skipif(
    not (DATA / "clean").exists(), reason="no real data here: make data-pull, make clean-data"
)


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return read_clean(RawStore(DATA)).table


@pytest.fixture(scope="module")
def runs(table: pl.DataFrame) -> dict[str, baselines.BaselineRun]:
    return {
        p.name: baselines.run_baselines(table, p.first, p.last) for p in (VALIDATION, DIAGNOSTIC)
    }


# T-197
@needs_data
def test_t197_the_real_naive_is_price_lag1(table: pl.DataFrame) -> None:
    first, last = VALIDATION.first, VALIDATION.last
    feats = features(table, first - timedelta(days=1), last - timedelta(days=1), ("official",))
    actual = baselines.actual_prices(table, first, last)
    naive = baselines.recent_mean_prices(table, actual, "official", 1)
    joined = naive.join(feats.select("delivery_start", "price_lag1"), on="delivery_start")
    assert joined.height == actual.height
    assert (joined["price"] - joined["price_lag1"]).abs().max() == pytest.approx(0.0)


# T-199
@needs_data
def test_t199_no_strategy_beats_the_ceiling_on_a_real_day(
    runs: dict[str, baselines.BaselineRun],
) -> None:
    for name, run in runs.items():
        assert run.days.height == len(baselines.STRATEGIES) * len(
            (VALIDATION if name == "validation" else DIAGNOSTIC).days()
        )
        assert (run.days["euros"] <= run.days["max_euros"] + 1e-6).all(), name
    assert runs["diagnostic"].use == "diagnostic only, never to choose"


def summary(run: baselines.BaselineRun) -> dict[str, dict[str, float]]:
    return {r["strategy"]: r for r in run.summary.iter_rows(named=True)}


# T-201
@needs_data
def test_t201_the_validation_euros_measured_before_choosing(
    runs: dict[str, baselines.BaselineRun],
) -> None:
    got = summary(runs["validation"])
    assert got["perfect_foresight"]["euros_per_day"] == pytest.approx(157.3, abs=0.05)
    assert got["fixed_rule"]["euros_per_day"] == pytest.approx(133.3, rel=0.02)
    assert got["naive"]["euros_per_day"] == pytest.approx(132.3, rel=0.02)


# T-202
@needs_data
def test_t202_real_plans_give_back_their_euros(runs: dict[str, baselines.BaselineRun]) -> None:
    run = runs["validation"]
    again = baselines.resettle(run.plans)
    joined = run.days.join(again, on=["strategy", "delivery_day"], suffix="_again")
    assert joined.height == run.days.height
    assert (joined["euros"] - joined["euros_again"]).abs().to_numpy().max() < 0.005


def doc_table(heading: str) -> dict[str, list[str]]:
    text = DOC.read_text(encoding="utf-8")
    section = text.split(heading, 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        found = re.match(r"\| `(\w+)` \| (.+) \|$", line)
        if found:
            rows[found.group(1)] = [c.strip() for c in found.group(2).split("|")]
    return rows


# T-203
@needs_data
def test_t203_the_docs_table_says_what_the_runs_say(
    runs: dict[str, baselines.BaselineRun],
) -> None:
    for name, heading in (("validation", "### Validation"), ("diagnostic", "### Diagnostic")):
        rows = doc_table(heading)
        assert sorted(rows) == sorted(baselines.STRATEGIES), name
        for strategy, row in summary(runs[name]).items():
            expected = [
                str(row["days"]),
                f"{row['euros_per_day']:.2f}",
                f"{100 * row['capture_rate']:.1f} %",
                f"{row['cycles_per_day']:.2f}",
                f"{100 * row['losing_days']:.1f} %",
                f"{row['worst_day']:.2f}",
            ]
            assert rows[strategy] == expected, (name, strategy)
