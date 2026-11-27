"""Build GTFS shapes from cached OpenStreetMap ``route=tram`` relations (ODbL).

Each relation's track ways are stitched into one ordered polyline, and all relations are merged
into one directed track graph. A trip's stops are map-matched onto that graph, so a trip may use
track that belongs to another line's relation. Geometry is read from a cache file
(``data/sources/osm-tram-relations.json``) so builds are offline and repeatable.
"""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass
from math import cos, hypot, radians
from pathlib import Path

LatLon = tuple[float, float]
MAX_GAP_M = 150.0        # largest straight-line bridge between consecutive ways (data shows ~60 m)
MAX_STOP_OFFSET_M = 80.0  # a stop further than this from the track does not belong to the relation
MIN_POINT_SPACING_M = 0.5  # drop shape points closer than this (validator flags near-duplicates)


class ShapeError(ValueError):
    pass


@dataclass(frozen=True)
class RelationLine:
    line: str
    relation_id: int
    colour: str
    points: tuple[LatLon, ...]


def _xy(p: LatLon, lat0: float) -> tuple[float, float]:
    return p[1] * 111320.0 * cos(radians(lat0)), p[0] * 110540.0


def distance_m(a: LatLon, b: LatLon) -> float:
    return _dist(a, b)


def _dist(a: LatLon, b: LatLon) -> float:
    ax, ay = _xy(a, a[0])
    bx, by = _xy(b, a[0])
    return hypot(ax - bx, ay - by)


def stitch(ways: list[list[LatLon]]) -> list[LatLon]:
    """Chain ways into one polyline, flipping ways as needed and bridging gaps up to MAX_GAP_M."""
    if not ways:
        raise ShapeError("no ways to stitch")
    first = list(ways[0])
    if len(ways) > 1:
        nxt = ways[1]
        near_end = min(_dist(first[-1], nxt[0]), _dist(first[-1], nxt[-1]))
        near_start = min(_dist(first[0], nxt[0]), _dist(first[0], nxt[-1]))
        if near_start < near_end:
            first.reverse()
    line = first
    for way in ways[1:]:
        way = list(way)
        if _dist(line[-1], way[-1]) < _dist(line[-1], way[0]):
            way.reverse()
        gap = _dist(line[-1], way[0])
        if gap > MAX_GAP_M:
            raise ShapeError(f"gap of {gap:.0f} m between ways")
        line.extend(way[1:] if gap < 0.5 else way)
    return line


def load_relations(path: Path) -> list[RelationLine]:
    data = json.loads(Path(path).read_text())
    out = []
    for el in data["elements"]:
        ref = el.get("tags", {}).get("ref")
        ways = [[(p["lat"], p["lon"]) for p in m["geometry"]]
                for m in el.get("members", []) if m["type"] == "way" and m["role"] == "" and m.get("geometry")]
        if not ref or not ways:
            continue
        colour = el["tags"].get("colour", "").lstrip("#").upper()
        out.append(RelationLine(ref, el["id"], colour, tuple(stitch(ways))))
    return out


def project(point: LatLon, line: list[LatLon] | tuple[LatLon, ...]) -> tuple[float, float]:
    """Return (distance along ``line`` in metres, offset from ``line`` in metres) for the nearest point."""
    best_off, best_s, run = float("inf"), 0.0, 0.0
    for a, b in zip(line, line[1:]):
        t, off, seg = _snap(point, a, b)
        if off < best_off:
            best_off, best_s = off, run + t * seg
        run += seg
    return best_s, best_off


def _snap(point: LatLon, a: LatLon, b: LatLon) -> tuple[float, float, float]:
    """Fraction ``t`` along a->b of the point's nearest spot, its offset in metres, and a->b length."""
    lat0 = point[0]
    px, py = _xy(point, lat0)
    ax, ay = _xy(a, lat0)
    bx, by = _xy(b, lat0)
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
    return t, hypot(px - (ax + t * dx), py - (ay + t * dy)), hypot(dx, dy)


@dataclass(frozen=True)
class _Candidate:
    edge: int
    t: float
    offset: float
    point: LatLon


