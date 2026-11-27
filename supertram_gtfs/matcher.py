"""Pair stop-board rows with scheduled trips. Unmatched rows are reported, never invented."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from supertram_gtfs.board import Board
from supertram_gtfs.index import LineMap, StaticIndex


@dataclass(frozen=True)
class Match:
    trip_id: str
    route_id: str
    direction_id: int
    start_date: str
    stop_id: str
    stop_sequence: int
    delay_s: int | None
    cancelled: bool
    ambiguous: bool


@dataclass(frozen=True)
class Unmatched:
    stop_id: str
    line: str
    aimed: datetime
    reason: str


def match_board(board: Board, index: StaticIndex, lines: LineMap) -> tuple[list[Match], list[Unmatched]]:
    matches: list[Match] = []
    unmatched: list[Unmatched] = []
    used: Counter = Counter()
    rows_per_key = Counter((d.line, d.dir, d.aimed) for d in board.departures)
    # Live and cancelled rows claim a trip first: TSY can list one departure twice (a scheduled echo
    # plus the live row), and the live information must not be lost to the echo.
    ordered = sorted(board.departures, key=lambda d: d.expected is None and not d.cancelled)
    for dep in ordered:
        def skip(reason: str) -> None:
            unmatched.append(Unmatched(board.stop_id, dep.line, dep.aimed, reason))

        route_direction = lines.route_direction(dep.line, dep.dir)
        if route_direction is None:
            skip("unknown line or direction")
            continue
        if not index.has_stop(board.stop_id):
            skip("unknown stop")
            continue
        route_id, direction_id = route_direction
        aimed_s = dep.aimed.hour * 3600 + dep.aimed.minute * 60
        candidates = index.find(route_id, direction_id, board.stop_id, dep.aimed.date(), aimed_s)
        if not candidates:
            skip("no scheduled trip at that time")
            continue
        key = (route_id, direction_id, dep.aimed)
        slot = used[key]
        used[key] += 1
        if slot >= len(candidates):
            skip("no remaining scheduled trip")
            continue
        trip = candidates[slot]
        live = dep.expected is not None and not dep.cancelled
        matches.append(Match(
            trip_id=trip.trip_id, route_id=route_id, direction_id=direction_id,
            start_date=trip.start_date, stop_id=board.stop_id, stop_sequence=trip.stop_sequence,
            delay_s=int((dep.expected - dep.aimed).total_seconds()) if live else None,
            cancelled=dep.cancelled,
            ambiguous=rows_per_key[(dep.line, dep.dir, dep.aimed)] > 1 or len(candidates) > 1,
        ))
    return matches, unmatched
