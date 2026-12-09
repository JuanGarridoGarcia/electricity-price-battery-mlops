"""T-27 (local part): the data store can be written and read back, or fails naming the
folder. The container part is in tests/integration/test_image.py."""

import re
from pathlib import Path

import pytest

from electricity_battery.cli import main
from electricity_battery.store import StoreError, check_store


# T-27
@pytest.mark.image
def test_store_writes_and_reads_back(tmp_path: Path) -> None:
    folder = tmp_path / "data"

    assert check_store(folder) == 2
    assert list(folder.iterdir()) == []  # the check leaves nothing behind


def test_store_that_cannot_be_written_fails_naming_the_folder(tmp_path: Path) -> None:
    # A folder whose parent is a file cannot be created, even by root (local runs are root).
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("")
    folder = blocker / "data"

    with pytest.raises(StoreError, match=re.escape(str(folder))):
        check_store(folder)


def test_check_store_command_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    assert main(["check-store"]) == 0
    assert "store ok: 2 rows" in capsys.readouterr().out

    blocker = tmp_path / "file"
    blocker.write_text("")
    monkeypatch.setenv("DATA_DIR", str(blocker / "data"))
    assert main(["check-store"]) == 1
    assert str(blocker / "data") in capsys.readouterr().err
