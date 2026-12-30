"""The landing layer (D-025): every download kept exactly as it arrived.

Each download is one compressed file that is never modified or deleted, plus a small JSON
card beside it with where it came from, when, and the SHA-256 fingerprint of the original
bytes. One card per download (not one shared table) so that two machines copying to the
project folder never overwrite each other's records (D-026).

Layout: ``landing/<source>/<year>/<request key>__<download time>.<format>.gz`` and the same
name ending in ``.card.json`` (instead of ``.<format>.gz``) for the card.
"""

import gzip
import hashlib
import json
import zlib
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

CARD_SUFFIX = ".card.json"
DATA_SUFFIX = ".gz"


class LandingError(RuntimeError):
    """A landing file is missing, damaged or would be overwritten."""


@dataclass(frozen=True)
class LandingRecord:
    """The card of one download."""

    source: str
    request_key: str
    url: str
    downloaded_at: str  # ISO 8601, UTC
    sha256: str  # of the original (uncompressed) bytes
    size: int  # of the original bytes
    file: str  # path of the data file, relative to the landing folder
    # Fingerprint of what the answer says, when it differs from the bytes' (ENTSO-E stamps
    # each answer with its own time): what the daily flow compares to skip an equal answer.
    content_sha256: str | None = None

    @property
    def downloaded(self) -> datetime:
        return datetime.fromisoformat(self.downloaded_at)


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class Landing:
    """The landing folder of a data store."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(
        self,
        *,
        source: str,
        request_key: str,
        year: int,
        url: str,
        body: bytes,
        file_format: str,
        downloaded_at: datetime,
        content_sha256: str | None = None,
    ) -> LandingRecord:
        """Store one download. Never overwrites: an existing name is an error."""
        if downloaded_at.tzinfo is None:
            raise ValueError("downloaded_at must be a UTC time")
        stamp = downloaded_at.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        relative = Path(source) / str(year) / f"{request_key}__{stamp}.{file_format}{DATA_SUFFIX}"
        record = LandingRecord(
            source=source,
            request_key=request_key,
            url=url,
            downloaded_at=downloaded_at.astimezone(UTC).isoformat(),
            sha256=sha256(body),
            size=len(body),
            file=relative.as_posix(),
            content_sha256=content_sha256,
        )
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        card = target.with_name(f"{request_key}__{stamp}{CARD_SUFFIX}")
        try:
            # "x": fail if the file exists, so nothing already landed is ever replaced.
            with target.open("xb") as handle:
                handle.write(gzip.compress(body, mtime=0))
            with card.open("x", encoding="utf-8") as handle:
                card_fields = {k: v for k, v in asdict(record).items() if v is not None}
                json.dump(card_fields, handle, indent=1, sort_keys=True)
        except FileExistsError as error:
            raise LandingError(
                f"{relative} already exists; landing files are never replaced"
            ) from error
        return record

    def last_fingerprint(self, source: str, year: int, request_key: str) -> str | None:
        """The fingerprint of the newest download of `request_key`, or None. The daily flow
        lands a download only when its bytes differ from that one (step 5.1)."""
        folder = self.root / source / str(year)
        cards = sorted(folder.glob(f"{request_key}__*{CARD_SUFFIX}")) if folder.is_dir() else []
        if not cards:
            return None
        card = json.loads(cards[-1].read_text(encoding="utf-8"))
        found: str = card.get("content_sha256") or card["sha256"]
        return found

    def records(self, source: str | None = None) -> Iterator[LandingRecord]:
        """Every card, oldest download first (ties broken by file name)."""
        base = self.root / source if source else self.root
        cards = [
            LandingRecord(**json.loads(p.read_text(encoding="utf-8")))
            for p in base.rglob(f"*{CARD_SUFFIX}")
        ]
        yield from sorted(cards, key=lambda r: (r.downloaded_at, r.file))

    def read(self, record: LandingRecord) -> bytes:
        """The original bytes of a download, checked against its fingerprint."""
        path = self.root / record.file
        try:
            body = gzip.decompress(path.read_bytes())
        except (OSError, EOFError, zlib.error) as error:
            raise LandingError(f"{record.file} cannot be read: {error}") from error
        if sha256(body) != record.sha256:
            raise LandingError(f"{record.file} does not match its fingerprint")
        return body
