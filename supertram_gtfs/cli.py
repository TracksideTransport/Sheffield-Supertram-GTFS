"""Command line: build-static, replay, live, serve."""

from __future__ import annotations

import argparse
import functools
import logging
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterable

from supertram_gtfs.board import Board
from supertram_gtfs.index import LineMap, StaticIndex
from supertram_gtfs.matcher import match_board
from supertram_gtfs.publisher import build_trip_updates, write_flags, write_outputs
from supertram_gtfs.sources import DepartureSource, HttpFetch, LiveSource, ReplaySource, SourceBlocked

log = logging.getLogger("supertram_gtfs")
USER_AGENT = "supertram-gtfs-poc/0.1 (research prototype; low-rate)"
ACK_FLAG = "--i-understand-this-reads-a-third-party-site"
MAX_LIVE_STOPS = 10
MAX_BOARD_AGE_S = 300


def run_once(boards: Iterable[Board], index: StaticIndex, lines: LineMap, out_dir: Path,
             generated_at: int) -> int:
    """Match ``boards``, write the feed, and return how many trips were published."""
    matches = []
    for board in boards:
        found, unmatched = match_board(board, index, lines)
        matches.extend(found)
        for u in unmatched:
            log.warning("unmatched %s at %s aimed %s: %s", u.line, u.stop_id,
                        u.aimed.strftime("%Y-%m-%d %H:%M"), u.reason)
    for m in matches:
        if m.ambiguous:
            log.warning("ambiguous match: trip %s at %s (several rows or trips share this time)",
                        m.trip_id, m.stop_id)
    feed = build_trip_updates(matches, generated_at=generated_at)
    write_outputs(feed, out_dir)
    write_flags(matches, out_dir)
    return len(feed.entity)


def _stream(source: DepartureSource, index: StaticIndex, lines: LineMap, out_dir: Path) -> None:
    latest: dict[str, Board] = {}  # newest board per stop; each write is a full dataset
    for board in source.boards():
        if not board.departures:
            log.warning("empty board for %s ignored; keeping its previous board", board.stop_id)
            continue
        latest[board.stop_id] = board
        newest = max(b.fetched_at for b in latest.values())
        for stop in [s for s, b in latest.items() if (newest - b.fetched_at).total_seconds() > MAX_BOARD_AGE_S]:
            log.warning("dropping stale board for %s", stop)
            del latest[stop]
        run_once(latest.values(), index, lines, out_dir, int(board.fetched_at.timestamp()))


def make_server(directory: Path, port: int = 8000) -> ThreadingHTTPServer:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="supertram_gtfs")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-static", help="build build/supertram-gtfs.zip from TransXChange")
    b.add_argument("--txc", required=True, type=Path)
    for name in ("replay", "live"):
        s = sub.add_parser(name)
        s.add_argument("--static", type=Path, default=Path("build/static"), help="unzipped static GTFS dir")
        s.add_argument("--lines", type=Path, default=Path("data/config/lines.csv"))
        s.add_argument("--out", type=Path, default=Path("build/rt"))
        if name == "replay":
            s.add_argument("--fixtures", required=True, type=Path)
            s.add_argument("--speed", type=float, default=1.0, help="0 = no waiting")
        else:
            s.add_argument("--stops", required=True, help="comma-separated ATCO codes")
            s.add_argument(ACK_FLAG, action="store_true", dest="ack")
    v = sub.add_parser("serve")
    v.add_argument("--dir", type=Path, default=Path("build"))
    v.add_argument("--port", type=int, default=8000)
    return p


def main(argv: list[str] | None = None, *,
         live_source_factory: Callable[[list[str]], DepartureSource] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = _parser().parse_args(argv)
    if args.cmd == "build-static":
        try:
            from supertram_gtfs.static_feed import build_static
        except ImportError:
            log.error("static build is not available yet (needs the timetable source)")
            return 1
        print(build_static(args.txc, Path("data/config"), Path("build")))
        return 0
    if args.cmd == "serve":
        server = make_server(args.dir, args.port)
        print(f"serving {args.dir} on http://127.0.0.1:{server.server_address[1]}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    if args.cmd == "live" and not args.ack:
        log.error("live reads TSY's site; pass %s to confirm it is acceptable", ACK_FLAG)
        return 2
    index, lines = StaticIndex.load(args.static), LineMap.load(args.lines)
    if args.cmd == "replay":
        _stream(ReplaySource(args.fixtures, speed=args.speed), index, lines, args.out)
        return 0
    stops = [s for s in args.stops.split(",") if s]
    if len(stops) > MAX_LIVE_STOPS:
        log.error("live is limited to %d stops to keep the load on TSY's site small", MAX_LIVE_STOPS)
        return 2
    source = (live_source_factory(stops) if live_source_factory
              else LiveSource(stops, fetch=HttpFetch(USER_AGENT)))
    try:
        _stream(source, index, lines, args.out)
    except SourceBlocked as exc:
        log.error("stopped: the site blocked or challenged us (%s); last good feed kept", exc)
        return 1
    return 0
