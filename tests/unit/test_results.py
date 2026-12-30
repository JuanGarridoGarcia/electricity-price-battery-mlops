"""T-204 to T-209: the results that take long to compute are kept in a folder that outlives
the machine (D-066): copied whole, never lost, followed while a run goes, resumed after a
pull, never half written, and saved on their own by the commands that compute them."""

import inspect
import shutil
from datetime import date
from pathlib import Path

import pytest

from electricity_battery import cli, results
from electricity_battery.backtest.engine import run
from electricity_battery.backtest.periods import VALIDATION
from tests.unit.backtest_samples import Spy, synthetic

FIRST, LAST = date(2024, 12, 1), date(2024, 12, 10)


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _finished_run(root: Path, name: str = "lear-official-validation-aaa") -> Path:
    folder = root / "backtests" / name
    for day in ("2024-12-01", "2024-12-02"):
        _write(folder / "days" / f"{day}.parquet", f"forecast {day}")
    _write(folder / "spec.json", "{}")
    _write(folder / "summary.json", '{"mae": 13.65}')
    return folder


def _going_run(root: Path, days: int, name: str = "mlp-official-validation-bbb") -> Path:
    folder = root / "backtests" / name
    for n in range(days):
        _write(folder / "days" / f"2024-12-{n + 1:02d}.parquet", f"forecast {n}")
    _write(folder / "progress.json", f'{{"fits": {days}}}')
    return folder


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    folder = tmp_path / "copy"
    folder.mkdir()
    return folder


# T-204
def test_t204_push_copies_every_result_byte_for_byte_and_a_second_push_copies_nothing(
    tmp_path: Path, copy: Path
) -> None:
    here = tmp_path / "here"
    _finished_run(here)
    _going_run(here, 3)
    _write(here / "decision" / "baselines" / "validation_official" / "summary.json", "{}")
    _write(here / "landing" / "omie" / "x.gz", "not a result")  # landing has its own copy
    first = results.push(here, copy)
    assert first.ok
    expected = {k: v for k, v in _files(here).items() if not k.startswith("landing/")}
    assert _files(copy) == expected
    assert len(first.copied) == len(expected) == 9
    second = results.push(here, copy)
    assert (second.copied, second.updated, second.kept) == ([], [], [])
    assert second.already_there == 9


# T-205
def test_t205_nothing_is_ever_deleted_and_a_finished_run_is_never_replaced(
    tmp_path: Path, copy: Path
) -> None:
    here = tmp_path / "here"
    folder = _finished_run(here)
    results.push(here, copy)
    _finished_run(copy, "from-another-machine")  # only in the copy: stays
    (folder / "summary.json").write_text('{"mae": 99.0}')  # differs from the copy
    (folder / "days" / "2024-12-01.parquet").unlink()  # gone here: stays in the copy
    before = _files(copy)
    report = results.push(here, copy)
    assert report.kept == ["backtests/lear-official-validation-aaa/summary.json"]
    assert report.ok
    assert _files(copy) == before


# T-205
def test_t205_pull_never_replaces_or_deletes_a_local_file(tmp_path: Path, copy: Path) -> None:
    _finished_run(copy)
    _going_run(copy, 2)
    here = tmp_path / "here"
    _write(here / "backtests" / "mlp-official-validation-bbb" / "progress.json", "local")
    _write(here / "backtests" / "only-here" / "summary.json", "{}")
    report = results.pull(copy, here)
    assert report.kept == ["backtests/mlp-official-validation-bbb/progress.json"]
    assert report.updated == []
    assert (here / "backtests" / "mlp-official-validation-bbb" / "progress.json").read_text() == (
        "local"
    )
    assert (here / "backtests" / "only-here" / "summary.json").exists()
    assert len(report.copied) == len(_files(copy)) - 1


