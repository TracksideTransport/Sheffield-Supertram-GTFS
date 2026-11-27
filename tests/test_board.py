import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from supertram_gtfs.board import BoardSchemaError, parse_board, sanitise_payload

FIX = Path(__file__).parent / "fixtures"
LONDON = ZoneInfo("Europe/London")


def load():
    return json.loads((FIX / "boards/9400ZZSYCAT2_2026-11-27T155453Z.json").read_text())


def test_parse_board_live_rows():
    board = parse_board(load(), "9400ZZSYCAT2")
    assert board.stop_id == "9400ZZSYCAT2"
    assert board.fetched_at == datetime(2026, 11, 27, 15, 54, 53, tzinfo=timezone.utc)
    first, _, _, last = board.departures
    assert first.expected == datetime(2026, 11, 27, 16, 8, tzinfo=LONDON)
    assert first.aimed == datetime(2026, 11, 27, 15, 52, tzinfo=LONDON)
    assert last.expected == datetime(2026, 11, 27, 16, 8, tzinfo=LONDON)
    assert (first.line, first.dir, first.headsign) == ("YELL", "inbound", "Meadowhall")


def test_parse_board_non_live_rows_have_none_expected():
    board = parse_board(load(), "9400ZZSYCAT2")
    assert board.departures[1].expected is None
    assert board.departures[2].expected is None
    assert not board.departures[1].cancelled


def test_parse_board_missing_departures_raises():
    with pytest.raises(BoardSchemaError):
        parse_board({"request_time": "2026-11-27T15:54:53+00:00"}, "X")
    with pytest.raises(BoardSchemaError):
        parse_board({"departures": {"all": []}}, "X")
    bad = load()
    del bad["departures"]["all"][0]["line"]
    with pytest.raises(BoardSchemaError):
        parse_board(bad, "X")


def test_sanitise_removes_every_id_key():
    payload = {"id": "https://x?app_key=SECRET", "departures": {"all": [{"id": "u?app_key=S", "line": "YELL"}]}}
    clean = sanitise_payload(payload)
    assert "SECRET" not in json.dumps(clean) and "app_key" not in json.dumps(clean)
    assert clean["departures"]["all"][0]["line"] == "YELL"
    assert "id" in payload  # input not mutated


def test_no_fixture_contains_app_key():
    for path in FIX.rglob("*"):
        if path.is_file():
            text = path.read_text(errors="ignore")
            assert "app_key" not in text and "app_id" not in text, path


def test_parse_board_all_null_raises_schema_error():
    payload = load()
    payload["departures"]["all"] = None
    with pytest.raises(BoardSchemaError):
        parse_board(payload, "X")
