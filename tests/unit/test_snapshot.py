"""T-339 to T-342: the compressed snapshot of the flow's state (D-099, E-101)."""

import fnmatch
import gzip
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from electricity_battery.live import acceptance, daily, remote, snapshot
from electricity_battery.live.state import LiveStore
from electricity_battery.registry import store
from tests.unit import live_samples as ls

D = ls.DAY
YESTERDAY = D - timedelta(days=1)
LATER = 1_800_000_000  # a time after every file written by hand here


class FakeAws:
    """`aws s3 sync` and `rm` over a folder, with the rules of the AWS command line for what
    to copy. Up: another size, or a local file newer than the bucket's. Down: another size, or
    a local file newer than the bucket's; with --exact-timestamps, any other time. Times are
    whole seconds and a file that comes down takes the bucket's. Checked on 23 December 2026
    against the real command line on a simulated S3."""

    def __init__(self, bucket: Path, refuse: str = "") -> None:
        self.bucket = bucket
        self.refuse = refuse  # refuse writes under this prefix
        self.now = LATER
        self.reads = 0
        bucket.mkdir(parents=True, exist_ok=True)

    def __call__(self, arguments: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert arguments[:3] == ["aws", "s3", "sync"], arguments
        down = arguments[3].startswith("s3://")
        source, target = (self._local(a) for a in arguments[3:5])
        only = arguments[arguments.index("--include") + 1] if "--include" in arguments else None
        lines = []
        self.now += 60
        for path in sorted(p for p in source.rglob("*") if p.is_file()):
            relative = path.relative_to(source)
            if only is not None and not fnmatch.fnmatch(relative.as_posix(), only):
                continue
            there = target / relative
            if not self._differs(path, there, down, "--exact-timestamps" in arguments):
                continue
            key = arguments[3 if down else 4].removeprefix("s3://state/") + relative.as_posix()
            if not down and self.refuse and key.startswith(self.refuse):
                return subprocess.CompletedProcess(arguments, 1, "", f"AccessDenied: {key}")
            there.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, there)
            moment = int(path.stat().st_mtime) if down else self.now
            os.utime(there, (moment, moment))
            self.reads += down
            uri = f"s3://state/{key}"
            lines.append(f"download: {uri} to {there}" if down else f"upload: {path} to {uri}")
        return subprocess.CompletedProcess(arguments, 0, "\n".join(lines), "")

    def _local(self, argument: str) -> Path:
        if argument.startswith("s3://state/"):
            return self.bucket / argument.removeprefix("s3://state/")
        return Path(argument)

    @staticmethod
    def _differs(path: Path, there: Path, down: bool, exact: bool) -> bool:
        if not there.exists() or there.stat().st_size != path.stat().st_size:
            return True
        ours, theirs = int(path.stat().st_mtime), int(there.stat().st_mtime)
        if down:
            return ours != theirs if exact else theirs > ours
        return ours > theirs


