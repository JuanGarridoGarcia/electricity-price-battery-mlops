"""Copy the results that take long to compute to and from a folder that outlives the machine
(D-066).

The cloud machine of a thread is lost when the thread ends, and with it every backtest run
of `DATA_DIR`: in F4 the validation runs of F3 had to be computed again (about 4 h, E-057).
The results (`backtests/` and `decision/` of `DATA_DIR`) are therefore copied to the project
folder, which outlives every machine; a new machine takes them back with `pull`.

A run folder is finished when it has its `summary.json`, which the code writes last. Rules:
- nothing is ever deleted, in the copy or here;
- `push` never replaces a file of a finished run in the copy: a different local file is
  reported as kept (test T-205); the files of a run still going in the copy are brought up
  to date, so the copy follows the run (T-206);
- `pull` never replaces a local file (T-205);
- a file of a finished run that is already in the target is never read: it is never
  replaced, so only its size is compared (E-059: reading thousands of files on the project
  folder's network disk took about 10 minutes per push);
- `summary.json` is copied after every other file of its run, so a copy never looks finished
  without its days (T-206), and every file is copied to a temporary name and then renamed,
  so there is never a half file (T-208). Hidden files (temporary ones) are not copied.
"""

import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

# Folder of DATA_DIR with results -> depth of a run folder below it.
AREAS = {"backtests": 1, "decision": 2}
FINISHED = "summary.json"
PUSH_EVERY_SECONDS = 600.0  # a long run is pushed at most this often while it goes (D-066)


class ResultsCopyError(RuntimeError):
    """The copy folder cannot be used."""


@dataclass
class ResultsReport:
    copied: list[str] = field(default_factory=list)  # new in the target
    updated: list[str] = field(default_factory=list)  # files of a run still going (push only)
    already_there: int = 0
    kept: list[str] = field(default_factory=list)  # differ, and the target's file was kept
    failed: list[str] = field(default_factory=list)  # could not be copied

    @property
    def ok(self) -> bool:
        return not self.failed


def _files(root: Path, only: str | None) -> list[str]:
    """The result files under `root` (relative, posix), `summary.json` of each run last."""
    found = []
    for area in AREAS:
        base = root / area
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            relative = path.relative_to(root)
            if any(part.startswith(".") for part in relative.parts) or not path.is_file():
                continue
            name = relative.as_posix()
            if only is None or name == only or name.startswith(f"{only}/"):
                found.append(name)
    return sorted(found, key=lambda name: (Path(name).name == FINISHED, name))


def _run_of(relative: str) -> str:
    """The run folder of a result file (the file itself when it is not in a run folder)."""
    parts = relative.split("/")
    depth = AREAS[parts[0]]
    return "/".join(parts[: depth + 1]) if len(parts) > depth + 1 else relative


def _finished(root: Path, run: str) -> bool:
    folder = root / run
    return not folder.is_dir() or (folder / FINISHED).exists()


def _copy(source: Path, target: Path) -> None:
    """Copy to a temporary name beside the target, then rename: never a half file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def _transfer(source: Path, target: Path, *, follow_runs: bool, only: str | None) -> ResultsReport:
    report = ResultsReport()
    for relative in _files(source, only):
        here, there = source / relative, target / relative
        try:
            if not there.exists():
                _copy(here, there)
                report.copied.append(relative)
            elif _finished(target, _run_of(relative)):
                # Never replaced, so not read either (E-059): the size tells a difference.
                if here.stat().st_size == there.stat().st_size:
                    report.already_there += 1
                else:
                    report.kept.append(relative)
            elif here.read_bytes() == there.read_bytes():
                report.already_there += 1
            elif follow_runs:
                _copy(here, there)
                report.updated.append(relative)
            else:
                report.kept.append(relative)
        except OSError as error:
            report.failed.append(f"{relative}: {error}")
    return report


def _existing(copy: Path) -> Path:
    if not copy.is_dir():
        raise ResultsCopyError(f"the copy folder {copy} does not exist")
    return copy


def push(data_dir: Path, copy: Path, only: str | None = None) -> ResultsReport:
    """Add the results of `data_dir` to `copy` (only the run `only`, e.g.
    `backtests/<run id>`, when given). Never deletes; never replaces a finished run."""
    return _transfer(data_dir, _existing(copy), follow_runs=True, only=only)


def pull(copy: Path, data_dir: Path) -> ResultsReport:
    """Take from `copy` every result file not here yet. Never deletes or replaces."""
    return _transfer(_existing(copy), data_dir, follow_runs=False, only=None)


class RunSaver:
    """Pushes a run that is still going at most every `every` seconds (test T-209)."""

    def __init__(
        self,
        data_dir: Path,
        copy: Path,
        clock: Callable[[], float],
        every: float = PUSH_EVERY_SECONDS,
    ) -> None:
        self.data_dir, self.copy, self.clock, self.every = data_dir, copy, clock, every
        self.last = clock()
        self.problems: list[str] = []

    def __call__(self, folder: Path) -> None:
        if self.clock() - self.last < self.every:
            return
        self.last = self.clock()
        only = folder.relative_to(self.data_dir).as_posix()
        try:
            self.problems.extend(push(self.data_dir, self.copy, only).failed)
        except (ResultsCopyError, OSError) as error:
            self.problems.append(str(error))
