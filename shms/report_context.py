"""Editable observation context, preserving the original photo metadata."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime

from sqlalchemy.orm import Session

from . import equipment, operations_map, services
from .models import Area, Hazard, Role, Status, User
from .settings import get_settings


def intake_pin(
    area: Area, equipment_id: str, x: int | None, y: int | None, source: str | None
) -> tuple[int | None, int | None, str | None]:
    """Resolve the optional illustration point and retain the reporter's choice."""
    if source is None:
        # Older intake clients use a missing pair to request the registered point.
        x, y = services.report_pin(area, equipment_id, x, y)
        return x, y, None
    if source not in {"auto", "equipment", "manual", "none"}:
        raise services.WorkflowError("Choose a registered map point, place a pin or clear it.")
    coordinates = (x, y)
    empty = coordinates == (None, None)
    if source == "none" and not empty:
        raise services.WorkflowError("Clear both coordinates to omit the map pin.")
    asset = equipment.all_equipment().get(equipment_id)
    registered = (asset.x, asset.y) if asset and operations_map.has_registered_point(asset) else None
    if source == "equipment" and (not registered or (not empty and coordinates != registered)):
        raise services.WorkflowError("Choose the registered equipment again or place the pin manually.")
    if registered and (source == "equipment" or (empty and source == "auto")):
        x, y = registered
        source = "equipment"
    else:
        source = "none" if empty else "manual"
    x, y = services.report_pin(area, equipment_id, x, y, use_equipment_point=False)
    return x, y, source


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
        if h.equipment_id:
            changes.append(f"previous equipment {h.equipment_id} cleared")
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
        known = asset and (not (h.intake_context or {}).get("pin_source") or operations_map.has_registered_point(asset))
        h.x, h.y = (asset.x, asset.y) if known else (None, None)
    if observed_at is not None and when != h.observed_at:
        changes.append(f"observation time {h.observed_at or 'unknown'} -> {when or 'unknown'}")
        h.observed_at, h.observation_source = when, "reporter" if when else None
    if latitude is not None or longitude is not None:
        lat, lon = (location.latitude, location.longitude) if location else (None, None)
        if (lat, lon) != (h.location_latitude, h.location_longitude):
            changes.append(
                f"report coordinates ({h.location_source}) {h.location_latitude}, {h.location_longitude} "
                f"-> {lat}, {lon}; original photo GPS retained"
            )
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


def related_observations(db: Session, h: Hazard, actor: User) -> list[Hazard]:
    from sqlalchemy import or_, select

    from . import policy

    root_id = h.source_case_id or h.id
    cases = db.scalars(
        select(Hazard)
        .where(Hazard.id != h.id, or_(Hazard.id == root_id, Hazard.source_case_id == root_id))
        .order_by(Hazard.id)
    )
    return [case for case in cases if policy.can_view(actor, case)]


def add_observation(db: Session, source: Hazard, actor: User, key: str) -> tuple[Hazard, bool]:
    """Start another case on the same event. Retry identity binds the reporter, request key and source case."""
    import hashlib

    from sqlalchemy.exc import IntegrityError

    if source.reporter_id != actor.id:
        raise services.PermissionDenied("Only the original reporter can add an observation from this photo.")
    if source.status == Status.DRAFT or not source.photo_path:
        raise services.WorkflowError("Submit the first observation with a photo before adding another hazard.")
    identity = hashlib.sha256(f"additional-observation-v1/{source.id}".encode()).hexdigest()
    if not key.strip():
        raise services.WorkflowError("A submission key is required for an additional observation.")
    existing = services.replay_or_conflict(db, actor, key, identity)
    if existing is not None:
        return existing, True
    root_id = source.source_case_id or source.id
    case = shared_draft(source, actor, key, identity)
    try:
        db.add(case)
        services._event(
            db, case, actor, "reported", f"Additional hazard from photo event #{root_id}. Original checks retained."
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = services.replay_or_conflict(db, actor, key, identity)
        if winner is None:
            raise
        return winner, True
    return case, False


def shared_draft(source: Hazard, actor: User, key: str, identity: str) -> Hazard:
    """Copy the shared intake context without committing or rerunning inference."""
    root_id = source.source_case_id or source.id
    # Freeze the same source evidence. Each case still needs its own human category, assessment and workflow.
    return Hazard(
        reporter_id=actor.id,
        area=source.area,
        source_case_id=root_id,
        idem_key=key,
        intake_fingerprint=identity,
        intake_context=source.intake_context,
        equipment_id=source.equipment_id,
        x=source.x,
        y=source.y,
        photo_path=source.photo_path,
        photo_exception_reason=source.photo_exception_reason,
        photo_follow_up=source.photo_follow_up,
        observed_at=source.observed_at,
        observation_source=source.observation_source,
        photo_captured_at=source.photo_captured_at,
        photo_latitude=source.photo_latitude,
        photo_longitude=source.photo_longitude,
        location_latitude=source.location_latitude,
        location_longitude=source.location_longitude,
        location_accuracy_m=source.location_accuracy_m,
        location_source=source.location_source,
        ai_suggestions=source.ai_suggestions,
        ai_model=source.ai_model,
        ai_error=source.ai_error,
        ai_latency_ms=None,
        feedback_execution=source.feedback_execution,
        ai_top_code=None,
        initial_suggestion={"area": source.area.code, "code": None},
    )
