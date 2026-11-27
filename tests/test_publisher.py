import json

from google.transit import gtfs_realtime_pb2 as gtfs

from supertram_gtfs.matcher import Match
from supertram_gtfs.publisher import build_trip_updates, feed_to_dict, write_outputs


def m(trip="Y1", stop="9400ZZSYCAT2", seq=3, delay=960, cancelled=False, ambiguous=False):
    return Match(trip, "YELL", 1, "20261127", stop, seq, delay, cancelled, ambiguous)


def test_header_is_full_dataset_v2():
    feed = build_trip_updates([m()], generated_at=1795794893)
    assert feed.header.gtfs_realtime_version == "2.0"
    assert feed.header.incrementality == gtfs.FeedHeader.FULL_DATASET
    assert feed.header.timestamp == 1795794893


def test_non_live_matches_are_omitted():
    feed = build_trip_updates([m(delay=None)], generated_at=1)
    assert len(feed.entity) == 0


def test_cancelled_trip_has_canceled_relationship_and_no_stop_updates():
    feed = build_trip_updates([m(trip="T1", delay=None, cancelled=True)], generated_at=1)
    (e,) = feed.entity
    assert e.id == "T1" and e.trip_update.trip.trip_id == "T1"
    assert e.trip_update.trip.schedule_relationship == gtfs.TripDescriptor.CANCELED
    assert len(e.trip_update.stop_time_update) == 0


def test_two_stops_on_one_trip_merge_into_one_entity_sorted():
    feed = build_trip_updates([m(stop="9400ZZSYMHL", seq=4, delay=900), m(seq=3, delay=960)], generated_at=1)
    (e,) = feed.entity
    updates = e.trip_update.stop_time_update
    assert [u.stop_sequence for u in updates] == [3, 4]
    assert [u.stop_id for u in updates] == ["9400ZZSYCAT2", "9400ZZSYMHL"]


def test_delay_is_written_in_seconds_and_trip_descriptor_is_filled():
    feed = build_trip_updates([m(delay=-120)], generated_at=1)
    tu = feed.entity[0].trip_update
    assert tu.stop_time_update[0].departure.delay == -120
    t = tu.trip
    assert (t.trip_id, t.route_id, t.direction_id, t.start_date) == ("Y1", "YELL", 1, "20261127")
    assert t.schedule_relationship == gtfs.TripDescriptor.SCHEDULED


def test_write_outputs_is_atomic_and_round_trips(tmp_path):
    feed = build_trip_updates([m()], generated_at=5)
    write_outputs(feed, tmp_path)
    parsed = gtfs.FeedMessage()
    parsed.ParseFromString((tmp_path / "trip-updates.pb").read_bytes())
    assert parsed == feed
    assert json.loads((tmp_path / "trip-updates.json").read_text()) == feed_to_dict(feed)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["trip-updates.json", "trip-updates.pb"]


def test_outputs_contain_no_credentials(tmp_path):
    write_outputs(build_trip_updates([m()], generated_at=5), tmp_path)
    for p in tmp_path.iterdir():
        assert b"app_key" not in p.read_bytes()
