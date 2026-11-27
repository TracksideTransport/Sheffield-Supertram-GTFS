import logging
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from google.transit import gtfs_realtime_pb2 as gtfs

from supertram_gtfs.board import Board, Departure
from supertram_gtfs.cli import main, make_server, run_once
from supertram_gtfs.fixtures import load_fixture_dir
from supertram_gtfs.index import LineMap, StaticIndex
from supertram_gtfs.sources import SourceBlocked

FIX = Path(__file__).parent / "fixtures"
MINI = FIX / "static_mini"
BOARDS = FIX / "boards"
LON = ZoneInfo("Europe/London")


def read_feed(out):
    feed = gtfs.FeedMessage()
    feed.ParseFromString((Path(out) / "trip-updates.pb").read_bytes())
    return feed


def test_replay_end_to_end_writes_feed_for_mini_fixture(tmp_path):
    code = main(["replay", "--fixtures", str(BOARDS), "--static", str(MINI),
                 "--lines", str(MINI / "lines.csv"), "--speed", "0", "--out", str(tmp_path)])
    assert code == 0
    feed = read_feed(tmp_path)
    delays = {e.trip_update.trip.trip_id: e.trip_update.stop_time_update[0].departure.delay
              for e in feed.entity}
    assert delays == {"Y1": 960, "Y2": 240}


def test_run_once_returns_number_of_trips_published(tmp_path):
    n = run_once(load_fixture_dir(BOARDS), StaticIndex.load(MINI), LineMap.load(MINI / "lines.csv"),
                 tmp_path, generated_at=1)
    assert n == 2


def test_live_requires_acknowledgement_flag(tmp_path):
    code = main(["live", "--stops", "9400ZZSYCAT2", "--static", str(MINI),
                 "--lines", str(MINI / "lines.csv"), "--out", str(tmp_path)])
    assert code == 2
    assert not (tmp_path / "trip-updates.pb").exists()


def test_live_blocked_keeps_previous_feed(tmp_path):
    (tmp_path / "trip-updates.pb").write_bytes(b"previous-good-feed")

    class Blocked:
        def boards(self):
            raise SourceBlocked("bot check")
            yield  # pragma: no cover

    code = main(["live", "--stops", "9400ZZSYCAT2", "--static", str(MINI),
                 "--lines", str(MINI / "lines.csv"), "--out", str(tmp_path),
                 "--i-understand-this-reads-a-third-party-site"],
                live_source_factory=lambda stops: Blocked())
    assert code == 1
    assert (tmp_path / "trip-updates.pb").read_bytes() == b"previous-good-feed"


def test_unmatched_rows_are_logged_not_fatal(tmp_path, caplog):
    board = Board("9400ZZSYCAT2", datetime(2026, 11, 27, 15, 54, tzinfo=timezone.utc), (
        Departure("PURP", "inbound", "x", datetime(2026, 11, 27, 15, 56, tzinfo=LON),
                  datetime(2026, 11, 27, 15, 58, tzinfo=LON), False),))
    with caplog.at_level(logging.WARNING):
        n = run_once([board], StaticIndex.load(MINI), LineMap.load(MINI / "lines.csv"), tmp_path, 1)
    assert n == 0
    assert "PURP" in caplog.text and "unknown line" in caplog.text


def test_serve_binds_loopback_only(tmp_path):
    server = make_server(tmp_path, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def _board(stop, fetched, rows):
    return Board(stop, fetched, tuple(rows))


def _row(line, aimed, expected=None):
    return Departure(line, "inbound", "Meadowhall", datetime.strptime(aimed, "%Y-%m-%d %H:%M").replace(tzinfo=LON),
                     datetime.strptime(expected, "%Y-%m-%d %H:%M").replace(tzinfo=LON) if expected else None, False)


class Fixed:
    def __init__(self, boards):
        self._boards = boards

    def boards(self):
        yield from self._boards


def _live(out, source):
    return main(["live", "--stops", "9400ZZSYCAT2", "--static", str(MINI), "--lines", str(MINI / "lines.csv"),
                 "--out", str(out), "--i-understand-this-reads-a-third-party-site"],
                live_source_factory=lambda stops: source)


def test_empty_board_does_not_replace_previous_board(tmp_path):
    a = _board("9400ZZSYCAT2", datetime(2026, 11, 27, 15, 54, 53, tzinfo=timezone.utc),
               [_row("YELL", "2026-11-27 16:04", "2026-11-27 16:08")])
    empty = _board("9400ZZSYCAT2", datetime(2026, 11, 27, 15, 55, 53, tzinfo=timezone.utc), [])
    assert _live(tmp_path, Fixed([a, empty])) == 0
    assert [e.id for e in read_feed(tmp_path).entity] == ["Y2"]


def test_stale_board_is_dropped(tmp_path):
    a = _board("9400ZZSYCAT2", datetime(2026, 11, 27, 15, 54, 53, tzinfo=timezone.utc),
               [_row("YELL", "2026-11-27 15:52", "2026-11-27 16:08")])
    b = _board("9400ZZSYMHL", datetime(2026, 11, 27, 16, 30, 0, tzinfo=timezone.utc),
               [_row("YELL", "2026-11-27 15:57", "2026-11-27 15:59")])
    assert _live(tmp_path, Fixed([a, b])) == 0
    (entity,) = read_feed(tmp_path).entity
    updates = entity.trip_update.stop_time_update
    assert [u.stop_id for u in updates] == ["9400ZZSYMHL"]


def test_ambiguous_match_is_flagged_in_output_and_log(tmp_path, caplog):
    board = _board("9400ZZSYCAT2", datetime(2026, 11, 27, 16, 10, tzinfo=timezone.utc),
                   [_row("YELL", "2026-11-27 16:16", "2026-11-27 16:20"),
                    _row("YELL", "2026-11-27 16:16")])
    with caplog.at_level(logging.WARNING):
        run_once([board], StaticIndex.load(MINI), LineMap.load(MINI / "lines.csv"), tmp_path, 1)
    import json
    flags = json.loads((tmp_path / "trip-updates.flags.json").read_text())
    assert {f["trip_id"] for f in flags} == {"D1", "D2"}
    assert all(f["reason"] == "ambiguous" for f in flags)
    assert "ambiguous" in caplog.text


def test_live_rejects_more_than_ten_stops(tmp_path):
    stops = ",".join(f"9400ZZSY{i:03d}" for i in range(11))
    def never(_stops):
        raise AssertionError("must reject before building any live source (no network in tests)")

    code = main(["live", "--stops", stops, "--static", str(MINI), "--lines", str(MINI / "lines.csv"),
                 "--out", str(tmp_path), "--i-understand-this-reads-a-third-party-site"],
                live_source_factory=never)
    assert code == 2
