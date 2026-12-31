"""Clients of the data sources: polite, retried, and never logging a token.

The network, the clock and the waits are passed in, so tests run without the network and
without waiting (test T-55). Each client returns the bytes exactly as received; reading
them is the job of the readers.
"""

import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Protocol

from electricity_battery.ingest import entsoe
from electricity_battery.ingest.readers import (
    entsoe_acknowledgement,
    entsoe_fingerprint,
    looks_like_html,
)
from electricity_battery.ingest.timeutil import day_end_utc, day_start_utc

log = logging.getLogger(__name__)

OMIE_URL = "https://www.omie.es/es/file-download?parents=marginalpdbc&filename={name}"
ESIOS_URL = "https://api.esios.ree.es/indicators/{indicator}"
MIBGAS_URL = "https://www.mibgas.es/es/file-access/MIBGAS_Data_{year}.{ext}?path=AGNO_{year}/XLS"
ENTSOE_URL = "https://web-api.tp.entsoe.eu/api"
# MIBGAS publishes yearly Excel files from 2015 and CSV files from 2021 (data audit).


class NetworkError(RuntimeError):
    """No answer from the server (refused, timed out, cut)."""


class SourceError(RuntimeError):
    """A source did not deliver what was asked for, after every allowed attempt."""


class NoFileError(SourceError):
    """The source has no such file (HTTP 404)."""


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes


class Http(Protocol):
    def get(self, url: str, headers: dict[str, str]) -> Response: ...


class UrllibHttp:
    """The real network, through urllib (honours the machine's proxy settings)."""

    def __init__(self, timeout_s: float = 60.0) -> None:
        self.timeout_s = timeout_s

    def get(self, url: str, headers: dict[str, str]) -> Response:
        request = urllib.request.Request(url, headers=headers)  # noqa: S310 (fixed https URLs)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as answer:  # noqa: S310
                return Response(answer.status, answer.read())
        except urllib.error.HTTPError as error:
            with error:  # an error answer holds an open connection: close it
                return Response(error.code, error.read())
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            raise NetworkError(
                f"no answer from {urllib.parse.urlsplit(url).netloc}: {error}"
            ) from error


@dataclass
class Pacer:
    """Keeps at least `interval_s` between two requests to the same server."""

    interval_s: float
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    _last: float | None = field(default=None, init=False)

    def wait(self) -> None:
        if self._last is not None:
            remaining = self.interval_s - (self.clock() - self._last)
            if remaining > 0:
                self.sleep(remaining)
        self._last = self.clock()


@dataclass(frozen=True)
class Download:
    """One answer of a source, as received."""

    request_key: str
    url: str
    body: bytes
    file_format: str
    # What "the same answer" means for the daily flow's skip_unchanged, when it is not the
    # bytes themselves (ENTSO-E stamps every answer with a new id and time).
    fingerprint: str | None = None


WAITS_S = (30.0, 60.0, 90.0)  # before each new attempt, for every source


class Files:
    """Gets files from a server, asking again when it is busy or cut (E-105).

    A 429, any 5xx and a cut are retried after 30, 60 and 90 s. Any other answer is returned
    at once: a 404 means that there is no such file, and asking again won't bring it. Once a
    file has failed every attempt the server is down, not hiccuping: the next files are asked
    for only once, so an outage costs minutes of the morning and not one wait per file.
    """

    def __init__(
        self, source: str, http: Http, pacer: Pacer, waits_s: tuple[float, ...] = WAITS_S
    ) -> None:
        self.source = source
        self.http = http
        self.pacer = pacer
        self.waits_s = waits_s

    def get(self, name: str, url: str) -> Response:
        attempts = len(self.waits_s) + 1
        problem = ""
        for attempt in range(1, attempts + 1):
            self.pacer.wait()
            try:
                answer = self.http.get(url, {})
            except NetworkError as error:
                problem = str(error)
            else:
                if answer.status != 429 and answer.status < 500:
                    return answer
                problem = f"HTTP {answer.status}"
            log.warning(
                "%s %s attempt %d of %d failed: %s", self.source, name, attempt, attempts, problem
            )
            if attempt < attempts:
                self.pacer.sleep(self.waits_s[attempt - 1])
        self.waits_s = ()
        raise SourceError(
            f"{self.source} {name}: every attempt failed ({attempts}); last: {problem}"
        )


