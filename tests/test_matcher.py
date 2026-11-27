from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from supertram_gtfs.board import Board, Departure
from supertram_gtfs.index import LineMap, StaticIndex
from supertram_gtfs.matcher import match_board

MINI = Path(__file__).parent / "fixtures/static_mini"
LON = ZoneInfo("Europe/London")
UTC = ZoneInfo("UTC")


def dt(s):  # "2026-11-27 15:52"
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=LON)


def dep(line, aimed, expected=None, cancelled=False, d="inbound"):
    return Departure(line, d, "Meadowhall", dt(aimed), dt(expected) if expected else None, cancelled)


def board(*deps, stop="9400ZZSYCAT2"):
    return Board(stop, datetime(2026, 11, 27, 15, 54, 53, tzinfo=UTC), tuple(deps))


INDEX = StaticIndex.load(MINI)
LINES = LineMap.load(MINI / "lines.csv")


def run(*deps, stop="9400ZZSYCAT2"):
    return match_board(board(*deps, stop=stop), INDEX, LINES)


def test_match_live_row_gets_delay_seconds():
    (m,), un = run(dep("YELL", "2026-11-27 16:04", "2026-11-27 16:08"))
    assert (m.trip_id, m.route_id, m.direction_id, m.stop_id, m.stop_sequence) == ("Y2", "YELL", 1, "9400ZZSYCAT2", 3)
    assert m.delay_s == 240 and m.start_date == "20261127" and not m.cancelled and not un


def test_match_late_first_tram_960s():
    (m,), _ = run(dep("YELL", "2026-11-27 15:52", "2026-11-27 16:08"))
    assert m.trip_id == "Y1" and m.delay_s == 960


def test_match_early_row_negative_delay():
    (m,), _ = run(dep("BLUE", "2026-11-27 15:56", "2026-11-27 15:54"))
    assert m.trip_id == "B1" and m.delay_s == -120


def test_match_after_midnight_trip_matches_previous_service_day():
    (m,), _ = run(dep("YELL", "2026-11-28 00:10", "2026-11-28 00:12"))
    assert m.trip_id == "N1" and m.start_date == "20261127" and m.delay_s == 120


def test_match_duplicate_rows_paired_in_order_and_flagged_ambiguous():
    matches, un = run(dep("YELL", "2026-11-27 16:16", "2026-11-27 16:20"),
                      dep("YELL", "2026-11-27 16:16", "2026-11-27 16:21"))
    assert [m.trip_id for m in matches] == ["D1", "D2"]
    assert all(m.ambiguous for m in matches) and not un
    assert [m.delay_s for m in matches] == [240, 300]


def test_match_extra_duplicate_row_is_unmatched_not_reused():
    matches, un = run(dep("YELL", "2026-11-27 16:16"), dep("YELL", "2026-11-27 16:16"),
                      dep("YELL", "2026-11-27 16:16"))
    assert len(matches) == 2 and len(un) == 1 and "no remaining" in un[0].reason


def test_match_cancelled_row_sets_cancelled():
    (m,), _ = run(dep("TT", "2026-11-27 16:00", cancelled=True))
    assert m.trip_id == "T1" and m.cancelled and m.delay_s is None


def test_non_live_row_has_delay_none():
    (m,), _ = run(dep("BLUE", "2026-11-27 15:56"))
    assert m.delay_s is None and not m.cancelled


def test_unknown_line_goes_to_unmatched():
    matches, (u,) = run(dep("PURP", "2026-11-27 15:56", "2026-11-27 15:58"))
    assert not matches and u.line == "PURP" and "line" in u.reason


def test_unknown_stop_goes_to_unmatched():
    matches, (u,) = run(dep("YELL", "2026-11-27 16:04", "2026-11-27 16:08"), stop="9400ZZNOPE")
    assert not matches and "stop" in u.reason


def test_unmatched_time_goes_to_unmatched_without_inventing_a_trip():
    matches, (u,) = run(dep("YELL", "2026-11-27 16:05", "2026-11-27 16:08"))
    assert not matches and "no scheduled trip" in u.reason


def test_calendar_exception_and_weekday_filter_service_day():
    # S1 runs Sundays only; 2026-11-27 is a Friday.
    assert INDEX.find("YELL", 1, "9400ZZSYCAT2", date(2026, 11, 27), 17 * 3600) == []
    assert [t.trip_id for t in INDEX.find("YELL", 1, "9400ZZSYCAT2", date(2026, 11, 29), 17 * 3600)] == ["S1"]
    # 25 Dec 2026 removed for service ALL.
    assert INDEX.find("YELL", 1, "9400ZZSYCAT2", date(2026, 12, 25), 15 * 3600 + 52 * 60) == []


def test_live_row_wins_the_trip_when_a_non_live_row_shares_its_time():
    # TSY lists the same departure twice (scheduled echo + live row); only one trip exists at 16:04.
    matches, un = run(dep("YELL", "2026-11-27 16:04"), dep("YELL", "2026-11-27 16:04", "2026-11-27 16:12"))
    assert [(m.trip_id, m.delay_s) for m in matches] == [("Y2", 480)]
    assert matches[0].ambiguous
    assert len(un) == 1 and "no remaining" in un[0].reason
