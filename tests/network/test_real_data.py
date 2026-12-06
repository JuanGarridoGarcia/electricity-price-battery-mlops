"""T-64: the real history passes every critical rule. Needs the real data in DATA_DIR
(`make data-pull`, or a backfill), so it runs with the network tests, outside the CI.

It validates a copy of the raw tables, so the data folder's reports and quarantine stay
as they were."""

import os
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import MADRID
from electricity_battery.quality.validate import validate

pytestmark = pytest.mark.network
DATA = Path(os.environ.get("DATA_DIR", "data"))


# T-64
@pytest.mark.skipif(not (DATA / "raw").exists(), reason="no real data here: make data-pull")
def test_the_real_history_passes_every_critical_rule(tmp_path: Path) -> None:
    copy = tmp_path / "data"
    shutil.copytree(DATA / "raw", copy / "raw")
    # The original files are checked in place (R-18) through a link, never changed.
    (copy / "landing").symlink_to((DATA / "landing").resolve())
    store = RawStore(copy)
    # The newest days may not be published yet for every source: stop two days before.
    newest = datetime.now(MADRID).date() - timedelta(days=2)
    result = validate(store, date(2014, 1, 1), newest)
    assert result.critical == [], "\n".join(f.line() for f in result.critical)
