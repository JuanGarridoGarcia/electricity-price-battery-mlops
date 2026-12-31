"""A made-up world for the tests of the daily flow (step 5.1). Never real data (T-14).

The fake sources publish each value at its hour of the publication calendar, measured on
the clock the flow runs on: OMIE's prices of day X at 14:30 on X - 1, ESIOS's at 14:00,
REE's forecasts for X at 10:55 on X - 1 and the gas of X at 09:35 on X (Madrid). France
(ENTSO-E) as measured in December 2026: the forecast capacity of the border and the first
demand forecast at 06:00 on X - 1, the demand forecast revised at 11:00, the offered
capacity at 10:25, the price at 13:00, wind, solar and generation at 17:00, and realised
values an hour after each period. A test can hold any of them back (`Holds`) to make a
source fail to publish.

The forecasters are the small made-up pair of the registry tests (`registry_samples`):
fitting LEAR, LightGBM and the network would take minutes.
"""

import shutil
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from electricity_battery.ingest import entsoe, pipeline
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
    Response,
)
from electricity_battery.ingest.tables import RawStore
from electricity_battery.ingest.timeutil import MADRID, days, market_resolution_minutes
from electricity_battery.live import daily
from electricity_battery.live.alerts import PREFIX
from electricity_battery.live.remote import FolderRemote
from electricity_battery.registry.forecaster import ForecasterRecipe
from tests.unit.ingest_samples import (
    GasRow,
    entsoe_ack,
    entsoe_request_of,
    entsoe_xml,
    esios_json,
    hourly_starts,
    made_up_fr,
    mibgas_csv,
    mibgas_excel,
    omie_file,
    quarter_starts,
)
from tests.unit.registry_samples import recipes as made_up_recipes

FIRST = date(2025, 11, 20)  # the world's first day: a full December to November year
DAY = date(2026, 12, 16)  # the decision day of the tests (a Wednesday, after the test period)
TOMORROW = DAY + timedelta(days=1)
PAIRS = {
    plan: ForecasterRecipe("pair", plan, ("a", "b"), calibration_window=182)
    for plan in ("official", "fallback")
}


def madrid(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=MADRID).astimezone(UTC)


class FakeClock:
    """Time moves only when someone sleeps."""

    def __init__(self, start: datetime) -> None:
        self.current = start
        self.slept: list[float] = []

    def now(self) -> datetime:
        return self.current

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.current += timedelta(seconds=seconds)

    def set(self, moment: datetime) -> None:
        self.current = moment


@dataclass
class Holds:
    """What the sources do not publish (or publish late)."""

    ree: set[date] = field(default_factory=set)  # delivery days without REE's forecasts
    gas: set[date] = field(default_factory=set)
    omie: set[date] = field(default_factory=set)
    ree_late_minutes: int = 0
    down: set[str] = field(default_factory=set)  # sources that answer nothing at all
    fr_offered: set[date] = field(default_factory=set)  # days without offered capacity
    # When the gas file of a year appears; None: never. The years left out are always there.
    gas_file_out: dict[int, datetime | None] = field(default_factory=dict)


# When each French query of delivery day X is out: (days before X, Madrid hour, minute).
FR_PUBLISHED = {
    "capacity_forecast": (1, 6, 0),
    "load_forecast": (1, 6, 0),
    "capacity_offered": (1, 10, 25),
    "price": (1, 13, 0),
    "wind_solar_forecast": (1, 17, 0),
    "generation_forecast": (1, 17, 0),
}
FR_LOAD_REVISION = 500.0  # RTE's 11:00 revision of the demand forecast (D-077), in MW
FR_REALISED_LAG = timedelta(hours=1)
FR_MINUTES = 60  # hourly French values (allowed, and four times fewer rows to process)


def gas_price(day: date) -> float:
    return round(30 + (day.toordinal() % 5) * 0.5, 2)


