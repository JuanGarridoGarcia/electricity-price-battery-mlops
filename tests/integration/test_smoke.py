"""The smoke test of the application image (T-286) and the runner's AWS CLI in it (T-287).

Step 5.3 (D-082): the CI runs these on the image it has just built (every pull request)
and, after a merge, on the image it has just published, pulled by its digest (APP_IMAGE).
Never real data (T-14): the recorded day is the made-up world of the daily tests.
"""

import json
import os
import shutil
import subprocess
import time
from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.tables import RawStore
from electricity_battery.live import daily
from electricity_battery.live.state import KINDS, LiveStore
from tests.integration import smoke_day
from tests.unit import live_samples as ls

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
APP_IMAGE = os.environ.get("APP_IMAGE", "electricity-battery:latest")
D = ls.DAY
TOMORROW = D + timedelta(days=1)
SMOKE_BUDGET_S = 300  # T-286: the morning inside the image, in under 5 minutes
FORECAST_TOLERANCE = 1e-6  # EUR/MWh


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("smoke") / "world"
    ls.build_world(folder, D - timedelta(days=2))
    return folder


def recorded_day(world: Path, folder: Path) -> Path:
    """The state as the morning of D finds it: the evening before has run (forecasters
    registered, the safety plan made) and every value known by 11:30 of D is stored."""
    data = ls.copy_world(world, folder)
    clock = ls.FakeClock(ls.madrid(D - timedelta(days=1), 16, 5))
    record = daily.run(ls.settings(data, clock, ls.World(clock)))
    assert not record["problems"], record["problems"]
    late = ls.FakeClock(ls.madrid(D, 11, 30))
    pipeline.load(
        RawStore(data), ls.World(late).clients(pipeline.SOURCES), D - timedelta(days=1),
        TOMORROW, now=late.now,
    )  # fmt: skip
    return data


def in_image(data: Path) -> tuple[dict[str, object], float]:
    """The same morning inside the image: no network, an unprivileged user, the tests
    mounted read-only (the registry reads the made-up forecasters back from them)."""
    start = time.monotonic()
    result = subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-e", "HOME=/tmp", "-e", "PYTHONPATH=/repo",
            "-v", f"{ROOT / 'tests'}:/repo/tests:ro",
            "-v", f"{data}:{data}",  # the same path: MLflow keeps absolute paths
            "--entrypoint", "python", APP_IMAGE, "-m", "tests.integration.smoke_day", str(data),
        ],
        capture_output=True, text=True, check=False, timeout=2 * SMOKE_BUDGET_S,
    )  # fmt: skip
    seconds = time.monotonic() - start
    assert result.returncode == 0, result.stderr[-3000:]
    summary: dict[str, object] = json.loads(result.stdout.strip().splitlines()[-1])
    return summary, seconds


def numbers(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.select(pl.col(pl.Float32, pl.Float64))


# ---------------------------------------------------------------- T-286


# T-286
def test_the_image_makes_the_forecast_of_a_recorded_day(world: Path, tmp_path: Path) -> None:
    assert (smoke_day.DAY, smoke_day.FIRST) == (ls.DAY, ls.FIRST)
    assert smoke_day.PAIRS == ls.PAIRS
    outside = recorded_day(world, tmp_path / "outside")
    inside = recorded_day(world, tmp_path / "inside")
    expected = smoke_day.morning(outside)
    got, seconds = in_image(inside)

    assert seconds < SMOKE_BUDGET_S
    for summary in (expected, got):
        assert not summary["problems"], summary["problems"]
        assert "failed" not in dict(summary["steps"]).values()  # type: ignore[call-overload]
        assert (summary["plan_used"] or {})["used"] == "official"  # type: ignore[index]
    there, here = LiveStore(inside), LiveStore(outside)
    for plan in ("official", "fallback"):
        made, wanted = there.forecast(plan, TOMORROW), here.forecast(plan, TOMORROW)
        assert made is not None, plan
        assert wanted is not None, plan
        assert made.height == wanted.height == 96
        difference = (numbers(made) - numbers(wanted)).select(pl.all().abs().max()).row(0)
        assert max(difference) <= FORECAST_TOLERANCE, (plan, difference)
    for kind in KINDS:
        made_plan, wanted_plan = there.plan(kind, TOMORROW), here.plan(kind, TOMORROW)
        assert made_plan is not None, kind
        assert wanted_plan is not None, kind
        assert made_plan.rows.columns == wanted_plan.rows.columns, kind
        gaps = (numbers(made_plan.rows) - numbers(wanted_plan.rows)).select(pl.all().abs().max())
        assert max(gaps.row(0), default=0.0) <= FORECAST_TOLERANCE, (kind, gaps)


# ---------------------------------------------------------------- T-287


# T-287
@pytest.mark.skipif(shutil.which("aws") is None, reason="no AWS CLI here (the runners have one)")
def test_the_runners_aws_cli_runs_in_the_image() -> None:
    # The daily flow lends the image the runner's AWS CLI, read-only, as the workflow does.
    found = shutil.which("aws")
    assert found is not None
    folder = Path(found).resolve().parent
    result = subprocess.run(
        [
            "docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
            "-e", "HOME=/tmp", "-v", f"{folder}:{folder}:ro",
            "--entrypoint", f"{folder}/aws", APP_IMAGE, "--version",
        ],
        capture_output=True, text=True, check=False, timeout=120,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("aws-cli/2."), result.stdout
