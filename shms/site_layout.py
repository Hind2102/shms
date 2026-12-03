"""Illustrative site geometry shared by the equipment plan, report form, heat map and board.

Zones (project-defined reporting polygons), road centre-lines and the gate are traced in the image's own pixels
(origin top left) and stored in ``shms/config/site_zones.json``; the image is ``shms/static/site_map/``. The image is
the owner-selected detailed refinery illustration (see docs/site_layout.md). Positions are not surveyed.
Legacy routing helpers remain for historical geometry tests, but the product does not provide route guidance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from heapq import heappop, heappush

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Area, Hazard
from .settings import PACKAGE_DIR

CONFIG_FILE = PACKAGE_DIR / "config" / "site_zones.json"
_CFG = json.loads(CONFIG_FILE.read_text())
MAP_URL = _CFG["image"]["url"]
EQUIPMENT_MAP_URL = "/static/site_map/equipment_plan.svg"
VIEW_W, VIEW_H = _CFG["image"]["width"], _CFG["image"]["height"]
TITLE_STRIP_H = _CFG["image"]["title_strip_h"]  # the image's own title strip; hidden, the page heading names the site
# Zoom cap: beyond this many screen pixels per image pixel the image looks blurred (no larger source exists).
MAX_ZOOM_PX = _CFG["image"]["max_zoom_px_per_image_px"]
FOOTER_NOTE = (
    "Synthetic alumina-refinery plan with illustrative equipment locations. "
    "Recorded hazard hotspots support review; they do not establish conditions for entry or surveyed positions."
)

GATE = tuple(_CFG["gate"])  # south gate: main access road meets the southern perimeter road
ADJACENT = 30  # a road centre-line within this distance of a zone serves (and passes beside) that zone

Point = tuple[int, int]
Segment = tuple[Point, Point]


@dataclass(frozen=True)
class Zone:
    code: str
    name: str
    points: tuple[Point, ...]
    reporting: bool

    @cached_property
    def x(self) -> int:
        return min(p[0] for p in self.points)

    @cached_property
    def y(self) -> int:
        return min(p[1] for p in self.points)

    @cached_property
    def w(self) -> int:
        return max(p[0] for p in self.points) - self.x

    @cached_property
    def h(self) -> int:
        return max(p[1] for p in self.points) - self.y

    @property
    def points_attr(self) -> str:
        return " ".join(f"{x},{y}" for x, y in self.points)

    @property
    def centre(self) -> Point:
        return (self.x + self.w // 2, self.y + self.h // 2)

    def edges(self) -> list[Segment]:
        return list(zip(self.points, self.points[1:] + self.points[:1], strict=True))

    def contains(self, px: float, py: float) -> bool:
        """Point in polygon; points on the outline count as inside."""
        if any(_dist_point_segment((px, py), e) < 1e-9 for e in self.edges()):
            return True
        inside = False
        for (x1, y1), (x2, y2) in self.edges():
            if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
        return inside

    def distance(self, p: tuple[float, float]) -> float:
        return 0.0 if self.contains(*p) else min(_dist_point_segment(p, e) for e in self.edges())


def _dist_point_segment(p: tuple[float, float], seg: Segment) -> float:
    (x1, y1), (x2, y2) = seg
    dx, dy = x2 - x1, y2 - y1
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) / (dx * dx + dy * dy)))
    return ((p[0] - x1 - t * dx) ** 2 + (p[1] - y1 - t * dy) ** 2) ** 0.5


def _load() -> tuple[tuple[Zone, ...], tuple[Segment, ...]]:
    zones = tuple(
        Zone(code, z["name"], tuple((int(x), int(y)) for x, y in z["polygon"]), True)
        for code, z in _CFG["zones"].items()
    )
    segments: list[Segment] = []
    for (x1, y1), (x2, y2) in _CFG["roads"]:
        a, b = (int(x1), int(y1)), (int(x2), int(y2))
        segments.append((min(a, b), max(a, b)))
    x0, y0, x1, y1 = _CFG["perimeter"]  # perimeter road (rounded corners treated as square: indicative only)
    segments += [((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))]
    return zones, tuple(segments)


ZONES, ROADS = _load()
REPORTING: dict[str, Zone] = {z.code: z for z in ZONES if z.reporting}


def zone(code: str) -> Zone | None:
    return next((z for z in ZONES if z.code == code), None)


def _is_h(seg: Segment) -> bool:
    return seg[0][1] == seg[1][1]


def _on(seg: Segment, p: Point) -> bool:
    (x1, y1), (x2, y2) = seg
    return (y1 == y2 == p[1] and x1 <= p[0] <= x2) or (x1 == x2 == p[0] and y1 <= p[1] <= y2)


def _seg_zone_distance(seg: Segment, z: Zone) -> float:
    """Shortest distance between a road centre-line and a zone outline (0 if they touch)."""
    d = min(_dist_point_segment(c, seg) for c in z.points)
    return min(d, *(_dist_point_segment(end, e) for end in seg for e in z.edges()))


def entrances(z: Zone) -> list[Point]:
    """Where each road beside the zone meets it: the zone centre projected onto that road, kept beside the zone."""
    out = []
    for seg in ROADS:
        if _seg_zone_distance(seg, z) > ADJACENT:
            continue
        (x1, y1), (x2, y2) = seg
        if _is_h(seg):
            p = (max(x1, z.x, min(x2, z.x + z.w, z.centre[0])), y1)
            p = (min(p[0], x2, z.x + z.w), y1)
        else:
            p = (x1, max(y1, z.y, min(y2, z.y + z.h, z.centre[1])))
            p = (x1, min(p[1], y2, z.y + z.h))
        if _on(seg, p) and p not in out:
            out.append(p)
    return out


def _split_points(seg: Segment) -> list[Point]:
    pts = {seg[0], seg[1]}
    for other in ROADS:  # junctions
        for cand in ((other[0][0], seg[0][1]), (seg[0][0], other[0][1])):
            if _on(seg, cand) and _on(other, cand):
                pts.add(cand)
    for z in ZONES:  # zone extents, so every piece of road is either fully beside a zone or not
        for c in (z.x, z.x + z.w) if _is_h(seg) else (z.y, z.y + z.h):
            cand = (c, seg[0][1]) if _is_h(seg) else (seg[0][0], c)
            if _on(seg, cand):
                pts.add(cand)
        pts.update(p for p in entrances(z) if _on(seg, p))
    return sorted(pts)


def road_edges() -> list[Segment]:
    """The road graph: every centre-line split at junctions, zone extents and zone entrances."""
    edges = []
    for seg in ROADS:
        pts = _split_points(seg)
        edges.extend(zip(pts, pts[1:], strict=False))
    return edges


EDGES = road_edges()


def flagged_areas(db: Session) -> set[str]:
    """Areas with an active (open, planned or awaiting verification) High or Extreme hazard, any report date."""
    from .services import ACTIVE

    return set(
        db.scalars(
            select(Area.code)
            .join(Hazard)
            .where(Hazard.status.in_(ACTIVE), Hazard.risk_level.in_(("High", "Extreme")))
            .distinct()
        )
    )


def blocked_edges(flagged: set[str]) -> set[Segment]:
    zones = [z for z in ZONES if z.code in flagged]
    return {
        e
        for e in EDGES
        if any(z.distance(((e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2)) < ADJACENT for z in zones)
    }


def _doorway(z: Zone, entrance: Point) -> Point:
    """The point on the zone outline nearest to its road entrance (end of the drawn route)."""
    return (min(max(entrance[0], z.x), z.x + z.w), min(max(entrance[1], z.y), z.y + z.h))


def _simplify(path: list[Point]) -> list[Point]:
    """Drop repeated points and points in the middle of a straight run (same drawing, shorter markup)."""
    out: list[Point] = []
    for p in path:
        if out and p == out[-1]:
            continue
        if len(out) >= 2 and (out[-2][0] == out[-1][0] == p[0] or out[-2][1] == out[-1][1] == p[1]):
            out[-1] = p
        else:
            out.append(p)
    return out


def walk_route(code: str, flagged: set[str]) -> list[Point]:
    """Shortest road route from the south gate to the destination, avoiding every road beside a zone with active
    High or Extreme hazards. Empty if the destination is unknown, not a reporting zone, flagged or unreachable."""
    dest = REPORTING.get(code)
    if dest is None or code in flagged:
        return []
    targets = set(entrances(dest))
    blocked = blocked_edges(flagged)
    graph: dict[Point, list[Point]] = {}
    for a, b in EDGES:
        if (a, b) not in blocked:
            graph.setdefault(a, []).append(b)
            graph.setdefault(b, []).append(a)
    queue = [(0, GATE)]
    distance = {GATE: 0}
    parent: dict[Point, Point] = {}
    while queue:
        cost, node = heappop(queue)
        if node in targets:
            path = [node]
            while path[-1] != GATE:
                path.append(parent[path[-1]])
            return _simplify([*path[::-1], _doorway(dest, node)])
        if cost != distance[node]:
            continue
        for other in graph.get(node, []):
            new = cost + abs(node[0] - other[0]) + abs(node[1] - other[1])
            if other not in distance or new < distance[other]:
                distance[other] = new
                parent[other] = node
                heappush(queue, (new, other))
    return []
