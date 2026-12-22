"""The copy of the flow's state that outlives each run: a private S3 bucket (D-070, D-071),
or a folder for the tests and a laptop.

A run pulls a fixed list of areas of the data folder, works on the local copy and pushes
back what it added (test T-251). Nothing is ever deleted in the copy except the files of a
registry version that the clean-up of D-061 removed. The machines of GitHub carry the AWS
command line, so no AWS library is added to the package: the bucket is reached through
`aws s3 sync`, with the short-lived credentials of OIDC that the workflow sets.
"""

import shutil
import subprocess
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

# What a run copies in and out: the downloaded files and their raw tables, the quarantine,
# the registry's database and the flow's own files. The clean and feature tables are built
# again in every run from these (seconds); backtests and decision results never move.
AREAS: tuple[str, ...] = ("landing/", "raw/", "quality/", "mlflow/mlflow.db", "live/")
# The registry's model files: only the versions a run needs are pulled (`artifact_areas`).
ARTIFACTS = "mlflow/artifacts/"
# The most a run may pull, in bytes (T-251): 300 MB keeps a month of runs far from S3's
# 100 GB of free transfer out.
PULL_BUDGET = 300 * 1024 * 1024
# The most files a run may copy one by one when it opened the snapshot (T-331): each one is a
# billed read (E-097). After the snapshot, a run copies what the one before it wrote.
PULL_FILES = 1000


class RemoteError(RuntimeError):
    """The copy could not be reached or refused a transfer."""


@dataclass
class Transfer:
    """What a pull or a push moved."""

    files: int = 0
    bytes: int = 0
    keys: list[str] = field(default_factory=list)

    def add(self, other: Transfer) -> None:
        self.files += other.files
        self.bytes += other.bytes
        self.keys += other.keys


class Remote(Protocol):
    def pull(self, key: str, data_dir: Path) -> Transfer:
        """Copy `key` (an area, a folder ending in '/', or a file) into `data_dir`."""
        ...

    def push(self, data_dir: Path, key: str) -> Transfer:
        """Copy what is new or changed under `key` in `data_dir` to the copy; never
        deletes."""
        ...

    def delete(self, key: str) -> None:
        """Remove a folder of the copy: only for versions the registry removed."""
        ...


def check_key(key: str) -> str:
    """A key is a relative path of the data folder: no '..', no leading '/'."""
    if not key or key.startswith("/") or ".." in Path(key).parts:
        raise RemoteError(f"refused key {key!r}")
    return key


def _same(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def area_files(root: Path, key: str) -> list[tuple[str, Path]]:
    """The files of `key` under `root`, as (relative key, path); hidden ones left out."""
    base = root / key
    if not key.endswith("/"):
        return [(key, base)] if base.is_file() else []
    if not base.is_dir():
        return []
    found = []
    for path in sorted(base.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and not any(p.startswith(".") for p in relative.parts):
            found.append((relative.as_posix(), path))
    return found


def _mirror(source: Path, target: Path, key: str) -> Transfer:
    done = Transfer()
    for relative, path in area_files(source, key):
        there = target / relative
        if there.exists() and _same(path, there):
            continue
        _copy(path, there)
        done.files += 1
        done.bytes += path.stat().st_size
        done.keys.append(relative)
    return done


class FolderRemote:
    """A folder as the copy: the tests, a laptop, or the project folder."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def pull(self, key: str, data_dir: Path) -> Transfer:
        return _mirror(self.root, data_dir, check_key(key))

    def push(self, data_dir: Path, key: str) -> Transfer:
        self.root.mkdir(parents=True, exist_ok=True)
        return _mirror(data_dir, self.root, check_key(key))

    def delete(self, key: str) -> None:
        if not check_key(key).startswith(ARTIFACTS):
            raise RemoteError(f"only registry versions are ever deleted, not {key!r}")
        target = self.root / key
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)


Runner = Callable[..., "subprocess.CompletedProcess[str]"]


class S3Remote:
    """A bucket reached through the AWS command line (`aws s3 sync`)."""

    def __init__(self, bucket: str, run: Runner = subprocess.run) -> None:
        if not bucket or "/" in bucket:
            raise RemoteError(f"refused bucket name {bucket!r}")
        self.bucket = bucket
        self._run = run

    def _aws(self, arguments: Sequence[str]) -> str:
        done = self._run(
            ["aws", "s3", *arguments, "--no-progress", "--only-show-errors"]
            if arguments[0] == "rm"
            else ["aws", "s3", *arguments, "--no-progress"],
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != 0:
            # The command line prints the failing key, never a credential.
            raise RemoteError(f"aws s3 {arguments[0]} failed: {done.stderr.strip()[:300]}")
        return str(done.stdout)

    def _sync(self, source: str, target: str, key: str, local: Path, *options: str) -> Transfer:
        if key.endswith("/"):
            output = self._aws(["sync", f"{source}{key}", f"{target}{key}", *options])
        else:  # one file: sync its folder with a filter, so a missing file is no error
            folder, name = key.rpartition("/")[0], key.rpartition("/")[2]
            prefix = f"{folder}/" if folder else ""
            output = self._aws(
                [
                    "sync",
                    f"{source}{prefix}",
                    f"{target}{prefix}",
                    *options,
                    "--exclude",
                    "*",
                    "--include",
                    name,
                ]
            )
        done = Transfer()
        for line in output.splitlines():
            # "download: s3://bucket/key to path" or "upload: path to s3://bucket/key"
            words = line.split(" to ")
            if len(words) != 2 or not line.startswith(("download:", "upload:")):
                continue
            remote_key = words[1] if line.startswith("upload:") else words[0].split(" ", 1)[1]
            relative = remote_key.removeprefix(f"s3://{self.bucket}/")
            path = local / relative
            done.files += 1
            done.bytes += path.stat().st_size if path.exists() else 0
            done.keys.append(relative)
        return done

    def pull(self, key: str, data_dir: Path) -> Transfer:
        check_key(key)
        data_dir.mkdir(parents=True, exist_ok=True)
        # Over the files of the snapshot, the default options keep the old version of a file
        # that changed without changing size, as the registry's database can (T-329).
        return self._sync(
            f"s3://{self.bucket}/", f"{data_dir}/", key, data_dir, "--exact-timestamps"
        )

    def push(self, data_dir: Path, key: str) -> Transfer:
        check_key(key)
        if not (data_dir / key).exists():
            return Transfer()
        return self._sync(f"{data_dir}/", f"s3://{self.bucket}/", key, data_dir)

    def delete(self, key: str) -> None:
        check_key(key)
        if not key.startswith(ARTIFACTS):
            raise RemoteError(f"only registry versions are ever deleted, not {key!r}")
        self._aws(["rm", f"s3://{self.bucket}/{key}", "--recursive"])


def remote_from(target: str) -> Remote:
    """`s3://bucket` or a folder."""
    if target.startswith("s3://"):
        return S3Remote(target.removeprefix("s3://").rstrip("/"))
    return FolderRemote(Path(target))
