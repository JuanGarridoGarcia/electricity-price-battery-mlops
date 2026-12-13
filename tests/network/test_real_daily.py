"""T-244 and T-255: the daily flow (step 5.1) on real days of the validation period.

The registry starts as the backtest left it on decision day 21 November 2025 (the champion's
members as its runs fitted them, as in T-182) and the calibration history is seeded from the
backtest runs (`daily seed`). Then the flow runs as it would have, with a replayed clock and
no downloads:

- the evening of the 21st fits the versions of decision day 22 (T-255): LEAR is fitted again
  and, in the official plan, LightGBM and the network too (their weekly day). Each version
  forecasts what the backtest forecast for the 23rd, within 1e-6 EUR/MWh;
- the morning of the 22nd judges those versions and makes both plans (T-244): the forecast
  and its calibrated levels are the calibrated backtest run's, within 1e-6 EUR/MWh, and the
  plan earns what step 4.3 measured for the combination, to the cent.

Needs the real data and the validation runs in DATA_DIR, so it runs with the network tests,
outside the CI (about 6 minutes). The test period is never touched.
"""

import json
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from electricity_battery.backtest import engine
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.periods import VALIDATION
from electricity_battery.battery.optimiser import plan_days
from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.live import commands, daily, slots
from electricity_battery.live.clock import ReplayClock
from electricity_battery.live.state import LiveStore
from electricity_battery.registry import forecaster as fc
from electricity_battery.registry.store import CHAMPION, Registry, auto_promote
from tests.network.test_real_models import DATA

pytestmark = pytest.mark.network

DECISION = date(2025, 11, 22)  # its versions are fitted the evening before
DELIVERY = DECISION + timedelta(days=1)
LEVELS = ["q05", "q10", "q25", "q50", "q75", "q90", "q95"]
TOLERANCE = 1e-6
CENT = 0.005
COPIED = ("landing", "raw", "quality", "clean", "features")


def _at(day: date, hour: int, minute: int) -> ReplayClock:
    return ReplayClock(datetime(day.year, day.month, day.day, hour, minute, tzinfo=MADRID))


def _spec(folder: Path) -> dict[str, Any]:
    spec: dict[str, Any] = json.loads((folder / "spec.json").read_text())
    return spec


def _champion_run(plan: str, calibrated: bool = False) -> Path:
    """The validation run of the champion's own members (copied folders lose their times,
    so "the newest run" may be an older one with other members, E-065)."""
    recipe = fc.FORECASTERS[plan]
    runs = DATA / "backtests"
    found = [
        f
        for f in runs.glob(f"{recipe.name}-{plan}-validation-*")
        if _spec(f)["params"].get("recipes") == list(recipe.members)
    ]
    if len(found) != 1:
        pytest.skip(f"no single validation run of {recipe.name} ({plan}): {found}")
    if not calibrated:
        return found[0]
    name = f"{recipe.name}_calibrated_w182"
    sources = [
        f
        for f in runs.glob(f"{name}-{plan}-validation-*")
        if _spec(f)["params"].get("source") == found[0].name
    ]
    if len(sources) != 1:
        pytest.skip(f"no single calibrated run of {found[0].name}")
    return sources[0]


