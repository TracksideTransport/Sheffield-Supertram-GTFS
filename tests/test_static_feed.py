import csv
import zipfile
from pathlib import Path

import pytest

from supertram_gtfs.static_feed import StaticBuildError, build_static
from supertram_gtfs.validate import validate_feed

FIX = Path(__file__).parent / "fixtures/txc"
REPO = Path(__file__).parent.parent


def rows(root, name):
    with open(Path(root) / name, newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def built(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "agency.csv").write_text((REPO / "data/config/agency.csv").read_text())
    (cfg / "stop_coords.csv").write_text(
        "atco,lat,lon\n9400ZZSYCIR1,53.40,-1.47\n9400ZZSYHYP1,53.39,-1.48\n9400ZZSYCAT1,53.3825,-1.4690\n")
    out = tmp_path / "build"
    zip_path = build_static(FIX, cfg, out)
    return out, zip_path, cfg


def test_build_static_writes_required_files(built):
    out, zip_path, _ = built
    names = {p.name for p in (out / "static").iterdir()}
    assert {"agency.txt", "routes.txt", "stops.txt", "trips.txt", "stop_times.txt",
            "calendar_dates.txt", "feed_info.txt"} <= names
    assert set(zipfile.ZipFile(zip_path).namelist()) == names


def test_trip_stop_times_non_decreasing(built):
    out, _, _ = built
    last = {}
    for r in rows(out / "static", "stop_times.txt"):
        h, m, s = (int(x) for x in r["departure_time"].split(":"))
        secs = h * 3600 + m * 60 + s
        assert secs >= last.get(r["trip_id"], -1)
        last[r["trip_id"]] = secs


def test_after_midnight_times_use_24h_plus(built):
    out, _, _ = built
    tt = [r for r in rows(out / "static", "stop_times.txt") if r["trip_id"].endswith("VJ3")]
    assert tt[-1]["arrival_time"] == "24:00:30"


def test_service_dates_apply_day_rules_and_special_days(built):
    out, _, _ = built
    svc = {r["trip_id"].split("_")[-1]: r["service_id"] for r in rows(out / "static", "trips.txt")}
    dates = {}
    for r in rows(out / "static", "calendar_dates.txt"):
        assert r["exception_type"] == "1"
        dates.setdefault(r["service_id"], set()).add(r["date"])
    assert dates[svc["VJ1"]] == {"20261203", "20261204", "20261209", "20261210", "20261211"}
    assert dates[svc["VJ2"]] == {"20261206"}
    assert dates[svc["VJ3"]] == {"20261203", "20261204", "20261205", "20261207", "20261208",
                                 "20261209", "20261210", "20261211", "20261212"}


def test_trips_use_direction_ids_and_headsigns(built):
    out, _, _ = built
    t = rows(out / "static", "trips.txt")[0]
    assert (t["route_id"], t["direction_id"], t["trip_headsign"]) == ("TT", "0", "Cathedral")


def test_every_stop_time_stop_exists_and_internal_validation_passes(built):
    out, _, _ = built
    assert validate_feed(out / "static") == []


def test_validate_feed_reports_unknown_stop(built):
    out, _, _ = built
    (out / "static/stops.txt").write_text("stop_id,stop_name,stop_lat,stop_lon\n")
    assert any("unknown stop" in e for e in validate_feed(out / "static"))


def test_lines_csv_covers_every_route_direction(built):
    out, _, _ = built
    with open(REPO / "data/config/lines.csv", newline="") as f:
        known = {(r["route_id"], r["direction_id"]) for r in csv.DictReader(f)}
    for t in rows(out / "static", "trips.txt"):
        assert (t["route_id"], t["direction_id"]) in known


def test_missing_stop_coordinates_raises(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "agency.csv").write_text((REPO / "data/config/agency.csv").read_text())
    (cfg / "stop_coords.csv").write_text("atco,lat,lon\n9400ZZSYCIR1,53.40,-1.47\n")
    with pytest.raises(StaticBuildError) as err:
        build_static(FIX, cfg, tmp_path / "b")
    assert "9400ZZSYCAT1" in str(err.value)


def test_feed_info_has_version_and_contact_url(built):
    out, _, _ = built
    (info,) = rows(out / "static", "feed_info.txt")
    assert info["feed_version"] == "20261203-20261212"
    assert info["feed_contact_url"].startswith("https://")
    assert "@" not in str(info.values())


@pytest.fixture
def built_with_shapes(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "agency.csv").write_text((REPO / "data/config/agency.csv").read_text())
    (cfg / "stop_coords.csv").write_text(
        "atco,lat,lon\n9400ZZSYCIR1,53.4000,-1.4700\n9400ZZSYHYP1,53.3900,-1.4800\n9400ZZSYCAT1,53.3825,-1.4690\n")
    out = tmp_path / "build"
    build_static(FIX, cfg, out, relations_path=Path(__file__).parent / "fixtures/osm/mini-relations.json")
    return out


def test_shapes_written_and_trips_reference_them(built_with_shapes):
    out = built_with_shapes
    shapes = rows(out / "static", "shapes.txt")
    ids = {r["shape_id"] for r in shapes}
    trips = rows(out / "static", "trips.txt")
    assert ids and {t["shape_id"] for t in trips} <= ids
    for sid in ids:
        pts = [r for r in shapes if r["shape_id"] == sid]
        assert [int(r["shape_pt_sequence"]) for r in pts] == list(range(1, len(pts) + 1))
        dist = [float(r["shape_dist_traveled"]) for r in pts]
        assert dist[0] == 0 and dist == sorted(dist) and dist[-1] > 500


def test_route_colours_and_osm_attribution_when_shapes_built(built_with_shapes):
    out = built_with_shapes
    (route,) = rows(out / "static", "routes.txt")
    assert (route["route_color"], route["route_text_color"]) == ("000000", "FFFFFF")
    (attr,) = rows(out / "static", "attributions.txt")
    assert "OpenStreetMap" in attr["organization_name"] and attr["is_producer"] == "1"


def test_unshapeable_pattern_still_builds_with_empty_shape_id(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "agency.csv").write_text((REPO / "data/config/agency.csv").read_text())
    (cfg / "stop_coords.csv").write_text(
        "atco,lat,lon\n9400ZZSYCIR1,53.4000,-1.4700\n9400ZZSYHYP1,53.5,-1.6\n9400ZZSYCAT1,53.3825,-1.4690\n")
    out = tmp_path / "build"
    build_static(FIX, cfg, out, relations_path=Path(__file__).parent / "fixtures/osm/mini-relations.json")
    assert {t["shape_id"] for t in rows(out / "static", "trips.txt")} == {""}


def test_no_relations_file_means_no_shapes_columns(built):
    out, _, _ = built
    assert not (out / "static/shapes.txt").exists()
    assert "shape_id" not in rows(out / "static", "trips.txt")[0]