class TrackGraph:
    """Directed track graph: every relation's stitched polyline, in travel direction, merged by node.

    ``route`` map-matches a stop sequence onto it: each stop may attach to one of its few nearest
    edges, and the cheapest consistent chain of shortest paths (Viterbi) wins. Relations of
    different lines therefore join up, so a trip may use track that belongs to another line.
    """

    OFFSET_WEIGHT = 2.0
    CANDIDATES = 3

    def __init__(self, relations: list[RelationLine]):
        self.nodes: list[LatLon] = []
        self._index: dict[LatLon, int] = {}
        self.edges: list[tuple[int, int, float]] = []
        self.adj: list[list[tuple[int, float]]] = []
        seen: set[tuple[int, int]] = set()
        for rel in relations:
            for a, b in zip(rel.points, rel.points[1:]):
                u, v = self._node(a), self._node(b)
                if u == v or (u, v) in seen:
                    continue
                seen.add((u, v))
                length = _dist(self.nodes[u], self.nodes[v])
                self.edges.append((u, v, length))
                self.adj[u].append((v, length))
        self._runs: dict[int, tuple[dict[int, float], dict[int, int]]] = {}

    def _node(self, p: LatLon) -> int:
        key = (round(p[0], 7), round(p[1], 7))
        if key not in self._index:
            self._index[key] = len(self.nodes)
            self.nodes.append(p)
            self.adj.append([])
        return self._index[key]

    def _candidates(self, point: LatLon) -> list[_Candidate]:
        found = []
        for i, (u, v, _) in enumerate(self.edges):
            t, off, _seg = _snap(point, self.nodes[u], self.nodes[v])
            if off <= MAX_STOP_OFFSET_M:
                a, b = self.nodes[u], self.nodes[v]
                found.append(_Candidate(i, t, off, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))))
        return sorted(found, key=lambda c: c.offset)[: self.CANDIDATES]

    def _dijkstra(self, source: int) -> tuple[dict[int, float], dict[int, int]]:
        if source not in self._runs:
            dist, parent, heap = {source: 0.0}, {}, [(0.0, source)]
            while heap:
                d, u = heapq.heappop(heap)
                if d > dist.get(u, float("inf")):
                    continue
                for v, w in self.adj[u]:
                    if d + w < dist.get(v, float("inf")):
                        dist[v], parent[v] = d + w, u
                        heapq.heappush(heap, (d + w, v))
            self._runs[source] = (dist, parent)
        return self._runs[source]

    def _hop(self, a: _Candidate, b: _Candidate) -> tuple[float, list[LatLon]] | None:
        ua, va, la = self.edges[a.edge]
        ub, vb, lb = self.edges[b.edge]
        if a.edge == b.edge and b.t >= a.t:
            return (b.t - a.t) * la, [a.point, b.point]
        dist, parent = self._dijkstra(va)
        if ub not in dist:
            return None
        chain, n = [ub], ub
        while n != va:
            n = parent[n]
            chain.append(n)
        chain.reverse()
        return ((1 - a.t) * la + dist[ub] + b.t * lb,
                [a.point] + [self.nodes[n] for n in chain] + [b.point])

    def route(self, stops: list[LatLon]) -> list[LatLon] | None:
        """Shape through ``stops`` in order, or None if no consistent path exists."""
        cands = [self._candidates(s) for s in stops]
        if len(stops) < 2 or any(not c for c in cands):
            return None
        cost = [self.OFFSET_WEIGHT * c.offset for c in cands[0]]
        back: list[list[tuple[int, list[LatLon]] | None]] = []
        for i in range(1, len(stops)):
            new = [float("inf")] * len(cands[i])
            link: list[tuple[int, list[LatLon]] | None] = [None] * len(cands[i])
            for j, cj in enumerate(cands[i - 1]):
                if cost[j] == float("inf"):
                    continue
                for k, ck in enumerate(cands[i]):
                    hop = self._hop(cj, ck)
                    if hop is None:
                        continue
                    total = cost[j] + hop[0] + self.OFFSET_WEIGHT * ck.offset
                    if total < new[k]:
                        new[k], link[k] = total, (j, hop[1])
            cost = new
            back.append(link)
        if min(cost) == float("inf"):
            return None
        k = cost.index(min(cost))
        pieces: list[list[LatLon]] = []
        for link in reversed(back):
            j, geometry = link[k]
            pieces.append(geometry)
            k = j
        points: list[LatLon] = []
        for piece in reversed(pieces):
            for p in piece:
                if not points or _dist(points[-1], p) >= MIN_POINT_SPACING_M:
                    points.append(p)
        return points


def text_colour(hex_colour: str) -> str:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))
    return "000000" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "FFFFFF"