def _gap(a: pl.DataFrame, b: pl.DataFrame, pairs: list[tuple[str, str]]) -> float:
    joined = a.join(b, on="delivery_start", suffix="_run")
    assert joined.height == a.height == b.height
    return max(float((joined[x] - joined[f"{y}_run"]).abs().max()) for x, y in pairs)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def flow(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    if not (DATA / "features").exists():
        pytest.skip("no real data here: make features")
    assert DECISION in VALIDATION.days()
    assert DELIVERY in VALIDATION.days()
    folder = tmp_path_factory.mktemp("daily") / "data"
    for name in COPIED:
        if (DATA / name).exists():
            shutil.copytree(DATA / name, folder / name)
    data = engine.load_data(RawStore(folder))
    reg = Registry(folder, actor="test")
    first = DECISION - timedelta(days=1)
    for plan, recipe in fc.FORECASTERS.items():
        combination = _champion_run(plan)
        members = engine.fitted_members(data, combination, first + timedelta(days=1), RECIPES)
        rows = engine.prediction_rows(data, first, plan)
        version = reg.register(
            fc.from_members(recipe, first, members, rows), data_version=data.version, commit="test"
        )
        auto_promote(reg, plan, version, rows)
    seeded = commands.seed(LiveStore(folder), DATA / "backtests")
    records = {}
    for slot, (day, hour, minute) in {
        "evening": (first, 16, 5),
        "morning": (DECISION, 9, 35),
    }.items():
        settings = daily.Settings(
            folder, clock=_at(day, hour, minute), trigger="test", where="T-244"
        )
        records[slot] = daily.run(settings, slot)
        steps = {s["name"]: (s["outcome"], s["detail"]) for s in records[slot]["steps"]}
        print(slot, slots.madrid(settings.clock.now()), steps)
    return {"folder": folder, "records": records, "seeded": seeded}


# T-255
def test_t255_the_evening_fits_what_the_backtest_fitted(flow: dict[str, object]) -> None:
    folder = flow["folder"]
    assert isinstance(folder, Path)
    record = flow["records"]["evening"]  # type: ignore[index]
    steps = {s["name"]: s for s in record["steps"]}
    data = engine.load_data(RawStore(DATA))
    reg = Registry(folder, actor="test")
    for plan in fc.FORECASTERS:
        assert steps[f"register-{plan}"]["outcome"] == "done", steps[f"register-{plan}"]
        print(plan, f"fitted in {steps[f'register-{plan}']['seconds']:.0f} s")
        version = daily.version_of_day(reg, plan, DECISION)
        assert version is not None
        forecaster = reg.load(plan, version=version)
        rows = engine.prediction_rows(data, DECISION, plan)
        stored = pl.read_parquet(_champion_run(plan) / "days" / f"{DELIVERY}.parquet")
        gap = _gap(forecaster.predict(rows), stored, [(c, c) for c in ["prediction", *LEVELS]])
        assert gap <= TOLERANCE, (plan, gap)
    fitted = {p.name: p.fitted_on for p in reg.load("official", version=version).parts}
    assert fitted == dict.fromkeys(fc.FORECASTERS["official"].members, DECISION)


# T-244
def test_t244_the_morning_plans_what_the_backtest_and_step_4_3_say(
    flow: dict[str, object],
) -> None:
    folder = flow["folder"]
    assert isinstance(folder, Path)
    record = flow["records"]["morning"]  # type: ignore[index]
    assert not record["problems"], record["problems"]
    live = LiveStore(folder)
    reg = Registry(folder, actor="test")
    for plan, recipe in fc.FORECASTERS.items():
        # The evening's version went through the gates and forecasts.
        assert reg.alias(plan, CHAMPION) == daily.version_of_day(reg, plan, DECISION)
        forecast = live.forecast(plan, DELIVERY)
        assert forecast is not None
        calibrated = _champion_run(plan, calibrated=True)
        stored = pl.read_parquet(calibrated / "days" / f"{DELIVERY}.parquet")
        pairs = [("prediction", "prediction")] + [(f"calibrated_{c}", c) for c in LEVELS]
        assert _gap(forecast, stored, pairs) <= TOLERANCE, plan
        # The plan earns what step 4.3 measured for the same forecast, to the cent.
        made = live.plan(plan, DELIVERY)
        assert made is not None
        assert made.made_at < slots.deadline(DELIVERY)
        euros = pl.read_parquet(DATA / "decision" / "euros" / f"validation_{plan}" / "days.parquet")
        expected = euros.filter(
            (pl.col("battery") == "reference")
            & (pl.col("strategy") == recipe.name)
            & (pl.col("delivery_day") == DELIVERY)
        )["euros"].item()
        plans = pl.read_parquet(
            DATA / "decision" / "euros" / f"validation_{plan}" / "plans.parquet"
        )
        keys = ["delivery_day", "delivery_start", "resolution_min"]
        paid = plans.filter(
            (pl.col("battery") == "reference")
            & (pl.col("strategy") == "perfect_foresight")
            & (pl.col("delivery_day") == DELIVERY)
        ).select(*keys, price="actual_price")
        planned = made.rows.select(*keys, price="forecast_price")
        got = plan_days(planned, paid).days["euros"][0]
        print(plan, f"{got:.2f} EUR, step 4.3 {expected:.2f} EUR")
        assert got == pytest.approx(expected, abs=CENT), plan
    choice = live.choice(DELIVERY)
    assert choice is not None
    assert choice["used"] == "official"
