"""Equipment-first vector view. Display geometry never rewrites report coordinates."""

from __future__ import annotations

import math

from . import operations_map, site_layout

# Indicative process layout, deliberately not a surveyed or navigable site plan.
BOXES = {
    "BXH": (40, 90, 950, 135),
    "TNK": (1020, 90, 250, 135),
    "LIM": (1300, 90, 260, 135),
    "DIG": (40, 265, 300, 405),
    "GRD": (370, 265, 270, 170),
    "EVP": (670, 265, 320, 170),
    "CLR": (370, 475, 270, 195),
    "PRC": (670, 475, 320, 195),
    "PWR": (1020, 265, 250, 170),
    "CAL": (1020, 475, 250, 195),
    "HYD": (40, 710, 600, 190),
    "FLT": (670, 710, 150, 190),
    "ALS": (850, 710, 420, 190),
    "WKS": (1300, 265, 260, 170),
    "LAB": (1300, 475, 260, 195),
    "WTR": (1300, 710, 260, 190),
}


def assets() -> list[dict]:
    result = operations_map.assets()
    for code, (x, y, w, h) in BOXES.items():
        group = sorted((a for a in result if a["area_code"] == code), key=lambda a: (a["kind"], a["id"]))
        cols = max(1, math.ceil(math.sqrt(len(group) * (w - 30) / (h - 48))))
        rows = max(1, math.ceil(len(group) / cols))
        cw, ch = (w - 24) / cols, (h - 46) / rows
        for i, a in enumerate(group):
            a.update(
                display_x=round(x + 12 + cw * (i % cols + 0.5)),
                display_y=round(y + 36 + ch * (i // cols + 0.5)),
                radius=round(min(19, cw * 0.31, ch * 0.30), 1),
                tag=a["id"].split("-", 1)[-1],
                approximate=False,
            )
    return result


def zones() -> dict:
    return {
        code: {"code": code, "name": site_layout.REPORTING[code].name, "x": x, "y": y, "w": w, "h": h}
        for code, (x, y, w, h) in BOXES.items()
    }


def projector():
    display = {a["id"]: a for a in assets()}

    def project(hazard):
        a = display.get(hazard.equipment_id)
        if a and (hazard.x, hazard.y) == (a["x"], a["y"]):
            return a["display_x"], a["display_y"]
        if hazard.x is None or hazard.y is None:
            return None, None
        code = hazard.area.code
        original = site_layout.REPORTING[code]
        x, y, w, h = BOXES[code]
        return x + (hazard.x - original.x) / original.w * w, y + (hazard.y - original.y) / original.h * h

    return project


def position(hazard) -> tuple[float | None, float | None]:
    return projector()(hazard)


def payload(overview: dict) -> dict:
    result = operations_map.payload(overview)
    display = {a["id"]: a for a in assets()}
    for a in result["assets"]:
        a.update({k: display[a["id"]][k] for k in ("display_x", "display_y", "radius", "tag", "approximate")})
    project = projector()
    for row, case in zip(overview["map_rows"], result["cases"], strict=True):
        case["x"], case["y"] = project(row["hazard"])
    result["zones"] = zones()
    result["masks"] = []
    return result


def png(overview: dict) -> bytes:
    return operations_map.png(overview, project=projector())
