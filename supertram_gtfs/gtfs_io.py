"""Write GTFS CSV (``.txt``) files."""

from __future__ import annotations

import csv
from pathlib import Path


def write_gtfs(root: Path, filename: str, fieldnames: list[str], rows: list[dict]) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / filename
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path
