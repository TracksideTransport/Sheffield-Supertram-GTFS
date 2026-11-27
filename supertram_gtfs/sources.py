"""Departure sources: replay of recorded boards (default) and a polite, off-by-default live adapter.

The live adapter never bypasses, solves or works around a bot check: on any sign of one it raises
``SourceBlocked`` and stops. The per-session token is never logged.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.request
from pathlib import Path
from typing import Callable, Iterator, Protocol
from urllib.error import HTTPError, URLError

from supertram_gtfs.board import Board, BoardSchemaError, parse_board, sanitise_payload
from supertram_gtfs.fixtures import load_fixture_dir

log = logging.getLogger(__name__)

PAGE_URL = "https://journeyplanner.travelsouthyorkshire.com/"
API_URL = "https://journeyplanner.travelsouthyorkshire.com/jpapi/api/departures/bus/{token}/{atco}"
BACKOFF_S = (5, 10, 20)
MAX_CONSECUTIVE_FAILURES = 5


class SourceBlocked(RuntimeError):
    """The site refused us or served a bot check. Stop; do not retry around it."""


class SourceError(RuntimeError):
    """A temporary failure (5xx, unexpected page). Safe to back off and retry."""


class DepartureSource(Protocol):
    def boards(self) -> Iterator[Board]: ...


class ReplaySource:
    def __init__(self, fixture_dir: Path, speed: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.fixture_dir, self.speed, self._sleep = Path(fixture_dir), speed, sleep

    def boards(self) -> Iterator[Board]:
        previous = None
        for board in load_fixture_dir(self.fixture_dir):
            if previous is not None and self.speed > 0:
                gap = (board.fetched_at - previous).total_seconds() / self.speed
                if gap > 0:
                    self._sleep(gap)
            previous = board.fetched_at
            yield board


class LiveSource:
    def __init__(self, stop_ids: list[str], fetch: Callable[[str], dict], min_interval_s: int = 60,
                 sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time,
                 request_gap_s: float = 2.0, max_cycles: int | None = None):
        if min_interval_s < 60:
            raise ValueError("min_interval_s must be at least 60 seconds")
        self.stop_ids, self._fetch = list(stop_ids), fetch
        self.min_interval_s, self._sleep, self._now = min_interval_s, sleep, now
        self.request_gap_s, self.max_cycles = request_gap_s, max_cycles
        self._failures = 0

    def _fetch_with_backoff(self, atco: str) -> dict | None:
        for delay in (*BACKOFF_S, None):
            try:
                payload = self._fetch(atco)
                self._failures = 0
                return payload
            except SourceError as exc:
                if delay is None:
                    self._failures += 1
                    log.warning("giving up on %s this cycle: %s", atco, exc)
                    if self._failures >= MAX_CONSECUTIVE_FAILURES:
                        raise SourceBlocked("too many consecutive failures; stopping") from None
                    return None
                self._sleep(delay)
        return None

    def boards(self) -> Iterator[Board]:
        cycles = 0
        while self.max_cycles is None or cycles < self.max_cycles:
            started = self._now()
            for i, atco in enumerate(self.stop_ids):
                if i and self.request_gap_s:
                    self._sleep(self.request_gap_s)
                payload = self._fetch_with_backoff(atco)
                if payload is None:
                    continue
                try:
                    yield parse_board(sanitise_payload(payload), atco)
                except BoardSchemaError as exc:
                    log.warning("skipping malformed board for %s: %s", atco, exc)
            cycles += 1
            wait = self.min_interval_s - (self._now() - started)
            if wait > 0:
                self._sleep(wait)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def default_transport(url: str, headers: dict, timeout: float) -> tuple[int, bytes, str]:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "")
    except (URLError, OSError) as exc:  # message omitted: it can contain the session token URL
        raise SourceError(f"network error ({type(exc).__name__})") from None


_TOKEN = re.compile(rb'id="cryptoToken"[^>]*value="([^"]+)"|value="([^"]+)"[^>]*id="cryptoToken"')
_BOT_MARKERS = (b"perfdrive", b"captcha", b"radware")


class HttpFetch:
    def __init__(self, user_agent: str, timeout_s: float = 10,
                 transport: Callable[[str, dict, float], tuple[int, bytes, str]] = default_transport):
        self._headers = {"User-Agent": user_agent, "Accept": "application/json,text/html"}
        self._timeout, self._transport, self._token = timeout_s, transport, None

    def _get(self, url: str) -> tuple[int, bytes, str]:
        status, body, ctype = self._transport(url, self._headers, self._timeout)
        if any(m in body.lower() for m in _BOT_MARKERS):
            raise SourceBlocked("bot check page")
        if status in (401, 403, 429) or 300 <= status < 400:
            raise SourceBlocked(f"HTTP {status}")
        if status >= 500:
            raise SourceError(f"HTTP {status}")
        if status != 200:
            raise SourceError(f"unexpected HTTP {status}")
        return status, body, ctype

    def _ensure_token(self) -> str:
        if self._token:
            return self._token
        _, body, _ = self._get(PAGE_URL)
        match = _TOKEN.search(body)
        if not match:
            raise SourceBlocked("session token not found (page changed or challenged); stopping")
        self._token = (match.group(1) or match.group(2)).decode()
        return self._token

    def __call__(self, atco: str) -> dict:
        token = self._ensure_token()
        _, body, ctype = self._get(API_URL.format(token=token, atco=atco))
        if "json" not in ctype.lower():
            raise SourceBlocked("non-JSON response (likely a bot check)")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise SourceBlocked("unparseable response") from exc