class World:
    """The fake sources, answering as the calendar allows at the clock's time."""

    def __init__(self, clock: FakeClock, holds: Holds | None = None) -> None:
        self.clock = clock
        self.holds = holds or Holds()
        self.calls: list[str] = []

    def _published(self, moment: datetime) -> bool:
        return self.clock.now() >= moment

    def _omie(self, url: str) -> Response:
        name = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["filename"][0]
        stem, version = name.rsplit(".", 1)
        day = datetime.strptime(stem.split("_")[1], "%Y%m%d").date()
        visible = self._published(madrid(day - timedelta(days=1), 14, 30))
        if version != "1" or day in self.holds.omie or not visible:
            return Response(404, b"")
        return Response(200, omie_file(day))

    def _esios_answer(self, url: str) -> Response:
        """Any indicator for any range, cut to the days already published."""
        parts = urllib.parse.urlsplit(url)
        indicator = int(parts.path.rsplit("/", 1)[1])
        query = urllib.parse.parse_qs(parts.query)
        start = datetime.fromisoformat(query["start_date"][0].replace("Z", "+00:00"))
        end = datetime.fromisoformat(query["end_date"][0].replace("Z", "+00:00"))
        values = []
        for day in days(start.astimezone(MADRID).date(), end.astimezone(MADRID).date()):
            if not self._esios_visible(indicator, day):
                continue
            quarters = indicator == 600 and market_resolution_minutes(day) == 15
            for n, moment in enumerate(quarter_starts(day) if quarters else hourly_starts(day)):
                value = float(indicator % 100 + n) if indicator != 600 else 45.0 + n * 0.1
                values.append((moment.astimezone(UTC), value, 3 if indicator == 600 else 8741))
        return Response(200, esios_json(indicator, values))

    def _esios_visible(self, indicator: int, day: date) -> bool:
        if indicator == 600:
            return self._published(madrid(day - timedelta(days=1), 14))
        if day in self.holds.ree:
            return False
        late = timedelta(minutes=self.holds.ree_late_minutes)
        return self._published(madrid(day - timedelta(days=1), 10, 55) + late)

    def _mibgas(self, url: str) -> Response:
        name = urllib.parse.urlsplit(url).path.rsplit("/", 1)[1]
        year = int(name.split("_")[2].split(".")[0])
        if year in self.holds.gas_file_out:
            out = self.holds.gas_file_out[year]
            if out is None or not self._published(out):
                return Response(404, b"")
        rows = []
        for trading in days(date(year, 1, 1), date(year, 12, 31)):
            delivery = trading + timedelta(days=1)
            if delivery in self.holds.gas or not self._published(madrid(delivery, 9, 35)):
                continue
            rows.append(GasRow(trading, "GDAES_D+1", gas_price(delivery)))
        if name.endswith(".csv"):
            return Response(200, mibgas_csv(rows))
        return Response(200, mibgas_excel(rows))

    def fr_value(self, series: entsoe.Series, start: datetime) -> float:
        """The made-up French value as the world shows it now: the demand forecast is
        revised at 11:00 on the eve (D-077)."""
        value = made_up_fr(series, start)
        if series.query == "load_forecast":
            eve = start.astimezone(MADRID).date() - timedelta(days=1)
            if self._published(madrid(eve, 11)):
                value += FR_LOAD_REVISION
        return value

    def _entsoe(self, url: str) -> Response:
        request, first, last = entsoe_request_of(url)
        name = request.query.name
        now = self.clock.now()
        if name in FR_PUBLISHED:
            before, hour, minute = FR_PUBLISHED[name]
            visible = [
                d
                for d in days(first, last)
                if self._published(madrid(d - timedelta(days=before), hour, minute))
                and not (name == "capacity_offered" and d in self.holds.fr_offered)
            ]
            return Response(200, entsoe_xml(request, visible, self.fr_value, minutes=FR_MINUTES))
        until = now - FR_REALISED_LAG
        started = [d for d in days(first, last) if madrid(d, 0) < until]
        if not started:
            return Response(200, entsoe_ack())
        return Response(
            200, entsoe_xml(request, started, self.fr_value, until=until, minutes=FR_MINUTES)
        )

    def get(self, url: str, headers: dict[str, str]) -> Response:
        self.calls.append(url)
        for source, prefix, answer in (
            ("omie", "https://www.omie.es/", self._omie),
            ("esios", "https://api.esios.ree.es/", self._esios_answer),
            ("mibgas", "https://www.mibgas.es/", self._mibgas),
            ("entsoe", "https://web-api.tp.entsoe.eu/", self._entsoe),
        ):
            if url.startswith(prefix):
                if source in self.holds.down:
                    return Response(503, b"")
                return answer(url)
        return Response(404, b"not found")

    def clients(self, sources: tuple[str, ...]) -> pipeline.Clients:
        no_wait = Pacer(0.0, sleep=lambda s: None)
        return pipeline.Clients(
            omie=OmieClient(self, no_wait) if "omie" in sources else None,
            esios=EsiosClient(
                self, "made-up-token", waits_s=(), sleep=lambda s: None, pacer=no_wait
            )
            if "esios" in sources
            else None,
            mibgas=MibgasClient(self, no_wait) if "mibgas" in sources else None,
            entsoe=EntsoeClient(
                self, "made-up-entsoe-token", waits_s=(), sleep=lambda s: None, pacer=no_wait
            )
            if "entsoe" in pipeline.source_names(sources)
            else None,
        )


@dataclass
class FakeIssues:
    """GitHub's issues, in memory."""

    issues: dict[int, dict[str, object]] = field(default_factory=dict)

    def open_issues(self) -> dict[str, int]:
        return {
            str(i["title"]).removeprefix(PREFIX): n
            for n, i in self.issues.items()
            if i["state"] == "open"
        }

    def create(self, key: str, body: str) -> int:
        number = len(self.issues) + 1
        self.issues[number] = {"title": PREFIX + key, "body": body, "state": "open", "comments": []}
        return number

    def comment(self, number: int, body: str) -> None:
        comments = self.issues[number]["comments"]
        assert isinstance(comments, list)
        comments.append(body)

    def close(self, number: int, body: str) -> None:
        self.comment(number, body)
        self.issues[number]["state"] = "closed"


def build_world(data_dir: Path, last: date) -> None:
    """Load the made-up history from FIRST to `last` (as known at 23:00 on `last`)."""
    clock = FakeClock(madrid(last, 23))
    world = World(clock)
    store = RawStore(data_dir)
    pipeline.load(store, world.clients(pipeline.SOURCES), FIRST, last, now=clock.now)


def settings(
    data_dir: Path,
    clock: FakeClock,
    world: World | None = None,
    state: Path | None = None,
    issues: FakeIssues | None = None,
    trigger: str = "schedule",
    recipes: dict[str, Any] | None = None,
) -> daily.Settings:
    return daily.Settings(
        data_dir=data_dir,
        clock=clock,
        clients=(world or World(clock)).clients,
        remote=FolderRemote(state) if state is not None else None,
        issues=issues,
        trigger=trigger,
        commit="0" * 40,
        where="a test run",
        features_from=FIRST + timedelta(days=10),
        forecasters=PAIRS,
        recipes=recipes or {"a": made_up_recipes()["a"], "b": made_up_recipes()["b"]},
    )


def copy_world(source: Path, target: Path) -> Path:
    shutil.copytree(source, target)
    return target


Answer = Callable[[str], Response]
