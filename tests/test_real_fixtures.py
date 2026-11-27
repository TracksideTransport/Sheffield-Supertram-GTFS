"""Boards captured from TSY's live-departures pages on 2026-11-27 (sanitised, six stops)."""
from pathlib import Path

import pytest

from supertram_gtfs.cli import run_once
from supertram_gtfs.fixtures import load_fixture_dir
from supertram_gtfs.index import LineMap, StaticIndex

REAL = Path(__file__).parent / "fixtures/boards/real"
REPO = Path(__file__).parent.parent


def test_real_boards_load_and_cover_all_four_lines_and_six_stops():
    boards = load_fixture_dir(REAL)
    assert len(boards) == 6
    assert {b.stop_id[-4:] for b in boards} == {"CAT1", "CAT2", "MHI1", "MAL1", "HDP1", "PAR1"}
    assert {d.line for b in boards for d in b.departures} >= {"BLUE", "YELL", "TT"}


def test_real_cathedral_board_has_the_live_and_duplicate_rows():
    (board,) = [b for b in load_fixture_dir(REAL) if b.stop_id.endswith("CAT2")]
    live = [d for d in board.departures if d.expected]
    assert [(d.line, d.aimed.strftime("%H:%M"), d.expected.strftime("%H:%M")) for d in live] == [
        ("YELL", "17:04", "17:20"), ("YELL", "17:16", "17:24")]
    assert sum(1 for d in board.departures if d.aimed.strftime("%H:%M") == "17:16") == 2


@pytest.mark.skipif(not (REPO / "build/static/trips.txt").exists(),
                    reason="real static feed not built (needs the licensed TNDS data)")
def test_real_boards_replay_through_the_real_static_feed(tmp_path):
    n = run_once(load_fixture_dir(REAL), StaticIndex.load(REPO / "build/static"),
                 LineMap.load(REPO / "data/config/lines.csv"), tmp_path, generated_at=1)
    assert n == 2  # the two live YELL trams at Cathedral
    import json
    flags = json.loads((tmp_path / "trip-updates.flags.json").read_text())
    assert len(flags) == 1 and flags[0]["reason"] == "ambiguous"  # the 17:16 duplicate pair