# T-206
def test_t206_a_run_still_going_is_followed_and_its_summary_is_copied_last(
    tmp_path: Path, copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "here"
    folder = _going_run(here, 2)
    results.push(here, copy)
    _going_run(here, 5)  # three more days and a new progress.json
    report = results.push(here, copy)
    assert report.updated == ["backtests/mlp-official-validation-bbb/progress.json"]
    assert len(report.copied) == 3
    assert _files(copy) == _files(here)
    # The run finishes: its summary goes after every other file of the run.
    _write(folder / "predictions.parquet", "all")
    _write(folder / "summary.json", "{}")
    order: list[str] = []
    real = results._copy

    def spy(source: Path, target: Path) -> None:
        order.append(target.name)
        real(source, target)

    monkeypatch.setattr(results, "_copy", spy)
    results.push(here, copy)
    assert order == ["predictions.parquet", "summary.json"]
    # Now finished in the copy: a later local change is no longer taken.
    (folder / "progress.json").write_text("changed")
    assert results.push(here, copy).kept == ["backtests/mlp-official-validation-bbb/progress.json"]


# T-207
def test_t207_a_run_resumed_after_a_pull_computes_only_the_missing_days_and_gives_the_same(
    tmp_path: Path, copy: Path
) -> None:
    data = synthetic(date(2024, 11, 1), LAST)
    whole = run(Spy(refit_every=3, retune_every=6), data, "official", FIRST, LAST,
                tmp_path / "whole", commit="abc", audit_days=0)  # fmt: skip
    machine = tmp_path / "machine"
    stopped = Spy(refit_every=3, retune_every=6, fail_on=date(2024, 12, 8))
    with pytest.raises(RuntimeError, match="stopped"):
        run(stopped, data, "official", FIRST, LAST, machine / "backtests", commit="abc",
            audit_days=0)  # fmt: skip
    assert results.push(machine, copy).ok
    shutil.rmtree(machine)  # the machine is lost
    new_machine = tmp_path / "new_machine"
    assert results.pull(copy, new_machine).ok
    again = Spy(refit_every=3, retune_every=6)
    resumed = run(again, data, "official", FIRST, LAST, new_machine / "backtests",
                  commit="abc", audit_days=0)  # fmt: skip
    assert resumed.run_id == whole.run_id
    assert resumed.predictions.equals(whole.predictions)
    assert resumed.fits == 2  # day 7 again (its model), and day 10: not the 7 days before
    assert resumed.summary["fits"] == 3 + 2  # the fits of the lost machine are counted


# T-208
def test_t208_a_copy_that_fails_half_way_leaves_no_file_and_temporary_files_stay_here(
    tmp_path: Path, copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "here"
    folder = _finished_run(here)
    _write(folder / "days" / ".2024-12-03.parquet.123.tmp", "half")  # a write in progress

    def broken(source: Path, target: Path) -> None:
        Path(target).write_text("half")
        raise OSError("disk full")

    monkeypatch.setattr("electricity_battery.results.shutil.copyfile", broken)
    report = results.push(here, copy)
    assert not report.ok
    assert len(report.failed) == 4
    assert all("disk full" in item for item in report.failed)
    assert _files(copy) == {}  # neither the half files nor their temporary names
    monkeypatch.undo()
    assert results.push(here, copy).ok
    assert not any(".tmp" in name for name in _files(copy))


# T-208
def test_t208_a_missing_copy_folder_is_an_error_not_a_new_folder(tmp_path: Path) -> None:
    here = tmp_path / "here"
    _finished_run(here)
    missing = tmp_path / "not" / "mounted"
    with pytest.raises(results.ResultsCopyError, match="does not exist"):
        results.push(here, missing)
    with pytest.raises(results.ResultsCopyError, match="does not exist"):
        results.pull(missing, here)
    assert not missing.parent.exists()


# T-209
def test_t209_a_run_still_going_is_pushed_at_most_every_ten_minutes(
    tmp_path: Path, copy: Path
) -> None:
    here = tmp_path / "here"
    folder = _going_run(here, 1)
    _finished_run(here)  # another run: not pushed by this run's saver
    now = [0.0]
    saver = results.RunSaver(here, copy, lambda: now[0])
    assert results.PUSH_EVERY_SECONDS == 600
    saver(folder)
    assert _files(copy) == {}  # too soon
    now[0] = 599.0
    saver(folder)
    assert _files(copy) == {}
    now[0] = 600.0
    saver(folder)
    assert set(_files(copy)) == {
        "backtests/mlp-official-validation-bbb/days/2024-12-01.parquet",
        "backtests/mlp-official-validation-bbb/progress.json",
    }
    _going_run(here, 2)
    now[0] = 1000.0
    saver(folder)
    assert len(_files(copy)) == 2  # next push at 1200 s
    now[0] = 1200.0
    saver(folder)
    assert len(_files(copy)) == 3
    assert saver.problems == []


# T-209
def test_t209_the_backtest_command_saves_its_run_and_says_so_when_it_cannot(
    tmp_path: Path,
    copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = synthetic(date(2024, 11, 25), VALIDATION.last, plans=("official",))
    store = tmp_path / "store"
    monkeypatch.setenv("DATA_DIR", str(store))
    monkeypatch.setattr("electricity_battery.backtest.engine.load_data", lambda s: data)
    monkeypatch.setattr(cli, "_track", lambda folder, data_dir: None)
    command = ["backtest", "--recipe", "naive_daily", "--period", "validation", "--plan",
               "official"]  # fmt: skip
    monkeypatch.setenv("RESULTS_COPY", str(copy))
    assert cli.main(command) == 0
    assert "results saved" in capsys.readouterr().out
    (folder,) = (store / "backtests").iterdir()
    assert _files(copy / "backtests") == _files(store / "backtests")
    assert (copy / "backtests" / folder.name / "summary.json").exists()
    # The copy folder is not there: the results stay here, and the command fails loudly.
    shutil.rmtree(store)
    monkeypatch.setenv("RESULTS_COPY", str(tmp_path / "not-mounted"))
    assert cli.main(command) == 1
    assert "computed but NOT saved" in capsys.readouterr().err
    assert (store / "backtests" / folder.name / "summary.json").exists()
    # Without a copy folder (tests, CI, a laptop) nothing leaves DATA_DIR.
    monkeypatch.delenv("RESULTS_COPY")
    before = _files(copy)
    assert cli.main(command) == 0
    assert _files(copy) == before


# T-209
@pytest.mark.parametrize(
    "command", [cli._print_backtest, cli._print_combine, cli._print_calibrate, cli._print_baselines]
)
def test_t209_every_command_that_computes_results_saves_them(command: object) -> None:
    source = inspect.getsource(command)  # type: ignore[arg-type]
    assert "return _save_results(store, " in source
    assert "return 0" not in source


# T-209
def test_t209_the_make_targets_save_only_where_the_kept_folder_exists() -> None:
    makefile = (Path(__file__).parents[2] / "Makefile").read_text()
    assert "RESULTS_KEEP ?= /mnt/project-files/datos/resultados" in makefile
    assert "RESULTS_COPY ?= $(wildcard $(RESULTS_KEEP))" in makefile
    for command in ("backtest", "baselines", "combine", "calibrate"):
        assert f"RESULTS_COPY=$(RESULTS_COPY) $(UV) electricity-battery {command}" in makefile
    for target in ("results-push:", "results-pull:"):
        assert target in makefile


# T-204, T-205
def test_t204_the_commands_push_and_pull_and_report_what_was_kept(
    tmp_path: Path, copy: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    here = tmp_path / "here"
    folder = _finished_run(here)
    monkeypatch.setenv("DATA_DIR", str(here))
    assert cli.main(["results-push", "--to", str(copy)]) == 0
    assert "pushed: 4 new files" in capsys.readouterr().out
    (folder / "summary.json").write_text("{}")
    assert cli.main(["results-push", "--to", str(copy)]) == 0
    assert "kept: backtests/lear-official-validation-aaa/summary.json" in capsys.readouterr().err
    new_machine = tmp_path / "new"
    monkeypatch.setenv("DATA_DIR", str(new_machine))
    assert cli.main(["results-pull", "--from", str(copy)]) == 0
    assert "pulled: 4 new files" in capsys.readouterr().out
    assert cli.main(["results-pull", "--from", str(tmp_path / "missing")]) == 1
    assert "does not exist" in capsys.readouterr().err


# T-204 (extended for E-059)
def test_t204_a_push_reads_no_file_of_a_finished_run_already_there(
    tmp_path: Path, copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "here"
    folder = _finished_run(here)
    _going_run(here, 2)
    results.push(here, copy)
    read: list[str] = []
    real = Path.read_bytes

    def spy(path: Path) -> bytes:
        read.append(path.name)
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", spy)
    (folder / "summary.json").write_text('{"mae": 13.66}')  # same size, other content
    (folder / "spec.json").write_text("{ }")  # other size
    report = results.push(here, copy)
    assert report.kept == ["backtests/lear-official-validation-aaa/spec.json"]
    assert report.already_there == 6  # 7 files, spec.json kept
    assert set(read) <= {"2024-12-01.parquet", "2024-12-02.parquet", "progress.json"}
    assert all("lear" not in name for name in read)
