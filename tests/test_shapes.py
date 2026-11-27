import json
from pathlib import Path

import pytest

from supertram_gtfs.shapes import (
    RelationLine, ShapeError, TrackGraph, load_relations, project, stitch,
)

FIX = Path(__file__).parent / "fixtures/osm/mini-relations.json"
LINE = [(53.0, -1.0), (53.0, -0.99), (53.0, -0.98)]  # east along a parallel, ~0.00001 deg ≈ 0.67 m


def test_stitch_orients_and_joins_ways():
    a, b, c = (53.0, -1.0), (53.0, -0.99), (53.0, -0.98)
    assert stitch([[a, b], [c, b]]) == [a, b, c]


def test_stitch_gap_too_large_raises():
    with pytest.raises(ShapeError):
        stitch([[(53.0, -1.0), (53.0, -0.99)], [(53.5, -1.0), (53.5, -0.99)]])


def test_stitch_bridges_a_small_gap():
    line = stitch([[(53.0, -1.0), (53.0, -0.99)], [(53.0004, -0.99), (53.0004, -0.98)]])
    assert len(line) == 4


def test_project_returns_distance_along_and_offset():
    s, off = project((53.0003, -0.995), LINE)
    total = project(LINE[-1], LINE)[0]
    assert s == pytest.approx(total / 4, rel=0.02)
    assert 30 < off < 40  # 0.0003 deg of latitude ≈ 33 m


def test_load_relations_reads_ref_colour_and_skips_platforms():
    rels = load_relations(FIX)
    assert [r.line for r in rels] == ["TT", "TT"]
    assert rels[0].colour == "000000"
    assert rels[0].points[0] == (53.4010, -1.4690)
    assert rels[1].points[0] == (53.3815, -1.4685)


def rel(line, pts, rid=1):
    return RelationLine(line, rid, "", tuple(pts))


EAST = [(53.0, round(-1.000 + i * 0.002, 6)) for i in range(11)]  # a straight eastbound track, ~134 m per step


def test_route_follows_the_track_between_stops():
    g = TrackGraph([rel("X", EAST)])
    shape = g.route([(53.00005, -0.995), (53.00005, -0.980)])
    assert shape[0] == pytest.approx((53.0, -0.995), abs=1e-5)
    assert shape[-1] == pytest.approx((53.0, -0.980), abs=1e-5)
    assert (53.0, -0.994) in shape and (53.0, -0.982) in shape
    assert all(a != b for a, b in zip(shape, shape[1:]))  # no repeated points


def test_route_is_directed_so_opposite_order_is_unreachable_on_a_one_way_relation():
    g = TrackGraph([rel("X", EAST)])
    assert g.route([(53.0, -0.980), (53.0, -0.995)]) is None


def test_route_uses_the_opposite_relation_for_the_opposite_direction():
    g = TrackGraph([rel("X", EAST, 1), rel("X", EAST[::-1], 2)])
    shape = g.route([(53.0, -0.980), (53.0, -0.995)])
    assert shape[0][1] > shape[-1][1]  # travelling west


def test_route_joins_relations_of_different_lines():
    a = rel("BLUE", EAST[:6], 1)           # -1.000 .. -0.990
    b = rel("YELL", EAST[5:], 2)           # -0.990 .. -0.980 (shares the node at -0.990)
    g = TrackGraph([a, b])
    shape = g.route([(53.0, -0.998), (53.0, -0.982)])
    assert shape is not None and shape[0][1] < -0.997 and shape[-1][1] > -0.983


def test_route_returns_none_when_a_stop_is_far_from_any_track():
    g = TrackGraph([rel("X", EAST)])
    assert g.route([(53.0, -0.995), (53.01, -0.985)]) is None


def test_route_picks_the_candidate_track_that_makes_the_journey_possible():
    # Two parallel one-way tracks ~20 m apart; the second stop is nearer the westbound track,
    # but the journey is eastbound, so the router must use the eastbound one.
    east = rel("X", EAST, 1)
    west = rel("X", [(53.00018, lon) for _, lon in EAST[::-1]], 2)
    g = TrackGraph([east, west])
    shape = g.route([(53.00002, -0.995), (53.00014, -0.980)])
    assert shape is not None and shape[0][1] < shape[-1][1]


def test_route_drops_points_closer_than_half_a_metre():
    from supertram_gtfs.shapes import distance_m

    kinked = EAST[:5] + [(53.0, round(EAST[4][1] + 0.000003, 7))] + EAST[5:]  # extra node ~0.2 m on
    shape = TrackGraph([rel("X", kinked)]).route([(53.0, -0.995), (53.0, -0.982)])
    assert min(distance_m(a, b) for a, b in zip(shape, shape[1:])) >= 0.5
