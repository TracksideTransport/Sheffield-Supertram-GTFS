"""Internal consistency checks plus an optional run of the MobilityData gtfs-validator."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

DEFAULT_JAR = Path("tools/gtfs-validator.jar")


def _read(root: Path, name: str) -> list[dict]:
    path = Path(root) / name
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _seconds(t: str) -> int:
    h, m, s = (int(p) for p in t.split(":"))
    return h * 3600 + m * 60 + s


def validate_feed(root: Path) -> list[str]:
    errors: list[str] = []
    stops = {r["stop_id"] for r in _read(root, "stops.txt")}
    routes = {r["route_id"] for r in _read(root, "routes.txt")}
    services = {r["service_id"] for r in _read(root, "calendar.txt")}
    services |= {r["service_id"] for r in _read(root, "calendar_dates.txt")}
    trips = {r["trip_id"]: r for r in _read(root, "trips.txt")}
    for trip_id, t in trips.items():
        if t["route_id"] not in routes:
            errors.append(f"trip {trip_id}: unknown route {t['route_id']}")
        if t["service_id"] not in services:
            errors.append(f"trip {trip_id}: unknown service {t['service_id']}")
    last: dict[str, int] = {}
    count: dict[str, int] = {}
    for r in _read(root, "stop_times.txt"):
        tid = r["trip_id"]
        if tid not in trips:
            errors.append(f"stop_times: unknown trip {tid}")
        if r["stop_id"] not in stops:
            errors.append(f"trip {tid}: unknown stop {r['stop_id']}")
        arr, dep = _seconds(r["arrival_time"]), _seconds(r["departure_time"])
        if dep < arr or arr < last.get(tid, -1):
            errors.append(f"trip {tid}: times decrease at stop {r['stop_id']}")
        last[tid] = dep
        count[tid] = count.get(tid, 0) + 1
    errors.extend(f"trip {t}: fewer than 2 stop_times" for t in trips if count.get(t, 0) < 2)
    return errors


def run_canonical_validator(zip_path: Path, jar: Path | None = None) -> bool | None:
    """True when the MobilityData validator reports zero errors, False otherwise, None if no jar."""
    jar = Path(jar) if jar else DEFAULT_JAR
    if not jar.exists() or shutil.which("java") is None:
        return None
    out = Path(tempfile.mkdtemp(prefix="gtfs-validator-"))
    try:
        subprocess.run(["java", "-jar", str(jar), "-i", str(zip_path), "-o", str(out)],
                       check=False, capture_output=True, timeout=600)
        report = json.loads((out / "report.json").read_text())
        return not any(n["severity"] == "ERROR" for n in report.get("notices", []))
    finally:
        shutil.rmtree(out, ignore_errors=True)