# ---------------------------------------------------------------------------------- OMIE


class OmieClient:
    """OMIE's ``marginalpdbc`` files: one per day from 2023, one zip per year before (E-012).

    A day may exist only as version .2 or .3 (E-003), and a corrected version may appear
    beside the first: every version found is returned.
    """

    MAX_VERSION = 5

    def __init__(self, http: Http, pacer: Pacer | None = None) -> None:
        self.files = Files("OMIE", http, pacer or Pacer(0.5))

    def _get(self, name: str) -> Download | None:
        url = OMIE_URL.format(name=name)
        answer = self.files.get(name, url)
        if answer.status == 404:
            return None
        if answer.status != 200:
            raise SourceError(f"OMIE answered {answer.status} for {name}")
        # A missing file can also come back as a page instead of a 404.
        if not answer.body.startswith(b"MARGINALPDBC"):
            return None
        return Download(name, url, answer.body, "txt")

    def day(self, day: date) -> list[Download]:
        """Every version of the day's file, lowest first; empty if none exists.

        Tries .1, .2, ... until one exists, then the next ones until one is missing.
        """
        found: list[Download] = []
        for version in range(1, self.MAX_VERSION + 1):
            download = self._get(f"marginalpdbc_{day:%Y%m%d}.{version}")
            if download is not None:
                found.append(download)
            elif found:
                break
        return found

    def year_archive(self, year: int) -> Download | None:
        """The zip with every day of `year` (2018 to 2022), or None if OMIE has none."""
        name = f"marginalpdbc_{year}.zip"
        url = OMIE_URL.format(name=name)
        answer = self.files.get(name, url)
        if answer.status == 404:
            return None
        if answer.status != 200:
            raise SourceError(f"OMIE answered {answer.status} for {name}")
        if not answer.body.startswith(b"PK"):  # a page instead of the archive
            return None
        return Download(f"marginalpdbc_{year}", url, answer.body, "zip")


# --------------------------------------------------------------------------------- ESIOS