@pytest.fixture(autouse=True)
def _no_registry(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The databases written by hand here are not real ones: no registry files to ask for."""
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)
    if "whole_day" not in request.node.name:
        monkeypatch.setattr(store, "Registry", lambda *_, **__: None)
        monkeypatch.setattr(daily, "needed_artifacts", lambda *_: [])


def write(root: Path, files: dict[str, bytes], moment: int) -> None:
    for key, body in files.items():
        path = root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        os.utime(path, (moment, moment))


STATE = {
    "landing/omie/2026/a__1.1.gz": b"prices",
    "landing/omie/2026/a__1.card.json": b"{}",
    "raw/omie_prices/year=2026/part.parquet": b"rows" * 100,
    "quality/quarantine.parquet": b"none",
    "mlflow/mlflow.db": b"version 1",
    "live/runs/one.json": b"{}",
}
OUTSIDE = {
    "mlflow/artifacts/1/abc/model.bin": b"weights",
    "terraform/bootstrap.tfstate": b"secret",
    "clean/table.parquet": b"rebuilt",
    "live/runs/.half.tmp": b"half",
}


def contents(root: Path) -> dict[str, tuple[str, int]]:
    """Every file of the areas: its fingerprint and time."""
    return {
        key: (hashlib.sha256(path.read_bytes()).hexdigest(), int(path.stat().st_mtime))
        for area in remote.AREAS
        for key, path in remote.area_files(root, area)
    }


def bodies(root: Path) -> dict[str, str]:
    return {key: found[0] for key, found in contents(root).items()}


# T-339
def test_the_snapshot_is_the_state_and_nothing_else(tmp_path: Path) -> None:
    machine, fresh = tmp_path / "machine", tmp_path / "fresh"
    write(machine, STATE | OUTSIDE, 1_700_000_000)
    os.utime(machine / "mlflow/mlflow.db", (1_700_000_500, 1_700_000_500))
    assert snapshot.save(machine) == len(STATE)
    with tarfile.open(machine / snapshot.SNAPSHOT) as archive:
        assert set(archive.getnames()) == set(STATE)
    fresh.mkdir()
    write(fresh, {snapshot.SNAPSHOT: (machine / snapshot.SNAPSHOT).read_bytes()}, 1)
    assert snapshot.restore(fresh) == len(STATE)
    assert contents(fresh) == contents(machine)
    assert set(contents(fresh)) == set(STATE)
    # Nothing half-made is left beside it.
    assert [p.name for p in (machine / "snapshot").iterdir()] == ["state.tar.gz"]
    assert sorted(p.name for p in fresh.iterdir() if p.name.startswith(".")) == []


def pull_all(aws: FakeAws, machine: Path) -> daily.Run:
    clock = ls.FakeClock(ls.madrid(D, 9, 35))
    run = daily.Run(ls.settings(machine, clock), "morning")
    run.s.remote = remote.S3Remote("state", run=aws)
    machine.mkdir(parents=True, exist_ok=True)
    run.pull()
    return run


def push_all(run: daily.Run, saving: bool = True) -> None:
    run.step("push", run.push)
    if saving:
        run.step("snapshot", run.save_snapshot)


def without_snapshot(aws: FakeAws, machine: Path) -> dict[str, str]:
    """What a run finds when it copies the state file by file."""
    bucket = machine.parent / f"{machine.name}-bucket"
    shutil.copytree(aws.bucket, bucket)
    shutil.rmtree(bucket / "snapshot", ignore_errors=True)
    run = pull_all(FakeAws(bucket), machine)
    assert not run.snapshot["opened"]
    return bodies(machine)


# T-340
def test_starting_from_the_snapshot_gives_the_same_state(tmp_path: Path) -> None:
    aws = FakeAws(tmp_path / "bucket")
    write(aws.bucket, STATE, 1_700_000_000)
    first = pull_all(aws, tmp_path / "first")
    push_all(first)

    # The snapshot is up to date: nothing is copied one by one.
    aws.reads = 0
    second = pull_all(aws, tmp_path / "second")
    assert second.snapshot["opened"]
    assert aws.reads == 1  # the snapshot
    assert bodies(tmp_path / "second") == without_snapshot(aws, tmp_path / "loose-1")

    # The run changes the registry's database without changing its size and adds a file, and is
    # cut before it saves the snapshot: the next one starts from an old snapshot.
    changed = {"mlflow/mlflow.db": b"version 2", "live/runs/two.json": b"{ }"}
    write(tmp_path / "second", changed, aws.now + 30)
    push_all(second, saving=False)
    third = pull_all(aws, tmp_path / "third")
    assert third.snapshot["opened"]
    assert (tmp_path / "third/mlflow/mlflow.db").read_bytes() == b"version 2"
    assert bodies(tmp_path / "third") == without_snapshot(aws, tmp_path / "loose-2")

    # And pushing back what the old snapshot brought overwrites nothing newer.
    before = bodies(aws.bucket)
    push_all(third)
    assert bodies(aws.bucket) == before


# T-340
def test_a_machine_that_has_the_state_never_goes_back_to_the_snapshot(tmp_path: Path) -> None:
    aws = FakeAws(tmp_path / "bucket")
    write(aws.bucket, STATE, 1_700_000_000)
    machine = tmp_path / "machine"
    push_all(pull_all(aws, machine))
    write(machine, {"live/runs/mine.json": b"mine"}, aws.now)
    again = pull_all(aws, machine)
    assert not again.snapshot["opened"]
    assert (machine / "live/runs/mine.json").read_bytes() == b"mine"


def packed(files: dict[str, bytes], link: str = "") -> bytes:
    target = io.BytesIO()
    with tarfile.open(fileobj=target, mode="w:gz") as archive:
        for key, body in files.items():
            member = tarfile.TarInfo(key)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
        if link:
            member = tarfile.TarInfo("live/link")
            member.type, member.linkname = tarfile.SYMTYPE, link
            archive.addfile(member)
    return target.getvalue()


GOOD = packed(STATE)
BAD: dict[str, Callable[[], bytes]] = {
    "cut in the middle": lambda: GOOD[: len(GOOD) // 2],
    "cut at the end": lambda: GOOD[:-4],
    "not an archive": lambda: b"<html>Service unavailable</html>",
    "empty": lambda: b"",
    "a way out of the folder": lambda: packed({"live/ok": b"1", "live/../../escaped": b"x"}),
    "an absolute path": lambda: packed({"/escaped": b"x"}),
    "a folder that is not the state's": lambda: packed({"terraform/state": b"x"}),
    "a link": lambda: packed({"live/ok": b"1"}, link="/etc/passwd"),
    "damaged inside": lambda: gzip.compress(gzip.decompress(GOOD)[:700]),
}


# T-341
@pytest.mark.parametrize("case", BAD)
def test_a_bad_snapshot_is_not_used(case: str, tmp_path: Path) -> None:
    aws = FakeAws(tmp_path / "bucket")
    write(aws.bucket, STATE, 1_700_000_000)
    write(aws.bucket, {snapshot.SNAPSHOT: BAD[case]()}, 1_700_000_000)
    run = pull_all(aws, tmp_path / "machine")
    assert not run.snapshot["opened"]
    assert bodies(tmp_path / "machine") == bodies(aws.bucket)
    assert not run.problems
    assert not (tmp_path / "escaped").exists()
    assert not [p for p in (tmp_path / "machine").iterdir() if p.name.startswith(".")]
    # The next run finds a good one.
    push_all(run)
    assert pull_all(aws, tmp_path / "next").snapshot["opened"]


# T-341
def test_a_snapshot_that_cannot_be_saved_stops_nothing(tmp_path: Path) -> None:
    # The role has no permission for it until the bootstrap is run again.
    aws = FakeAws(tmp_path / "bucket", refuse="snapshot/")
    write(aws.bucket, STATE, 1_700_000_000)
    run = pull_all(aws, tmp_path / "machine")
    write(tmp_path / "machine", {"live/plans/official/x.parquet": b"plan"}, aws.now + 30)
    push_all(run)
    assert (aws.bucket / "live/plans/official/x.parquet").exists()
    record = run.record()
    assert not record["problems"]
    assert record["snapshot"]["saved"] is False
    assert "AccessDenied" in record["snapshot"]["error"]


# T-341
def test_no_snapshot_is_saved_of_a_state_that_was_not_pushed(tmp_path: Path) -> None:
    aws = FakeAws(tmp_path / "bucket", refuse="live/")
    run = pull_all(aws, tmp_path / "machine")
    write(tmp_path / "machine", STATE, aws.now + 30)
    push_all(run)
    assert "step-push" in run.problems
    assert not (aws.bucket / snapshot.SNAPSHOT).exists()


# T-342
def test_the_files_copied_one_by_one_do_not_grow_with_the_history(tmp_path: Path) -> None:
    history = {f"landing/omie/2026/day{i}.gz": b"x" for i in range(3000)}
    aws = FakeAws(tmp_path / "bucket")
    write(aws.bucket, STATE | history, 1_700_000_000)
    first = pull_all(aws, tmp_path / "first")
    assert first.pulled.files > 3000
    # Without a snapshot it can wait: it is expected once.
    assert "pull-files" not in first.problems
    assert daily.SNAPSHOT_PENDING in first.delays
    write(tmp_path / "first", {f"live/new/{i}.json": b"n" for i in range(200)}, aws.now + 30)
    push_all(first)

    aws.reads = 0
    second = pull_all(aws, tmp_path / "second")
    assert aws.reads < 500
    assert second.pulled.files < 500
    assert not second.problems
    assert not second.delays
    assert len(bodies(tmp_path / "second")) == len(STATE) + 3200

    # Another 1,001 files that the snapshot does not have: a problem at once.
    write(aws.bucket, {f"live/more/{i}.json": b"n" for i in range(1001)}, aws.now)
    third = pull_all(aws, tmp_path / "third")
    assert third.snapshot["opened"]
    assert "pull-files" in third.problems


# T-342
def test_a_day_without_a_snapshot_becomes_a_problem(tmp_path: Path) -> None:
    aws = FakeAws(tmp_path / "bucket", refuse="snapshot/")
    history = {f"landing/omie/2026/day{i}.gz": b"x" for i in range(1100)}
    write(aws.bucket, history, 1_700_000_000)

    def run_after(hours: int) -> dict[str, Any]:
        machine = tmp_path / f"after-{hours}"
        run = pull_all(aws, machine)
        assert isinstance(run.clock, ls.FakeClock)
        run.clock.sleep(hours * 3600)
        run.settle()
        record = run.record()
        run.live.save_run(f"run-{hours:02d}", {**record, "started_at": run.clock.now().isoformat()})
        os.utime(machine / f"live/runs/run-{hours:02d}.json", (LATER * 2, LATER * 2))
        push_all(run)
        return record

    assert not run_after(0)["problems"]
    assert not run_after(20)["problems"]
    assert daily.SNAPSHOT_PENDING in run_after(25)["problems"]


# T-340, T-341
# T-343
def test_a_whole_day_is_the_same_with_the_snapshot_and_without_it(tmp_path: Path) -> None:
    def run_at(name: str, moment: tuple[Any, int, int], copy: Path) -> dict[str, Any]:
        clock = ls.FakeClock(ls.madrid(*moment))
        record = daily.run(ls.settings(tmp_path / name, clock, ls.World(clock), copy))
        assert not record["problems"], record["problems"]
        return record

    world, copy, loose = tmp_path / "world", tmp_path / "copy", tmp_path / "loose"
    ls.build_world(world, D - timedelta(days=2))
    for area in remote.AREAS:
        remote.FolderRemote(copy).push(world, area)
    # The first evening finds no snapshot and leaves one.
    first = run_at("evening", (YESTERDAY, 16, 5), copy)
    assert first["snapshot"] == {"opened": False, "saved": True}
    shutil.copytree(copy, loose)
    shutil.rmtree(loose / "snapshot")

    fast = run_at("morning", (D, 9, 35), copy)
    slow = run_at("morning-loose", (D, 9, 35), loose)
    assert fast["snapshot"]["opened"]
    assert not slow["snapshot"]["opened"]
    assert fast["data_version"] == slow["data_version"]
    assert fast["plan_used"] == slow["plan_used"]
    for kind in ("official", "fallback"):
        plans = [
            LiveStore(tmp_path / m).plan(kind, ls.TOMORROW) for m in ("morning", "morning-loose")
        ]
        assert plans[0] is not None
        assert plans[1] is not None
        assert plans[0].rows.equals(plans[1].rows)
    # The acceptance of the snapshot reads these same records (T-343).
    runs = acceptance.read_runs(copy)
    assert [run["snapshot"]["opened"] for run in runs] == [False, True]
    seen = acceptance.check_snapshot(runs, D, days=2)
    assert seen.accepted, seen.lines
    assert "outside" in seen.lines[0]
    assert "outside" not in seen.lines[1]
