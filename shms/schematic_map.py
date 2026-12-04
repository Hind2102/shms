"""Interactive Home map geometry in the shared refinery illustration's pixel coordinates."""

from __future__ import annotations

from . import operations_map, site_layout

# Leave headroom for the map controls and room below for pumps along the service road.
# These are camera bounds; the selectable area outlines use the reporting polygons themselves.
BOXES = {code: (zone.x, zone.y - 32, zone.w, zone.h + 44) for code, zone in site_layout.REPORTING.items()}

# At this radius neighbouring equipment markers remain individually selectable on the drawing.
MARKER_RADIUS = 4
position = operations_map.position
png = operations_map.png


def assets() -> list[dict]:
    return [{**asset, "radius": MARKER_RADIUS} for asset in operations_map.assets()]


def payload(overview: dict) -> dict:
    data = operations_map.payload(overview)
    for asset in data["assets"]:
        asset["radius"] = MARKER_RADIUS
    data["zones"] = {
        code: {"code": code, "name": site_layout.REPORTING[code].name, "x": x, "y": y, "w": w, "h": h}
        for code, (x, y, w, h) in BOXES.items()
    }
    return data
