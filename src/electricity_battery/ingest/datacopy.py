"""Copy the landing layer to and from a folder that outlives the machine (D-026).

Only the landing files are copied: the raw tables are rebuilt from them in seconds. Landing
files are never modified and their names are unique, so copying only ever adds files:
`push` never overwrites or deletes anything in the copy, and two machines pushing at the same
time cannot undo each other. `pull` checks every file against its fingerprint before taking
it (test T-54).
"""

import gzip
import json
import shutil
import uuid
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from electricity_battery.ingest.landing import CARD_SUFFIX, sha256


@dataclass
class CopyReport:
    copied: list[str] = field(default_factory=list)
    already_there: int = 0
    rejected: list[str] = field(default_factory=list)  # damaged, or would overwrite
    only_here: list[str] = field(default_factory=list)  # local downloads not in the copy

    @property
    def ok(self) -> bool:
        return not self.rejected


def _pairs(root: Path) -> dict[str, tuple[Path, Path | None]]:
    """Card path relative to `root` -> (card, its data file), for every card under `root`.
    The data file is None when the card cannot be read."""
    found: dict[str, tuple[Path, Path | None]] = {}
    for card in sorted(root.rglob(f"*{CARD_SUFFIX}")):
        try:
            data: Path | None = root / json.loads(card.read_text(encoding="utf-8"))["file"]
        except OSError, ValueError, KeyError, TypeError:
            data = None
        found[card.relative_to(root).as_posix()] = (card, data)
    return found


def _problem(card: Path, data: Path | None) -> str | None:
    """Why a landing pair cannot be trusted, or None if its data matches its card."""
    if data is None:
        return "its card cannot be read"
    try:
        record = json.loads(card.read_text(encoding="utf-8"))
        body = gzip.decompress(data.read_bytes())
    except (OSError, EOFError, zlib.error, ValueError) as error:
        return f"cannot be read ({error})"
    if sha256(body) != record.get("sha256"):
        return "does not match its fingerprint"
    return None


def _copy_new(source: Path, target: Path) -> None:
    """Copy to a temporary name beside the target, then rename: never a half file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def _same(a: Path, b: Path) -> bool:
    return a.read_bytes() == b.read_bytes()


def _transfer(source_root: Path, target_root: Path) -> CopyReport:
    """Copy every landing pair of `source_root` that `target_root` lacks. Never replaces."""
    report = CopyReport()
    for relative, (card, data) in _pairs(source_root).items():
        target_card = target_root / relative
        if data is None:
            report.rejected.append(f"{relative}: its card cannot be read")
            continue
        target_data = target_root / data.relative_to(source_root)
        existing = [(s, t) for s, t in ((card, target_card), (data, target_data)) if t.exists()]
        if any(not _same(s, t) for s, t in existing):
            report.rejected.append(f"{relative}: differs from the file already there; not replaced")
            continue
        if len(existing) == 2:
            report.already_there += 1
            continue
        if (problem := _problem(card, data)) is not None:
            report.rejected.append(f"{relative}: {problem}")
            continue
        # Data first, card last: a card is only ever seen next to its complete data file.
        if not target_data.exists():
            _copy_new(data, target_data)
        _copy_new(card, target_card)
        report.copied.append(relative)
    return report


def push(landing: Path, copy: Path) -> CopyReport:
    """Add to `copy` every local landing file it does not have yet. Never overwrites."""
    return _transfer(landing, copy)


def pull(copy: Path, landing: Path) -> CopyReport:
    """Take from `copy` every landing file not here yet, after checking its fingerprint,
    and list the local downloads that the copy does not have (to push before leaving)."""
    report = _transfer(copy, landing)
    in_copy = set(_pairs(copy)) if copy.exists() else set()
    report.only_here = sorted(set(_pairs(landing)) - in_copy) if landing.exists() else []
    return report
