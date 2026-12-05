"""Versioned equipment register, conservative GPS suggestions and case recurrence.

Plan coordinates are illustrative. GPS matching is available only for assets whose
surveyed latitude/longitude have explicitly been configured. It never uses the
upload device's position to identify where an older photo was taken.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Hazard, Status
from .settings import PACKAGE_DIR

REGISTER = PACKAGE_DIR / "config" / "equipment.json"
ADDITIONS = PACKAGE_DIR / "config" / "equipment_additions.json"


@dataclass(frozen=True)
class Equipment:
    id: str
    name: str
    area_code: str
    kind: str
    x: int
    y: int
    latitude: float | None = None
    longitude: float | None = None
    gps_radius_m: float = 25
    aliases: tuple[str, ...] = ()
    map_label: str | None = None
    map_name: str | None = None

    @property
    def label(self) -> str:
        """Friendly display name; the stable equipment ID and historical name never change."""
        return self.map_name or self.name

    @property
    def short_label(self) -> str:
        if self.map_label and self.kind in ("tank", "pump"):
            code = self.map_label.removeprefix("DEMO-")
            return code[0] + str(int(code[1:]))
        if self.map_name and self.map_name.split()[-1].isdigit():
            return self.map_name[0] + self.map_name.split()[-1]
        return self.id.split("-", 1)[-1]


def all_equipment(path: Path | None = None) -> dict[str, Equipment]:
    """Default: all selectable assets. An explicit file loads only that register (frozen demo seed)."""
    data = json.loads((path or REGISTER).read_text())
    labels = {}
    if path is None:
        extra = json.loads(ADDITIONS.read_text())
        labels = extra["display_labels"]
        unknown = set(labels) - {row["id"] for row in data["assets"]}
        if unknown:
            raise ValueError(f"Display labels refer to unknown equipment: {sorted(unknown)}")
        data["assets"].extend(extra["assets"])
    out = {}
    for row in data["assets"]:
        if row["id"] in labels:
            row = {**row, "map_name": labels[row["id"]]}
        item = Equipment(**{**row, "aliases": tuple(row.get("aliases", []))})
        if item.id in out:
            raise ValueError(f"Duplicate equipment ID: {item.id}")
        if (item.latitude is None) != (item.longitude is None):
            raise ValueError(f"Incomplete GPS coordinates: {item.id}")
        if item.latitude is not None and not (
            math.isfinite(item.latitude)
            and math.isfinite(item.longitude)
            and -90 <= item.latitude <= 90
            and -180 <= item.longitude <= 180
        ):
            raise ValueError(f"Invalid GPS coordinates: {item.id}")
        out[item.id] = item
    return out


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p, q = math.radians(lat1), math.radians(lat2)
    a = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(max(0, a))))


def gps_candidates(latitude: float | None, longitude: float | None, assets: dict | None = None) -> list[dict]:
    """All registered assets in range, ordered by distance. Multiple matches require a choice."""
    if (
        latitude is None
        or longitude is None
        or not (
            math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180
        )
    ):
        return []
    candidates = []
    for asset in (all_equipment() if assets is None else assets).values():
        if asset.latitude is None or asset.longitude is None:
            continue
        d = distance_m(latitude, longitude, asset.latitude, asset.longitude)
        if d <= asset.gps_radius_m:
            candidates.append({**asdict(asset), "distance_m": round(d, 1)})
    return sorted(candidates, key=lambda a: (a["distance_m"], a["id"]))


def case_history(db: Session, equipment_id: str | None, exclude_id: int | None = None) -> list[Hazard]:
    if not equipment_id:
        return []
    query = select(Hazard).where(Hazard.equipment_id == equipment_id, Hazard.status != Status.DRAFT)
    if exclude_id is not None:
        query = query.where(Hazard.id != exclude_id)
    return list(db.scalars(query.order_by(Hazard.created_at.desc()).limit(100)))


def other_equipment_events(db: Session, h: Hazard) -> list[Hazard]:
    """Cases on the same equipment from a different shared observation."""
    root = h.source_case_id or h.id
    return [case for case in case_history(db, h.equipment_id, h.id) if (case.source_case_id or case.id) != root]


def overview(db: Session, hazards: list[Hazard] | None = None) -> list[dict]:
    """Counts are distinct report IDs, not incident probabilities or an inferred root cause."""
    rows = list(db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT))) if hazards is None else hazards
    result = []
    assets = all_equipment()
    for asset in assets.values():
        cases = [h for h in rows if h.equipment_id == asset.id]
        active = [h for h in cases if h.status != Status.CLOSED]
        highest = max(active, key=lambda h: h.risk_score or 0, default=None)
        result.append(
            {
                **asdict(asset),
                "label": asset.label,
                "short_label": asset.short_label,
                # Dense tank/pump groups need non-overlapping selection targets.
                "hit_radius": min(
                    23,
                    min(
                        (
                            math.hypot(asset.x - other.x, asset.y - other.y) * 0.44
                            for other in assets.values()
                            if other.id != asset.id
                        ),
                        default=23,
                    ),
                ),
                "count": len(cases),
                "active": len(active),
                "highest": highest.risk_level if highest else None,
                "score": highest.risk_score if highest else None,
                "repeated": len(cases) >= 2,
            }
        )
    # Stable area/type/numeric label order makes Tank 1, 2, 3... easy to find.
    return sorted(
        result,
        key=lambda a: (
            a["area_code"],
            {"tank": 0, "pump": 1, "equipment": 2}[a["kind"]],
            [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", a["label"].lower())],
        ),
    )
