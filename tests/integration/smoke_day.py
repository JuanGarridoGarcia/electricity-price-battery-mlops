"""The morning of a recorded day, for the smoke test of the published image (T-286).

Run as `python -m tests.integration.smoke_day DATA_DIR`, outside the image (uv) and inside
it (the tests folder mounted read-only, no network): the same morning on the same made-up
state must give the same forecasts and plans. It never downloads (`clients=None`): the
state holds every value known by 11:30 of the day. It imports nothing that only the
development tools have (the made-up sources of `live_samples` need xlsxwriter), so it runs
on the libraries of the image; the registered made-up forecasters live in
`registry_samples`, which the registry needs to read them back.
"""

import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from electricity_battery.live import daily
from electricity_battery.registry.forecaster import ForecasterRecipe
from tests.unit.registry_samples import recipes as made_up_recipes

# The same made-up world as the daily tests (tests/unit/live_samples.py; T-286 checks it).
DAY = date(2026, 12, 16)
FIRST = date(2025, 11, 20)
PAIRS = {
    plan: ForecasterRecipe("pair", plan, ("a", "b"), calibration_window=182)
    for plan in ("official", "fallback")
}
START = datetime.combine(DAY, time(9, 35), tzinfo=ZoneInfo("Europe/Madrid")).astimezone(UTC)


class StepClock:
    """Time moves only when the run sleeps: the same morning, however fast the machine."""

    def __init__(self, start: datetime) -> None:
        self.current = start

    def now(self) -> datetime:
        return self.current

    def sleep(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


def morning(data_dir: Path) -> dict[str, object]:
    made_up = made_up_recipes()
    settings = daily.Settings(
        data_dir=data_dir,
        clock=StepClock(START),
        clients=None,
        trigger="test",
        commit="0" * 40,
        where="the smoke test",
        features_from=FIRST + timedelta(days=10),
        forecasters=PAIRS,
        recipes={"a": made_up["a"], "b": made_up["b"]},
    )
    record = daily.run(settings, "morning")
    return {
        "steps": {s["name"]: s["outcome"] for s in record["steps"]},
        "problems": record["problems"],
        "plan_used": record["plan_used"],
    }


if __name__ == "__main__":
    print(json.dumps(morning(Path(sys.argv[1])), default=str))
