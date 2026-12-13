"""T-48: the landing layer keeps every download exactly as received (D-025)."""

import gzip
import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from electricity_battery.ingest import pipeline
from electricity_battery.ingest.landing import Landing, LandingError, sha256
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    Pacer,
)
from electricity_battery.ingest.tables import RawStore
from tests.unit.ingest_samples import FakeTime, Ticker, fake_internet, omie_file

WHEN = datetime(2026, 12, 6, 10, 7, 1, 123456, tzinfo=UTC)
DAY_FILE = "marginalpdbc_20261205.1"


def _save(landing: Landing, body: bytes, when: datetime = WHEN) -> Path:
    record = landing.save(
        source="omie",
        request_key=DAY_FILE,
        year=2026,
        url="https://www.omie.es/es/file-download?parents=marginalpdbc&filename=x",
        body=body,
        file_format="txt",
        downloaded_at=when,
    )
    return landing.root / record.file


# T-48
def test_landing_keeps_the_bytes_and_a_card(tmp_path: Path) -> None:
    landing = Landing(tmp_path / "landing")
    body = omie_file(date(2026, 12, 5))
    stored = _save(landing, body)

    assert gzip.decompress(stored.read_bytes()) == body
    (record,) = landing.records()
    assert record.sha256 == sha256(body)
    assert record.size == len(body)
    assert record.downloaded_at == "2026-12-06T10:07:01.123456+00:00"
    assert record.source == "omie"
    assert record.url.startswith("https://www.omie.es/")
    assert landing.read(record) == body
    card = json.loads(stored.with_name(stored.name.replace(".txt.gz", ".card.json")).read_text())
    assert card["file"] == "omie/2026/marginalpdbc_20261205.1__20261206T100701123456Z.txt.gz"


def test_landing_never_overwrites(tmp_path: Path) -> None:
    landing = Landing(tmp_path / "landing")
    first = _save(landing, b"MARGINALPDBC;\r\nfirst\r\n*\r\n")
    before = first.read_bytes()

    with pytest.raises(LandingError, match="never replaced"):
        _save(landing, b"MARGINALPDBC;\r\nsecond\r\n*\r\n")
    assert first.read_bytes() == before
    with pytest.raises(ValueError, match="UTC"):
        _save(landing, b"x", when=datetime(2026, 12, 6, 10, 0))


def test_damaged_landing_file_is_detected(tmp_path: Path) -> None:
    landing = Landing(tmp_path / "landing")
    stored = _save(landing, omie_file(date(2026, 12, 5)))
    (record,) = landing.records()

    stored.write_bytes(gzip.compress(b"MARGINALPDBC;\r\nchanged\r\n*\r\n"))
    with pytest.raises(LandingError, match="does not match its fingerprint"):
        landing.read(record)
    stored.write_bytes(b"not gzip at all")
    with pytest.raises(LandingError, match="cannot be read"):
        landing.read(record)


def test_a_planted_token_never_reaches_files_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token = f"planted-{uuid.uuid4().hex}"
    http = fake_internet()
    time = FakeTime()
    pacer = Pacer(0.5, sleep=time.sleep, clock=time.clock)
    clients = pipeline.Clients(
        omie=OmieClient(http, pacer),
        esios=EsiosClient(http, token, sleep=time.sleep, pacer=pacer),
        mibgas=MibgasClient(http, pacer),
        entsoe=EntsoeClient(http, "fake-token", sleep=time.sleep, pacer=pacer),
    )
    store = RawStore(tmp_path / "data")
    with caplog.at_level("DEBUG"):
        report = pipeline.load(store, clients, date(2026, 12, 5), date(2026, 12, 5), now=Ticker())

    assert report.ok
    assert any(headers.get("x-api-key") == token for _, headers in http.calls)  # it was used
    for path in (tmp_path / "data").rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            content = gzip.decompress(content) if path.suffix == ".gz" else content
            assert token.encode() not in content, path
    assert token not in caplog.text
    assert all(token not in url for url, _ in http.calls)
