"""Parse TSY stop-board JSON into typed boards, and sanitise it before use.

Responses can carry third-party API credentials in ``id`` fields; ``sanitise_payload`` removes every
``id`` key so credentials never reach disk or logs.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")


class BoardSchemaError(ValueError):
    """The payload is not a stop board (never includes field values)."""


@dataclass(frozen=True)
class Departure:
    line: str
    dir: str
    headsign: str
    aimed: datetime
    expected: datetime | None
    cancelled: bool


@dataclass(frozen=True)
class Board:
    stop_id: str
    fetched_at: datetime
    departures: tuple[Departure, ...]


def _london(date: str, hhmm: str) -> datetime:
    hour, minute = hhmm.split(":")[:2]
    y, m, d = (int(p) for p in date.split("-"))
    return datetime(y, m, d, int(hour), int(minute), tzinfo=LONDON)


def _parse_row(row: dict) -> Departure:
    try:
        aimed = _london(row["date"], row["aimed_departure_time"])
        exp_time = row.get("expected_departure_time")
        exp_date = row.get("expected_departure_date") or row["date"]
        expected = _london(exp_date, exp_time) if exp_time else None
        cancelled = bool(((row.get("status") or {}).get("cancellation") or {}).get("value"))
        return Departure(
            line=row["line"],
            dir=row.get("dir", ""),
            headsign=row.get("direction", ""),
            aimed=aimed,
            expected=expected,
            cancelled=cancelled,
        )
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise BoardSchemaError("departure row has missing or malformed fields") from exc


def parse_board(payload: dict, stop_id: str) -> Board:
    try:
        rows = payload["departures"]["all"]
        requested = payload["request_time"]
    except (KeyError, TypeError) as exc:
        raise BoardSchemaError("payload lacks departures.all or request_time") from exc
    if not isinstance(rows, list):
        raise BoardSchemaError("departures.all is not a list")
    try:
        fetched_at = datetime.fromisoformat(requested).astimezone(timezone.utc)
    except (ValueError, TypeError) as exc:
        raise BoardSchemaError("request_time is not an ISO timestamp") from exc
    return Board(stop_id, fetched_at, tuple(_parse_row(r) for r in rows))


def sanitise_payload(payload: dict) -> dict:
    """Return a deep copy of ``payload`` with every ``id`` key removed."""

    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "id"}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return strip(deepcopy(payload))
