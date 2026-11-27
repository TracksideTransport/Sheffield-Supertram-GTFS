"""Load recorded stop boards from a fixture directory.

Files are named ``{ATCO}_{UTC timestamp}.json``; the stop id is the part before the first ``_``.
A file containing API credentials is refused, not loaded.
"""

from __future__ import annotations

import json
from pathlib import Path

from supertram_gtfs.board import Board, parse_board


class FixtureError(ValueError):
    """A fixture file is unsafe to load (never includes the offending text)."""


def load_fixture_dir(path: Path) -> list[Board]:
    boards: list[Board] = []
    for file in sorted(Path(path).glob("*.json")):
        text = file.read_text()
        if "app_key" in text or "app_id" in text:
            raise FixtureError(f"{file.name} contains credentials; re-capture with the sanitising snippet")
        stop_id = file.stem.split("_", 1)[0]
        boards.append(parse_board(json.loads(text), stop_id))
    return sorted(boards, key=lambda b: b.fetched_at)
