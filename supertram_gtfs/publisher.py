"""Write GTFS-Realtime TripUpdates from matched board rows."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from google.protobuf import json_format
from google.transit import gtfs_realtime_pb2 as gtfs

from supertram_gtfs.matcher import Match


def build_trip_updates(matches: Iterable[Match], *, generated_at: int) -> gtfs.FeedMessage:
    feed = gtfs.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.incrementality = gtfs.FeedHeader.FULL_DATASET
    feed.header.timestamp = generated_at
    by_trip: dict[str, list[Match]] = defaultdict(list)
    for match in matches:
        if match.cancelled or match.delay_s is not None:
            by_trip[match.trip_id].append(match)
    for trip_id, rows in by_trip.items():
        first = rows[0]
        entity = feed.entity.add()
        entity.id = trip_id
        trip = entity.trip_update.trip
        trip.trip_id = trip_id
        trip.route_id = first.route_id
        trip.direction_id = first.direction_id
        trip.start_date = first.start_date
        if any(r.cancelled for r in rows):
            trip.schedule_relationship = gtfs.TripDescriptor.CANCELED
            continue
        trip.schedule_relationship = gtfs.TripDescriptor.SCHEDULED
        for row in sorted(rows, key=lambda r: r.stop_sequence):
            update = entity.trip_update.stop_time_update.add()
            update.stop_sequence = row.stop_sequence
            update.stop_id = row.stop_id
            update.departure.delay = row.delay_s
    return feed


def feed_to_dict(feed: gtfs.FeedMessage) -> dict:
    return json_format.MessageToDict(feed)


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_flags(matches: Iterable[Match], out_dir: Path) -> None:
    """Side-car list of matches whose trip pairing was a guess (bunched or duplicate timetable rows)."""
    flags = sorted(({"trip_id": m.trip_id, "stop_id": m.stop_id, "reason": "ambiguous"}
                    for m in matches if m.ambiguous), key=lambda f: (f["trip_id"], f["stop_id"]))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    _atomic_write(out / "trip-updates.flags.json", json.dumps(flags, indent=1).encode())


def write_outputs(feed: gtfs.FeedMessage, out_dir: Path) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    _atomic_write(out / "trip-updates.pb", feed.SerializeToString())
    _atomic_write(out / "trip-updates.json", json.dumps(feed_to_dict(feed), indent=1).encode())
