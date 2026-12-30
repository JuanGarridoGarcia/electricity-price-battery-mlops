"""T-357, T-358: the public demo (step 7.3, D-102) costs nothing however many people visit it.

A year of made-up live days, served as GitHub Pages serves it: files, and nothing else.
"""

import gzip
import hashlib
import http.client
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest

from electricity_battery.live.state import LiveStore
from electricity_battery.public import build, content, test_year
from tests.unit import site_samples

ROOT = Path(__file__).resolve().parents[2]
VISITS = 5_000
AT_ONCE = 50
FONTS = tuple(f"assets/fonts/{name}.woff2" for name in build.FONTS)
ASSETS = ("assets/site.css", "assets/site.js", *FONTS)
GAME = ("beat-the-model.html", "assets/game.js", *ASSETS)
PAGES_TRAFFIC = 100 * 10**9  # bytes a month, GitHub Pages' soft limit
VISIT_BUDGET = 120 * 10**3  # bytes of a visit to the first page, as they travel (compressed)
CALLS = ("XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import(")
READS = re.compile(r"fetch\((.*?)\)[.;\n]")


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("demo")
    layout = site_samples.Layout(first=date(2025, 12, 22), days=365, evaluated=364)
    prices = site_samples.make_state(folder / "data", layout)
    saved = content.collect(LiveStore(folder / "data"), prices, test_year.load())
    build.write_site(saved, folder / "site")
    return folder / "site"


def fingerprints(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def port(site: Path) -> Iterator[int]:
    """A plain file server: Python alone (-I -S), without the project nor its libraries."""
    command = [sys.executable, "-I", "-S", "-u", "-m", "http.server", "0"]
    command += ["--bind", "127.0.0.1", "--protocol", "HTTP/1.1", "--directory", str(site)]
    server = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    assert server.stdout is not None
    try:
        found = re.search(r"port (\d+)", server.stdout.readline())
        assert found
        yield int(found.group(1))
    finally:
        server.terminate()
        server.wait(timeout=10)
        server.stdout.close()


def visits(port: int, wanted: list[tuple[str, ...]], real: dict[str, str]) -> list[str]:
    """One reader after another on a connection; each opens a page with what it loads."""
    wrong = []
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    for files in wanted:
        for name in files:
            connection.request("GET", f"/{name}")
            answer = connection.getresponse()
            body = answer.read()
            if answer.status != 200 or hashlib.sha256(body).hexdigest() != real[name]:
                wrong.append(f"{name}: {answer.status}")
    connection.close()
    return wrong


class Active(HTMLParser):
    """What could send something from a page or make a server work."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.found: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("form", "input", "button", "iframe", "object", "embed", "base"):
            self.found.append(tag)
        self.found += [name for name, _ in attrs if name.startswith("on") or name == "ping"]
        # An order to the browser, such as going to another page. The content rule (D-105) is
        # the only one a page has: it only forbids.
        order = dict(attrs).get("http-equiv")
        if tag == "meta" and order and order != "Content-Security-Policy":
            self.found.append("http-equiv")


def calls_of(script: str) -> list[str]:
    return [call for call in CALLS if call in script]


# T-357
def test_t357_thousands_of_visits_only_copy_files(site: Path, port: int) -> None:
    before = fingerprints(site)
    days = sorted(name for name in before if name.startswith("days/"))
    api = sorted(name for name in before if name.startswith("api/"))
    assert len(days) == 365
    # Most open the first page, as from a link that many share; the rest look around.
    # A day of the calendar and a day of the game are read from their files.
    kinds: list[tuple[str, ...]] = []
    for k in range(VISITS):
        if k % 10 == 7:
            kinds.append((days[k % len(days)], *ASSETS))
        elif k % 10 == 8:
            opened = days[k % len(days)]
            kinds.append(
                [("monitoring.html", *ASSETS), ("how-it-works.html", *ASSETS),
                 ("day-by-day.html", *ASSETS, opened), (*GAME, f"api/v1/{opened[:-5]}.json")][k % 4]
            )  # fmt: skip
        elif k % 10 == 9:
            kinds.append((api[k % len(api)],))
        else:
            kinds.append(("index.html", *ASSETS))
    start = time.monotonic()
    with ThreadPoolExecutor(AT_ONCE) as readers:
        parts = [kinds[k::AT_ONCE] for k in range(AT_ONCE)]
        answers = list(readers.map(lambda part: visits(port, part, before), parts))
    assert [problem for answer in answers for problem in answer] == []
    assert time.monotonic() - start < 120
    assert fingerprints(site) == before


# T-357
def test_t357_no_page_sends_or_asks_for_anything(site: Path) -> None:
    for page in site.rglob("*.html"):
        html = page.read_text()
        assert Active(html).found == [], page.name
        assert build.external_resources(html) == [], page.name
    # The scripts only read files already written of this same site: the page of a day that
    # the calendar links to, and the file of a day of the game.
    assert calls_of((site / "assets" / "site.js").read_text()) == []
    assert calls_of((site / "assets" / "game.js").read_text()) == []
    assert READS.findall((site / "assets" / "site.js").read_text()) == ["link.href"]
    assert READS.findall((site / "assets" / "game.js").read_text()) == [
        '"api/v1/days/" + next + ".json"'
    ]
    linked = re.findall(r'<a href="([^"]+)"', (site / "day-by-day.html").read_text())
    days = [name for name in linked if name.startswith("days/")]
    assert len(days) == 365
    assert all((site / name).exists() for name in days)
    assert build.style_resources((site / "assets" / "site.css").read_text()) == []
    # The rules can fail.
    assert Active('<form action="/x"><p onclick="go()">').found == ["form", "onclick"]
    assert Active('<meta http-equiv="refresh" content="0;url=/x">').found == ["http-equiv"]
    assert calls_of('navigator.sendBeacon("/x"); new WebSocket(a)') == ["WebSocket", "sendBeacon"]


def visit_weight(site: Path) -> int:
    """The bytes of a first visit as they travel: the texts compressed, as Pages sends them,
    and the fonts as they are, since they are compressed already."""
    texts = ("index.html", "assets/site.css", "assets/site.js")
    return sum(len(gzip.compress((site / name).read_bytes(), 6)) for name in texts) + sum(
        (site / name).stat().st_size for name in FONTS
    )


# T-358
def test_t358_a_visit_is_light_and_the_document_says_what_the_limit_allows(site: Path) -> None:
    weight = visit_weight(site)
    assert weight < VISIT_BUDGET, weight
    allowed = PAGES_TRAFFIC / VISIT_BUDGET
    assert allowed > 800_000
    text = (ROOT / "docs" / "public_page.md").read_text()
    section = text.split("## 5. If the link goes viral")[1].split("\n## ")[0]
    assert f"under {VISIT_BUDGET // 1000} KB" in section
    assert f"{PAGES_TRAFFIC // 10**9} GB a month" in section
    assert f"{int(allowed / 1e4) * 10_000:,} visits a month" in section
    measured = re.search(r"weighs (\d+) KB with a year of live days", section)
    assert measured
    assert int(measured.group(1)) == pytest.approx(weight / 1000, abs=3)
    assert "Maximum cost: 0 €" in section
