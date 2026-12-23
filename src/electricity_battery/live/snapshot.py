"""One compressed file with the whole state of the flow (D-099, E-100).

A run starts on an empty machine. Copying the state one file at a time is billed by the
number of files, and there are about 200 more each day. So each run also saves
`snapshot/state.tar.gz`, and the next one opens it before syncing the areas: only what
differs is then copied. The loose files stay in the copy and are the truth; the snapshot is a
shortcut, and one that is missing or damaged only means copying file by file, as before.

The files keep their modification times (to the second): `aws s3 sync` compares them to know
what changed (test T-338).
"""

import gzip
import shutil
import tarfile
import tempfile
import uuid
import zlib
from pathlib import Path

from electricity_battery.live.remote import AREAS, area_files

SNAPSHOT = "snapshot/state.tar.gz"


class SnapshotError(RuntimeError):
    """The snapshot is damaged, or holds something that is not the flow's state."""


def save(data_dir: Path) -> int:
    """Write the snapshot of the areas of `data_dir`; returns how many files it holds."""
    target = data_dir / SNAPSHOT
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    count = 0
    try:
        # Level 1: almost everything in the state is compressed already.
        with (
            gzip.open(temporary, "wb", compresslevel=1) as packed,
            tarfile.open(fileobj=packed, mode="w", format=tarfile.PAX_FORMAT) as archive,
        ):
            for area in AREAS:
                for key, path in area_files(data_dir, area):
                    member = tarfile.TarInfo(key)
                    status = path.stat()
                    member.size, member.mtime = status.st_size, int(status.st_mtime)
                    with path.open("rb") as body:
                        archive.addfile(member, body)
                    count += 1
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return count


def _belongs(key: str) -> bool:
    """Whether `key` is a file of the areas, with no way out of the data folder."""
    if key.startswith("/") or ".." in Path(key).parts:
        return False
    return any(key.startswith(a) if a.endswith("/") else key == a for a in AREAS)


def has_state(data_dir: Path) -> bool:
    """Whether the folder already holds files of the areas."""
    return any(area_files(data_dir, area) for area in AREAS)


def restore(data_dir: Path) -> int:
    """Put the files of the snapshot in `data_dir`, which must hold none of the areas; all of
    them or none. Returns how many."""
    source = data_dir / SNAPSHOT
    # On the same disk, so moving the areas into place is a rename.
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=data_dir) as folder:
        opened = Path(folder)
        count = 0
        try:
            with tarfile.open(source, "r:gz") as archive:
                for member in archive:
                    if not member.isreg() or not _belongs(member.name):
                        raise SnapshotError(f"{member.name!r} is not a file of the state")
                    archive.extract(member, opened, filter="data")
                    count += 1
            # tarfile stops at the end mark; read on, so a file cut after it is seen too.
            with gzip.open(source, "rb") as packed:
                while packed.read(1 << 20):
                    pass
        except (OSError, EOFError, zlib.error, tarfile.TarError) as error:
            raise SnapshotError(f"the snapshot cannot be opened: {error}") from error
        for key, path in [f for area in AREAS for f in area_files(opened, area)]:
            target = data_dir / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
    return count
