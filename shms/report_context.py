"""Editable observation context, preserving the original photo metadata."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime

from sqlalchemy.orm import Session

from . import equipment, services
from .models import Area, Hazard, Role, Status, User
from .settings import get_settings


def observation_time(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).isoformat(timespec="seconds")
    except ValueError as exc:
        raise services.WorkflowError("Enter a valid observation date and time") from exc


def update_draft(
    db: Session,
    h: Hazard,
    actor: User,
    *,
    area_id: int | None = None,
    equipment_id: str | None = None,
    observed_at: str | None = None,
    latitude: str | None = None,
    longitude: str | None = None,
) -> None:
    if h.status != Status.DRAFT:
        raise services.WorkflowError("Observation details can only be changed before confirmation")
    if actor.id != h.reporter_id and actor.role != Role.SUPERVISOR:
        raise services.PermissionDenied("Only the reporter or supervisor can change the observation")
    area = db.get(Area, area_id) if area_id is not None else h.area
    if area is None:
        raise services.WorkflowError("Choose a reporting area")
    asset = equipment.all_equipment().get(equipment_id) if equipment_id else None
    if equipment_id and (asset is None or asset.area_code != area.code):
        raise services.WorkflowError("The selected equipment belongs to a different area")
    when = observation_time(observed_at)
    location = None
    if latitude is not None or longitude is not None:
        location = services.parse_device_location(latitude or "", longitude or "", "")
    changes = []
    if area.id != h.area_id:
        changes.append(f"area {h.area.code} -> {area.code}")
        h.area, h.x, h.y = area, None, None
        # An area change cannot preserve an asset from the previous area.
        h.equipment_id = None
        suggestions = services.stored_suggestions(h)
        for suggestion in suggestions:
            suggestion["required"] = suggestion["code"] in area.check_codes
        h.ai_suggestions = json.dumps(suggestions)
        top = max((s for s in suggestions if s.get("required")), key=lambda s: s["confidence"], default=None)
        h.ai_top_code = top["code"] if top else None
    if equipment_id is not None and equipment_id != (h.equipment_id or ""):
        changes.append(f"equipment {h.equipment_id or 'not recorded'} -> {equipment_id or 'not recorded'}")
        h.equipment_id = equipment_id or None
        h.x, h.y = (asset.x, asset.y) if asset else (None, None)
    if observed_at is not None and when != h.observed_at:
        changes.append(f"observation time {h.observed_at or 'unknown'} -> {when or 'unknown'}")
        h.observed_at, h.observation_source = when, "reporter" if when else None
    if latitude is not None or longitude is not None:
        lat, lon = (location.latitude, location.longitude) if location else (None, None)
        if (lat, lon) != (h.location_latitude, h.location_longitude):
            changes.append("report coordinates corrected by reporter; original photo GPS retained")
            h.location_latitude, h.location_longitude = lat, lon
            h.location_source = "manual" if location else "none"
            h.location_accuracy_m = None
    if changes:
        services._event(db, h, actor, "context_updated", "; ".join(changes))


def context_for_photo(capture) -> dict:
    assets = equipment.all_equipment()
    fixture = get_settings().review_mode and (capture.latitude, capture.longitude) == (0.0, 0.0)
    if fixture:
        # Explicit training fixture, not survey coordinates. Never modifies the register.
        assets = {
            key: replace(assets[key], latitude=lat, longitude=0.0, gps_radius_m=60)
            for key, lat in [("HYD-PU210", 0.0), ("HYD-PU220", 0.0002), ("HYD-DF230", 0.0004)]
        }
    candidates = equipment.gps_candidates(capture.latitude, capture.longitude, assets)
    configured = any(a.latitude is not None for a in assets.values())
    if capture.latitude is None:
        message = "No GPS in this photo. Choose the area and equipment; upload location is not capture location."
    elif not configured:
        message = "Photo GPS found. This synthetic map has no surveyed equipment coordinates; choose the equipment."
    elif not candidates:
        message = "Photo GPS found, but no registered equipment is within its matching radius. Choose the equipment."
    elif len(candidates) > 1:
        message = "Several equipment locations are close to this photo's GPS. Confirm the correct equipment."
    else:
        message = "Nearby equipment suggested from the photo's GPS. Confirm it before submitting."
    if fixture:
        message = "SIMULATED GPS fixture: Pump 210 is the nearest demo asset. These are not refinery coordinates. Choose and confirm an asset below."
    return {
        "captured_at": capture.taken_at,
        "latitude": capture.latitude,
        "longitude": capture.longitude,
        "source": "photo" if capture.latitude is not None else "none",
        "candidates": candidates,
        "equipment_id": candidates[0]["id"] if len(candidates) == 1 else None,
        "message": message,
        "simulated": fixture,
    }
