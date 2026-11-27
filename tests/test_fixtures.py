import json
from pathlib import Path

import pytest

from supertram_gtfs.fixtures import FixtureError, load_fixture_dir

SRC = Path(__file__).parent / "fixtures/boards/9400ZZSYCAT2_2026-11-27T155453Z.json"


def write(tmp_path, name, request_time=None, extra=None):
    payload = json.loads(SRC.read_text())
    if request_time:
        payload["request_time"] = request_time
    if extra:
        payload.update(extra)
    (tmp_path / name).write_text(json.dumps(payload))


def test_load_fixture_dir_orders_by_fetched_at(tmp_path):
    write(tmp_path, "9400ZZSYCAT2_b.json", "2026-11-27T16:00:00+00:00")
    write(tmp_path, "9400ZZSYCAT1_a.json", "2026-11-27T15:00:00+00:00")
    boards = load_fixture_dir(tmp_path)
    assert [b.stop_id for b in boards] == ["9400ZZSYCAT1", "9400ZZSYCAT2"]
    assert boards[0].fetched_at < boards[1].fetched_at


def test_load_fixture_dir_rejects_credentials(tmp_path):
    write(tmp_path, "9400ZZSYCAT2_x.json", extra={"id": "https://t?app_key=SECRET"})
    with pytest.raises(FixtureError):
        load_fixture_dir(tmp_path)


def test_load_fixture_dir_skips_non_json_files(tmp_path):
    write(tmp_path, "9400ZZSYCAT2_x.json")
    (tmp_path / "README.md").write_text("notes")
    assert len(load_fixture_dir(tmp_path)) == 1


def test_load_fixture_dir_bad_file_raises_schema_error(tmp_path):
    from supertram_gtfs.board import BoardSchemaError

    (tmp_path / "9400ZZSYCAT2_x.json").write_text(json.dumps({"nope": 1}))
    with pytest.raises(BoardSchemaError):
        load_fixture_dir(tmp_path)
