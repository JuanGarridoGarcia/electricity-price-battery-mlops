"""T-327: the first real weekly training is written down in docs/retraining.md (section 6) as
it happened (step 6.3).

It needs the step lines kept from the flow's log (`make results-pull`) and the public page,
so it runs with the network tests, outside the CI.
"""

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from tests.network.test_real_models import DATA
from tests.network.test_real_retraining import REPO, written

pytestmark = pytest.mark.network


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path: Path = REPO / "analysis" / "f6" / "first_cycle.py"
    found = importlib.util.spec_from_file_location("first_cycle", path)
    assert found is not None
    assert found.loader is not None
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    if not (DATA / module.FILE).exists():
        pytest.skip("no first cycle here: make results-pull")
    return module


# T-327
def test_t327_the_first_weekly_training_followed_the_calendar_and_passed_the_gates(
    script: ModuleType,
) -> None:
    kept = json.loads((DATA / script.FILE).read_text())
    for plan in script.PLANS:
        old, _, was = script.registered(kept["before"]["steps"], plan)
        new, made_for, now = script.registered(kept["evening"]["steps"], plan)
        assert new == old + 1
        assert was.keys() == now.keys()
        assert len(now) == 3
        for name, (fitted, tuned) in now.items():
            assert fitted == made_for, name  # every member trained that evening
            daily = name.startswith("lear")
            week = date.fromisoformat(fitted) - date.fromisoformat(was[name][0])
            assert week == timedelta(days=1 if daily else 7), name
            assert tuned == (made_for if daily else was[name][1]), name  # settings: 91 days
        # A version that fails a gate makes no plan: the champion before it would (D-061).
        assert kept["next_morning"]["steps"][plan][2].endswith(f"made with version {new}")


# T-327
def test_t327_the_document_says_what_the_first_cycle_did(script: ModuleType) -> None:
    assert written("first-cycle") == script.training(DATA)
    assert written("first-day") == script.first_day(DATA)
