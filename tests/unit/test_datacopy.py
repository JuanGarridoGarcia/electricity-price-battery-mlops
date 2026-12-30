"""T-54: the copy of the landing layer between machines (D-026) only ever adds files and
checks every file it takes."""

import gzip
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from electricity_battery.cli import main
from electricity_battery.ingest import datacopy
from electricity_battery.ingest.landing import Landing
from tests.unit.ingest_samples import omie_file


def _landing(root: Path, days: list[date], hour: int = 9) -> Landing:
    landing = Landing(root)
    for n, day in enumerate(days):
        landing.save(
            source="omie",
            request_key=f"marginalpdbc_{day:%Y%m%d}.1",
            year=day.year,
            url="https://www.omie.es/x",
            body=omie_file(day),
            file_format="txt",
            downloaded_at=datetime(2026, 12, 6, hour, tzinfo=UTC) + timedelta(seconds=n),
        )
    return landing


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


# T-54
def test_push_only_adds_files(tmp_path: Path) -> None:
    local = _landing(tmp_path / "local", [date(2026, 12, 4), date(2026, 12, 5)]).root
    copy = tmp_path / "copy"
    _landing(copy, [date(2026, 11, 1)], hour=7)  # pushed earlier by another machine

    first = datacopy.push(local, copy)
    assert first.ok
    assert len(first.copied) == 2
    after_first = _files(copy)
    assert len(after_first) == 6  # three downloads, a data file and a card each

    again = datacopy.push(local, copy)
    assert again.copied == []
    assert again.already_there == 2
    assert _files(copy) == after_first  # nothing replaced, nothing deleted


def test_push_never_replaces_a_different_file(tmp_path: Path) -> None:
    local = _landing(tmp_path / "local", [date(2026, 12, 5)]).root
    copy = tmp_path / "copy"
    datacopy.push(local, copy)
    data = next(copy.rglob("*.gz"))
    data.write_bytes(gzip.compress(b"someone else's file"))
    before = _files(copy)

    report = datacopy.push(local, copy)

    assert not report.ok
    assert "differs from the file already there" in report.rejected[0]
    assert _files(copy) == before


def test_pull_checks_fingerprints_and_lists_unpushed_downloads(tmp_path: Path) -> None:
    copy = _landing(tmp_path / "copy", [date(2026, 12, 4), date(2026, 12, 5)]).root
    damaged = sorted(copy.rglob("*.gz"))[1]
    damaged.write_bytes(gzip.compress(b"MARGINALPDBC;\r\ncorrupted\r\n*\r\n"))
    local = _landing(tmp_path / "local", [date(2026, 12, 6)], hour=11).root

    report = datacopy.pull(copy, local)

    assert len(report.copied) == 1
    assert len(report.rejected) == 1
    assert "does not match its fingerprint" in report.rejected[0]
    assert not (local / damaged.relative_to(copy)).exists()
    assert len(report.only_here) == 1
    assert "20261206" in report.only_here[0]


def test_copy_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    _landing(tmp_path / "data" / "landing", [date(2026, 12, 5)])
    assert main(["data-push", "--to", str(tmp_path / "copy")]) == 0
    assert "pushed: 1 files" in capsys.readouterr().out

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "fresh"))
    assert main(["data-pull", "--from", str(tmp_path / "copy")]) == 0
    assert "pulled: 1 files" in capsys.readouterr().out
    assert main(["rebuild-raw"]) == 0
    assert "omie_prices: 96 rows" in capsys.readouterr().out
