"""Build a static GTFS feed from TNDS TransXChange files.

Service days are written as explicit ``calendar_dates`` (exception_type 1): each journey's rule
(weekdays, bank-holiday operation/non-operation, special date ranges) is expanded across its
document's operating period. Open-ended documents run to the latest explicit end date in the feed.
"""

from __future__ import annotations

import csv
import logging
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from supertram_gtfs.bank_holidays import bank_holiday_dates
from supertram_gtfs.gtfs_io import write_gtfs
from supertram_gtfs.shapes import RelationLine, TrackGraph, distance_m, load_relations, text_colour
from supertram_gtfs.txc import TxcJourney, parse_txc

log = logging.getLogger(__name__)
_MON_SUN = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DIRECTION_ID = {"outbound": 0, "inbound": 1}


class StaticBuildError(ValueError):
    pass


def _hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _in_ranges(day: date, ranges) -> bool:
    return any(start <= day <= end for start, end in ranges)


def _runs_on(j: TxcJourney, day: date, holidays: set[str]) -> bool:
    if _in_ranges(day, j.special_non_operation) or holidays & j.bank_holiday_non_operation:
        return False
    if _in_ranges(day, j.special_operation) or holidays & j.bank_holiday_operation:
        return True
    return _MON_SUN[day.weekday()] in j.days


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_static(txc_path: Path, config_dir: Path, out_dir: Path, relations_path: Path | None = None) -> Path:
    txc_path, config_dir, out_dir = Path(txc_path), Path(config_dir), Path(out_dir)
    relations_path = Path(relations_path) if relations_path else config_dir.parent / "sources" / "osm-tram-relations.json"
    relations: list[RelationLine] = load_relations(relations_path) if relations_path.is_file() else []
    files = sorted(txc_path.glob("*.xml")) if txc_path.is_dir() else [txc_path]
    docs = [parse_txc(p) for p in files]
    if not docs:
        raise StaticBuildError(f"no TransXChange files found in {txc_path}")
    ends = [d.end_date for d in docs if d.end_date]
    horizon = max(ends) if ends else max(d.start_date for d in docs) + timedelta(days=183)

    stop_names: dict[str, str] = {}
    for d in docs:
        for s in d.stops:
            stop_names.setdefault(s.atco, s.name)
    coords = {r["atco"]: (r["lat"], r["lon"]) for r in _read_csv(config_dir / "stop_coords.csv")}
    missing = sorted(a for a in stop_names if a not in coords)
    if missing:
        raise StaticBuildError("no coordinates for stops: " + ", ".join(missing))

    years = range(min(d.start_date for d in docs).year, horizon.year + 1)
    holiday_names: dict[date, set[str]] = defaultdict(set)
    for y in years:
        for name, day in bank_holiday_dates(y).items():
            holiday_names[day].add(name)

    services: dict[frozenset[date], str] = {}
    trips, stop_times, routes = [], [], {}
    pattern_of_trip: dict[str, tuple] = {}
    seen_trip_ids: set[str] = set()
    for d in docs:
        end = d.end_date or horizon
        period = [d.start_date + timedelta(days=n) for n in range((end - d.start_date).days + 1)]
        routes[d.line] = {"route_id": d.line, "agency_id": "", "route_short_name": d.line,
                          "route_long_name": "", "route_type": 0}
        for j in d.journeys:
            dates = frozenset(day for day in period if _runs_on(j, day, holiday_names.get(day, set())))
            if not dates:
                continue
            service_id = services.setdefault(dates, f"S{len(services) + 1:04d}")
            trip_id = f"{d.line}_{d.start_date:%Y%m%d}_{j.code}"
            if trip_id in seen_trip_ids:
                raise StaticBuildError(f"duplicate trip id {trip_id}")
            seen_trip_ids.add(trip_id)
            trips.append({"route_id": d.line, "service_id": service_id, "trip_id": trip_id,
                          "trip_headsign": j.headsign, "direction_id": _DIRECTION_ID[j.direction]})
            pattern_of_trip[trip_id] = (d.line, _DIRECTION_ID[j.direction], tuple(c.atco for c in j.calls))
            for seq, call in enumerate(j.calls, start=1):
                stop_times.append({"trip_id": trip_id, "arrival_time": _hms(call.arrival_s),
                                   "departure_time": _hms(call.departure_s), "stop_id": call.atco,
                                   "stop_sequence": seq})

    agency = _read_csv(config_dir / "agency.csv")
    agency_id = agency[0]["agency_id"]
    for r in routes.values():
        r["agency_id"] = agency_id
    shape_rows: list[dict] = []
    shape_of_key: dict[tuple, str] = {}
    unshaped = 0
    if relations:
        graph = TrackGraph(relations)
        counters: dict[tuple, int] = defaultdict(int)
        for key in sorted(set(pattern_of_trip.values())):
            stops = [(float(coords[a][0]), float(coords[a][1])) for a in key[2]]
            pts = graph.route(stops)
            if pts is None:
                unshaped += 1
                continue
            counters[key[:2]] += 1
            shape_id = f"{key[0]}_{key[1]}_{counters[key[:2]]}"
            shape_of_key[key] = shape_id
            run = 0.0
            for i, p in enumerate(pts):
                if i:
                    run += distance_m(pts[i - 1], p)
                shape_rows.append({"shape_id": shape_id, "shape_pt_lat": f"{p[0]:.7f}", "shape_pt_lon": f"{p[1]:.7f}",
                                   "shape_pt_sequence": i + 1, "shape_dist_traveled": f"{run:.1f}"})
        if unshaped:
            log.warning("%d stop pattern(s) could not be matched to an OSM relation; their trips have no shape", unshaped)
        for t in trips:
            t["shape_id"] = shape_of_key.get(pattern_of_trip[t["trip_id"]], "")
        colours = {r.line: r.colour for r in relations if r.colour}
        for r in routes.values():
            if r["route_id"] in colours:
                r["route_color"] = colours[r["route_id"]]
                r["route_text_color"] = text_colour(colours[r["route_id"]])
    static = out_dir / "static"
    write_gtfs(static, "agency.txt", list(agency[0].keys()), agency)
    route_fields = ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"]
    if any("route_color" in r for r in routes.values()):
        route_fields += ["route_color", "route_text_color"]
    write_gtfs(static, "routes.txt", route_fields, [{k: r.get(k, "") for k in route_fields} for r in routes.values()])
    write_gtfs(static, "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"],
               [{"stop_id": a, "stop_name": n, "stop_lat": coords[a][0], "stop_lon": coords[a][1]}
                for a, n in sorted(stop_names.items())])
    trip_fields = ["route_id", "service_id", "trip_id", "trip_headsign", "direction_id"]
    if relations:
        trip_fields.append("shape_id")
    write_gtfs(static, "trips.txt", trip_fields, trips)
    if shape_rows:
        write_gtfs(static, "shapes.txt", ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence",
                                          "shape_dist_traveled"], shape_rows)
        write_gtfs(static, "attributions.txt", ["attribution_id", "organization_name", "is_producer",
                                                "attribution_url"],
                   [{"attribution_id": "OSM", "organization_name": "© OpenStreetMap contributors (shapes, ODbL)",
                     "is_producer": 1, "attribution_url": "https://www.openstreetmap.org/copyright"}])
    write_gtfs(static, "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id",
                                          "stop_sequence"], stop_times)
    write_gtfs(static, "calendar_dates.txt", ["service_id", "date", "exception_type"],
               [{"service_id": sid, "date": day.strftime("%Y%m%d"), "exception_type": 1}
                for dates, sid in services.items() for day in sorted(dates)])
    write_gtfs(static, "feed_info.txt", ["feed_publisher_name", "feed_publisher_url", "feed_lang",
                                         "feed_start_date", "feed_end_date", "feed_version",
                                         "feed_contact_url"],
               [{"feed_publisher_name": "Unofficial proof of concept (built from TNDS)",
                 "feed_publisher_url": agency[0]["agency_url"], "feed_lang": "en",
                 "feed_start_date": min(d.start_date for d in docs).strftime("%Y%m%d"),
                 "feed_end_date": horizon.strftime("%Y%m%d"),
                 "feed_version": f"{min(d.start_date for d in docs):%Y%m%d}-{horizon:%Y%m%d}",
                 "feed_contact_url": agency[0]["agency_url"]}])
    zip_path = out_dir / "supertram-gtfs.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(static.glob("*.txt")):
            z.write(f, f.name)
    return zip_path
