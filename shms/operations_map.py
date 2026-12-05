"""Approved drawing, selectable equipment and a continuous report-density overlay.

Stored report coordinates remain unchanged. Known asset pins are projected onto the
approved illustration; manually adjusted pins retain their observed map location.
"""

from __future__ import annotations

import io
import json
from collections import Counter
from functools import lru_cache

import numpy as np
from PIL import Image

from . import equipment, heatmap
from .operations import COLORS
from .settings import PACKAGE_DIR

IMAGE_URL = "/static/site_map/approved_refinery.png"


@lru_cache(maxsize=1)
def catalogue() -> dict:
    path = PACKAGE_DIR / "config" / "approved_map.json"
    return json.loads(path.read_text()) if path.exists() else {"assets": [], "label_masks": []}


@lru_cache(maxsize=1)
def _reviewed_points() -> set[tuple[str, str, int, int]]:
    return {(r["id"], r["area_code"], r["x"], r["y"]) for r in catalogue()["assets"] if not r["approximate"]}


def has_registered_point(asset: equipment.Equipment | None) -> bool:
    """Only pre-place a pin for a matching, reviewed point on this illustrative register."""
    return asset is not None and (asset.id, asset.area_code, asset.x, asset.y) in _reviewed_points()


def assets() -> list[dict]:
    projected = {a["id"]: a for a in catalogue()["assets"]}
    rows = []
    for a in equipment.all_equipment().values():
        detail = projected.get(a.id, {})
        rows.append(
            {
                "id": a.id,
                "name": a.name,
                "label": detail.get("display_label", a.label),
                "area_code": a.area_code,
                "kind": a.kind,
                "x": a.x,
                "y": a.y,
                "display_x": detail.get("display_x", a.x),
                "display_y": detail.get("display_y", a.y),
                "radius": detail.get("hit_radius", 18),
                "tag": detail.get("visual_tag", a.short_label),
                "note": detail.get("review_note", ""),
                "approximate": detail.get("approximate", False),
                "pin_available": has_registered_point(a),
                "search": " ".join(
                    [
                        a.id,
                        a.label,
                        a.name,
                        a.area_code,
                        *a.aliases,
                        detail.get("display_label", ""),
                        detail.get("visual_tag", ""),
                    ]
                ).lower(),
            }
        )
    return rows


def position(hazard) -> tuple[int | None, int | None]:
    context = getattr(hazard, "intake_context", None) or {}
    if (
        context.get("pin_source") == "manual"
        and hazard.equipment_id == context.get("equipment_id")
        and [hazard.x, hazard.y] == context.get("pin")
    ):
        return hazard.x, hazard.y
    visual = next((r for r in catalogue()["assets"] if r["id"] == hazard.equipment_id), None)
    if visual and (hazard.x, hazard.y) == (visual["x"], visual["y"]):
        return visual["display_x"], visual["display_y"]
    return hazard.x, hazard.y


def payload(overview: dict) -> dict:
    result = assets()
    cases = []
    for row in overview["map_rows"]:
        h = row["hazard"]
        x, y = position(h)
        cases.append(
            {
                "id": h.id,
                "asset_id": h.equipment_id,
                "area": h.area.code,
                "x": x,
                "y": y,
                "score": row["score"],
                "level": row["level"],
                "state": row["state"],
                "overdue": row["overdue"],
                "category": h.category_code,
            }
        )
    for a in result:
        matching = [r for r in cases if r["asset_id"] == a["id"]]
        active = [r for r in matching if r["state"] != "closed"]
        top = max(matching, key=lambda r: r["score"], default=None)
        a.update(
            count=len(matching),
            active=len(active),
            level=top["level"] if top else None,
            score=top["score"] if top else None,
            color=COLORS.get(top["level"], "#758599") if top else "#758599",
            cases=matching,
        )
    return {
        "assets": result,
        "cases": cases,
        "masks": catalogue().get("label_masks", []),
        "unlocated": sum(r["x"] is None or r["y"] is None for r in cases),
        "types": dict(Counter(a["kind"] for a in result)),
    }


def density(overview: dict, project=position) -> np.ndarray:
    grid = np.zeros(heatmap._grid())
    rows, cols = grid.shape
    for row in overview["map_rows"]:
        x, y = project(row["hazard"])
        if x is None or y is None:
            continue
        weight = row["score"]
        if row["state"] in ("open", "planned"):
            weight *= 2 if row["level"] in ("High", "Extreme") else 1
            weight *= 1.5 if row["overdue"] else 1
        elif row["state"] == "closed":
            weight *= 0.25
        grid[min(rows - 1, max(0, int(y) // 4)), min(cols - 1, max(0, int(x) // 4))] += weight
    return np.clip(heatmap._blur(grid, 7.5) / heatmap._reference_peak(), 0, 1)


def png(overview: dict, project=position) -> bytes:
    field = density(overview, project)
    stops = (
        (0, (35, 155, 99)),
        (0.25, (169, 202, 62)),
        (0.5, (244, 218, 43)),
        (0.72, (237, 148, 33)),
        (1, (210, 47, 50)),
    )
    rgba = np.zeros((*field.shape, 4), dtype=np.uint8)
    for (lo, c0), (hi, c1) in zip(stops, stops[1:], strict=False):
        selected = (field >= lo) & (field <= hi)
        t = ((field - lo) / (hi - lo))[selected, None]
        rgba[selected, :3] = (np.array(c0) * (1 - t) + np.array(c1) * t).astype(np.uint8)
    rgba[:, :, 3] = np.where(field > 0.008, np.sqrt(field) * 205, 0).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(rgba).resize((836, 471), Image.Resampling.BILINEAR).save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def projected_equipment(db, hazards=None) -> list[dict]:
    """Display projection only; the equipment register and stored report pins stay intact."""
    visual = {a["id"]: a for a in assets()}
    result = equipment.overview(db, hazards)
    for row in result:
        a = visual[row["id"]]
        row.update(
            stored_x=row["x"],
            stored_y=row["y"],
            x=a["display_x"],
            y=a["display_y"],
            hit_radius=a["radius"],
            approximate=a["approximate"],
        )
    return result


def legacy_rows(heat) -> dict:
    return {
        "map_rows": [
            {
                "hazard": h,
                "score": h.risk_score or 0,
                "level": h.risk_level,
                "state": h.status.value,
                "overdue": heatmap.is_overdue(h, heat.now),
            }
            for h in heat.hazards
        ]
    }
