"""Lookup over a static GTFS feed: which scheduled trips call at a stop at a given time."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class TripStop:
    trip_id: str
    route_id: str
    direction_id: int
    stop_sequence: int
    start_date: str  # YYYYMMDD of the service day the trip belongs to


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _seconds(hhmmss: str) -> int:
    h, m, s = (int(p) for p in hhmmss.split(":"))
    return h * 3600 + m * 60 + s


def _day(yyyymmdd: str) -> date:
    return datetime.strptime(yyyymmdd, "%Y%m%d").date()


class LineMap:
    def __init__(self, mapping: dict[tuple[str, str], tuple[str, int]]):
        self._m = mapping

    @classmethod
    def load(cls, path: Path) -> "LineMap":
        return cls({(r["line"], r["dir"]): (r["route_id"], int(r["direction_id"])) for r in _rows(Path(path))})

    def route_direction(self, line: str, dir: str) -> tuple[str, int] | None:
        return self._m.get((line, dir))


class StaticIndex:
    def __init__(self, trips, calendar, removed, added, by_key, stops):
        self._trips, self._calendar = trips, calendar
        self._removed, self._added = removed, added
        self._by_key, self._stops = by_key, stops

    @classmethod
    def load(cls, feed_dir: Path) -> "StaticIndex":
        d = Path(feed_dir)
        trips = {r["trip_id"]: (r["route_id"], int(r.get("direction_id") or 0), r["service_id"])
                 for r in _rows(d / "trips.txt")}
        calendar = {r["service_id"]: (_day(r["start_date"]), _day(r["end_date"]),
                                      tuple(r[n] == "1" for n in _DAYS))
                    for r in _rows(d / "calendar.txt")}
        removed, added = set(), set()
        for r in _rows(d / "calendar_dates.txt"):
            (added if r["exception_type"] == "1" else removed).add((r["service_id"], _day(r["date"])))
        by_key = defaultdict(list)
        for r in _rows(d / "stop_times.txt"):
            route_id, direction_id, service_id = trips[r["trip_id"]]
            by_key[(route_id, direction_id, r["stop_id"], _seconds(r["departure_time"]))].append(
                (r["trip_id"], int(r["stop_sequence"]), service_id))
        stops = {r["stop_id"] for r in _rows(d / "stops.txt")}
        return cls(trips, calendar, removed, added, by_key, stops)

    def has_stop(self, stop_id: str) -> bool:
        return stop_id in self._stops

    def _active(self, service_id: str, day: date) -> bool:
        if (service_id, day) in self._removed:
            return False
        if (service_id, day) in self._added:
            return True
        cal = self._calendar.get(service_id)
        return bool(cal and cal[0] <= day <= cal[1] and cal[2][day.weekday()])

    def find(self, route_id: str, direction_id: int, stop_id: str, service_date: date,
             departure_s: int) -> list[TripStop]:
        found: list[TripStop] = []
        for day, secs in ((service_date, departure_s),
                          (service_date - timedelta(days=1), departure_s + 86400)):
            for trip_id, seq, service_id in self._by_key.get((route_id, direction_id, stop_id, secs), []):
                if self._active(service_id, day):
                    found.append(TripStop(trip_id, route_id, direction_id, seq, day.strftime("%Y%m%d")))
        return sorted(found, key=lambda t: t.trip_id)
