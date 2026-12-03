"""Versioned equipment register, conservative GPS suggestions and case recurrence.

Plan coordinates are illustrative. GPS matching is available only for assets whose
surveyed latitude/longitude have explicitly been configured. It never uses the
upload device's position to identify where an older photo was taken.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Hazard, Status
from .settings import PACKAGE_DIR

REGISTER = PACKAGE_DIR / "config" / "equipment.json"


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


def all_equipment(path: Path | None = None) -> dict[str, Equipment]:
    data = json.loads((path or REGISTER).read_text())
    out = {}
    for row in data["assets"]:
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


def overview(db: Session, hazards: list[Hazard] | None = None) -> list[dict]:
    """Counts are distinct report IDs, not incident probabilities or an inferred root cause."""
    rows = list(db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT))) if hazards is None else hazards
    result = []
    for asset in all_equipment().values():
        cases = [h for h in rows if h.equipment_id == asset.id]
        active = [h for h in cases if h.status != Status.CLOSED]
        highest = max(active, key=lambda h: h.risk_score or 0, default=None)
        result.append(
            {
                **asdict(asset),
                "count": len(cases),
                "active": len(active),
                "highest": highest.risk_level if highest else None,
                "score": highest.risk_score if highest else None,
                "repeated": len(cases) >= 2,
            }
        )
    return sorted(result, key=lambda a: (-a["active"], -a["count"], a["id"]))