class EsiosClient:
    """ESIOS indicators. The token goes in a header, never in the URL or the logs (T-10).

    The anti-bot layer rejects about one request in three from the cloud (E-002), so each
    request is retried after growing waits (30, 60 and 90 s by default).
    """

    def __init__(
        self,
        http: Http,
        token: str,
        waits_s: tuple[float, ...] = WAITS_S,
        sleep: Callable[[float], None] = time.sleep,
        pacer: Pacer | None = None,
    ) -> None:
        if not token:
            raise SourceError("ESIOS_API_TOKEN is not set")
        self.http = http
        self._token = token
        self.waits_s = waits_s
        self.sleep = sleep
        self.pacer = pacer or Pacer(2.0)

    def __repr__(self) -> str:  # never show the token, even in a traceback
        return "EsiosClient(token=***)"

    def indicator(
        self, indicator: int, first: date, last: date, geo_id: int | None = None
    ) -> Download:
        """Values of `indicator` for the Madrid days `first` to `last`."""
        params = {
            "start_date": day_start_utc(first).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_date": (day_end_utc(last) - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if geo_id is not None:
            params["geo_ids[]"] = str(geo_id)
        url = f"{ESIOS_URL.format(indicator=indicator)}?{urllib.parse.urlencode(params)}"
        headers = {
            "Accept": "application/json; application/vnd.esios-api-v1+json",
            "Content-Type": "application/json",
            "x-api-key": self._token,
        }
        key = f"{indicator}_{first:%Y%m%d}_{last:%Y%m%d}" + (f"_geo{geo_id}" if geo_id else "")
        attempts = len(self.waits_s) + 1
        problem = ""
        for attempt in range(1, attempts + 1):
            self.pacer.wait()
            try:
                answer = self.http.get(url, headers)
            except NetworkError as error:
                problem = str(error)
            else:
                if answer.status == 200 and not looks_like_html(answer.body):
                    return Download(key, url, answer.body, "json")
                kind = "anti-bot page" if looks_like_html(answer.body) else "no data"
                problem = f"HTTP {answer.status}, {kind}"
            log.warning("ESIOS %s attempt %d of %d failed: %s", key, attempt, attempts, problem)
            if attempt < attempts:
                self.sleep(self.waits_s[attempt - 1])
        raise SourceError(f"ESIOS {key}: every attempt failed ({attempts}); last: {problem}")


# -------------------------------------------------------------------------------- MIBGAS


class MibgasClient:
    """Yearly gas files (D-030): the Excel workbook for a closed year, which is complete
    and carries both prices, and the small CSV for the current year, reissued during the
    day and downloaded again on every load. The CSV of a closed year can miss prices that
    its Excel has (E-015: 1 Jan to 1 Feb 2021)."""

    def __init__(self, http: Http, pacer: Pacer | None = None) -> None:
        self.files = Files("MIBGAS", http, pacer or Pacer(1.0))

    def year(self, year: int, *, closed: bool) -> Download:
        ext = "xlsx" if closed else "csv"
        url = MIBGAS_URL.format(year=year, ext=ext)
        answer = self.files.get(f"{ext} of {year}", url)
        if answer.status != 200 or looks_like_html(answer.body):
            problem = NoFileError if answer.status == 404 else SourceError
            raise problem(f"MIBGAS has no {ext} file for {year} (HTTP {answer.status})")
        return Download(f"MIBGAS_Data_{year}", url, answer.body, ext)


# ------------------------------------------------------------------------------- ENTSO-E


class EntsoeClient:
    """ENTSO-E's Transparency Platform (D-076). The API takes the token only in the URL, so
    the URL kept with a download (its landing card) is built without it, and the token is
    struck out of every message (test T-258).

    "No data" (an answer with an acknowledgement saying no matching data was found) returns
    None: a day not published yet is not a failure. Busy or failing servers (429, 5xx, the
    599 gateway timeout seen on 8 December 2026) and cuts are retried after 30, 60 and 90 s.
    """

    def __init__(
        self,
        http: Http,
        token: str,
        waits_s: tuple[float, ...] = WAITS_S,
        sleep: Callable[[float], None] = time.sleep,
        pacer: Pacer | None = None,
    ) -> None:
        if not token:
            raise SourceError("ENTSOE_API_TOKEN is not set")
        self.http = http
        self._token = token
        self.waits_s = waits_s
        self.sleep = sleep
        self.pacer = pacer or Pacer(1.0)

    def __repr__(self) -> str:  # never show the token, even in a traceback
        return "EntsoeClient(token=***)"

    def _hide(self, text: str) -> str:
        return text.replace(self._token, "***")

    def fetch(self, request: entsoe.Request, first: date, last: date) -> Download | None:
        """The answer of `request` for the Madrid days `first` to `last` (at most a year),
        or None if the platform has no data for them."""
        if first > last or (last - first).days > 365:
            raise ValueError(f"ENTSO-E is asked at most a year at a time, not {first} to {last}")
        params = {
            **request.params(),
            "periodStart": day_start_utc(first).strftime("%Y%m%d%H%M"),
            "periodEnd": day_end_utc(last).strftime("%Y%m%d%H%M"),
        }
        public = f"{ENTSOE_URL}?{urllib.parse.urlencode(params)}"
        secret = f"{public}&{urllib.parse.urlencode({'securityToken': self._token})}"
        key = f"{request.stem}_{first:%Y%m%d}_{last:%Y%m%d}"
        attempts = len(self.waits_s) + 1
        problem = ""
        for attempt in range(1, attempts + 1):
            self.pacer.wait()
            try:
                answer = self.http.get(secret, {})
            except NetworkError as error:
                problem = self._hide(str(error))
            else:
                reason = entsoe_acknowledgement(answer.body)
                if answer.status == 200 and reason is None and not looks_like_html(answer.body):
                    return Download(
                        key, public, answer.body, "xml", entsoe_fingerprint(answer.body)
                    )
                if reason is not None and "no matching data" in reason.lower():
                    return None
                problem = self._hide(f"HTTP {answer.status}, {reason or 'no data document'}")
                if reason is not None and answer.status not in (429,) and answer.status < 500:
                    break  # the platform refused the request itself: asking again won't help
            log.warning("ENTSO-E %s attempt %d of %d failed: %s", key, attempt, attempts, problem)
            if attempt < attempts:
                self.sleep(self.waits_s[attempt - 1])
        raise SourceError(f"ENTSO-E {key}: the request failed; last: {problem}")
