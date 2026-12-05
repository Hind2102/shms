"""JSON API (documented automatically at /docs). Used by tests and evaluation scripts."""

from __future__ import annotations

from datetime import datetime
from typing import TypeVar

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import classification_reporting, policy, report_context, services, taxonomy
from ..db import get_session
from ..detection import get_detector  # noqa: F401 - the detector seam tests patch (pages.run_detector is used)
from ..models import Area, Hazard, Status, User
from ..settings import get_settings
from .deps import RecordId, current_user, photo_file, save_photo

router = APIRouter(prefix="/api", tags=["api"])


class TransitionIn(BaseModel):
    workflow_revision: int | None = Field(default=None, ge=0)


class CorrectionIn(BaseModel):
    area_id: RecordId | None = None
    equipment_id: str | None = None
    observed_at: str | None = None
    latitude: str | None = None
    longitude: str | None = None


class ConfirmIn(TransitionIn):
    correction: CorrectionIn | None = None
    category_code: str
    consequence: int = Field(ge=1, le=5)
    likelihood: int = Field(ge=1, le=5)
    assessment_note: str = ""
    description: str = ""
    fixed_on_spot: bool
    closure_action: str = ""
    control_type: str | None = None  # required with fixed_on_spot (ADOSH-SF hierarchy of controls)
    residual_consequence: int | None = None  # required with fixed_on_spot
    residual_likelihood: int | None = None
    immediate_action: str = ""
    no_safe_action_reason: str = ""
    implemented_by: str = ""
    implemented_at: datetime | None = None
    temporary_consequence: int | None = Field(default=None, ge=1, le=5)
    temporary_likelihood: int | None = Field(default=None, ge=1, le=5)
    review_at: datetime | None = None
    expires_at: datetime | None = None
    follow_up_action: str = ""
    action_owner_id: RecordId | None = None
    action_due_at: datetime | None = None
    cause_note: str = ""
    source_action: str = ""
    closure_evidence_note: str = ""
    residual_assessment_note: str = ""


class CloseIn(TransitionIn):
    action: str
    control_type: str | None = None  # elimination | substitution | engineering | procedural | ppe (required)
    residual_consequence: int | None = None  # 1-5 after the control (required)
    residual_likelihood: int | None = None
    cause_note: str = ""
    source_action: str = ""
    closure_evidence_note: str = ""
    residual_assessment_note: str = ""


class PlanIn(TransitionIn):
    action: str
    owner_id: RecordId | None = None
    due: datetime | None = None


class NoteIn(TransitionIn):
    note: str = ""


class ReasonIn(TransitionIn):
    reason: str


def hazard_out(h: Hazard) -> dict:
    suggestions = services.stored_suggestions(h)
    for observation in suggestions:
        if observation.get("experimental"):
            # Older reports stored free text which could speculate about the liquid.
            observation["explanation"] = ""
    return {
        "id": h.id,
        "status": h.status.value,
        "workflow_revision": h.workflow_revision,
        "area": h.area.code,
        "equipment_id": h.equipment_id,
        "photo_event_id": (h.source_case_id or h.id) if h.photo_path else None,
        "source_case_id": h.source_case_id,
        "submission_id": classification_reporting.submission_id(h),
        "classification": classification_reporting.for_case(h) if h.category_code else None,
        "intake_context": h.intake_context,
        "photo_exception_reason": h.photo_exception_reason,
        "photo_follow_up": h.photo_follow_up,
        "no_safe_action_reason": h.no_safe_action_reason,
        "residual_assessment_note": h.residual_assessment_note,
        "observed_at": h.observed_at,
        "observation_source": h.observation_source,
        "risk_basis": h.risk_basis,
        "assessment_note": h.assessment_note,
        "residual_likelihood": h.residual_likelihood,
        "immediate_action": h.immediate_action,
        "cause_note": h.cause_note,
        "source_action": h.source_action,
        "closure_evidence_note": h.closure_evidence_note,
        "x": h.x,
        "y": h.y,
        "reporter_id": h.reporter_id,
        "created_at": h.created_at.isoformat(),
        "photo_captured_at": h.photo_captured_at,
        "photo_latitude": h.photo_latitude,
        "photo_longitude": h.photo_longitude,
        "location": {
            "latitude": h.location_latitude,
            "longitude": h.location_longitude,
            "accuracy_m": h.location_accuracy_m,
            "source": h.location_source,
        },
        "category_code": h.category_code,
        "ai_model": h.ai_model,
        "ai_top_code": h.ai_top_code,
        "initial_suggestion": h.initial_suggestion,
        "ai_latency_ms": h.ai_latency_ms,
        "ai_suggestions": suggestions,
        "ai_accepted": h.ai_accepted,
        "consequence": h.consequence,
        "likelihood": h.likelihood,
        "risk_score": h.risk_score,
        "risk_level": h.risk_level,
        "assignee_id": h.assignee_id,
        "due_at": h.due_at.isoformat() if h.due_at else None,
        "closed_at": h.closed_at.isoformat() if h.closed_at else None,
        "closure_action": h.closure_action,
        "closed_on_spot": h.closed_on_spot,
        "control_type": h.control_type,
        "residual_consequence": h.residual_consequence,
        "residual_score": h.residual_score,
        "residual_level": h.residual_level,
        "photo_path": h.photo_path,
        "closure_photo_path": h.closure_photo_path,
        "planned_action": h.planned_action,
        "action_owner_id": h.action_owner_id,
        "action_due_at": h.action_due_at.isoformat() if h.action_due_at else None,
        "verified_at": h.verified_at.isoformat() if h.verified_at else None,
        "verified_by_id": h.verified_by_id,
        "events": [
            {
                "kind": e.kind,
                "evidence_photo_path": e.evidence_photo_path,
                "actor_id": e.actor_id,
                "note": e.note,
                "at": e.at.isoformat(),
                "from_status": e.from_status,
                "to_status": e.to_status,
            }
            for e in h.events
        ],
    }


def _get(db: Session, hazard_id: RecordId, user: User | None = None) -> Hazard:
    h = db.get(Hazard, hazard_id)
    if h is None or (user is not None and not policy.can_view(user, h)):
        raise HTTPException(404, "Hazard not found")
    return h


def _transition_case(db: Session, hazard_id: int, user: User, body: TransitionIn) -> Hazard:
    h = _get(db, hazard_id, user)
    services.check_request_revision(h, body.workflow_revision)
    return h


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post("/detect")
async def detect(photo: UploadFile = File(...), user: User = Depends(current_user)) -> dict:
    """Run the configured AI detector on a photo without creating a report."""
    from .pages import run_detector

    name = await save_photo(photo, prefix="detect_")
    r = run_detector(photo_file(name))
    return {
        "model": r.model,
        "latency_ms": round(r.latency_ms, 1),
        "error": r.error,
        "suggestions": [s.to_dict() for s in r.suggestions if s.code in taxonomy.enabled_codes()],
        "scope": "Experimental visual PPE suggestions; human confirmation required",
        "artificial_demo": get_settings().detector == "mock",
    }


@router.post("/hazards", status_code=201)
async def create_hazard(
    response: Response,
    area_code: str = Form(...),
    x: int | None = Form(None),
    y: int | None = Form(None),
    photo: UploadFile | None = File(None),
    observed_at: str = Form(""),
    time_unknown: bool = Form(False),
    photo_exception_reason: str = Form("", max_length=2000),
    photo_follow_up: str = Form("", max_length=2000),
    device_lat: str = Form(""),
    device_lon: str = Form(""),
    device_accuracy: str = Form(""),
    equipment_id: str = Form(""),
    idempotency_key: str | None = Header(None, max_length=64),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict:
    area = db.scalar(select(Area).where(Area.code == area_code))
    if area is None:
        raise HTTPException(422, f"Unknown area {area_code}")
    from .pages import submit_report

    device = services.parse_device_location(device_lat, device_lon, device_accuracy)
    try:
        case, replayed = await submit_report(
            db,
            user,
            area,
            photo,
            idempotency_key or None,
            x,
            y,
            equipment_id,
            device,
            observed_at,
            time_unknown=time_unknown,
            photo_exception_reason=photo_exception_reason,
            photo_follow_up=photo_follow_up,
        )
    except services.IdempotencyConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    if replayed:
        response.status_code = 200
    return {**hazard_out(case), "replayed": replayed}


@router.post("/hazards/{hazard_id}/observations", status_code=201)
def additional_observation(
    hazard_id: RecordId,
    response: Response,
    idempotency_key: str = Header(..., min_length=1, max_length=64),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict:
    source = _get(db, hazard_id, user)
    try:
        case, replayed = report_context.add_observation(db, source, user, idempotency_key)
    except services.IdempotencyConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    response.status_code = 200 if replayed else 201
    return {**hazard_out(case), "replayed": replayed}


def _confirm_decision(db: Session, h: Hazard, actor: User, body: ConfirmIn, photo_path: str | None = None) -> Hazard:
    if h.status != Status.DRAFT:
        raise HTTPException(422, "Only a draft report can be confirmed; this one has already been confirmed")
    if body.correction is not None:
        report_context.update_draft(db, h, actor, **body.correction.model_dump(exclude_unset=True))
    return services.confirm(
        db,
        h,
        actor,
        services.Confirmation(
            **body.model_dump(exclude={"workflow_revision", "correction"}), closure_photo_path=photo_path
        ),
        field_submission=True,
    )


@router.post("/hazards/{hazard_id}/confirm")
def confirm_hazard(
    hazard_id: RecordId, body: ConfirmIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    h = _confirm_decision(db, _transition_case(db, hazard_id, user, body), user, body)
    db.commit()
    return hazard_out(h)


Decision = TypeVar("Decision", bound=TransitionIn)


def _photo_decision(model: type[Decision], value: str) -> Decision:
    try:
        return model.model_validate_json(value)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_input=False, include_url=False)) from exc


@router.post("/hazards/{hazard_id}/confirm-with-photo")
async def confirm_with_photo(
    hazard_id: RecordId,
    decision: str = Form(..., max_length=30000),
    photo: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict:
    """Confirm an on-the-spot repair using a JSON decision and a new after-photo in one transaction."""
    from .pages import _photo_transaction

    body = _photo_decision(ConfirmIn, decision)
    h = _transition_case(db, hazard_id, user, body)
    if not body.fixed_on_spot:
        raise HTTPException(422, "An after-photo documents a completed corrective action.")
    name = await save_photo(photo, prefix="closed_")
    with _photo_transaction(db, name):
        _confirm_decision(db, h, user, body, name)
    return hazard_out(h)


def _close_decision(db: Session, h: Hazard, actor: User, body: CloseIn, photo_path: str | None = None) -> Hazard:
    return services.close(db, h, actor, photo_path=photo_path, **body.model_dump(exclude={"workflow_revision"}))


@router.post("/hazards/{hazard_id}/close")
def close_hazard(
    hazard_id: RecordId, body: CloseIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    h = _close_decision(db, _transition_case(db, hazard_id, user, body), user, body)
    db.commit()
    return hazard_out(h)


@router.post("/hazards/{hazard_id}/close-with-photo")
async def close_with_photo(
    hazard_id: RecordId,
    decision: str = Form(..., max_length=30000),
    photo: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> dict:
    """Submit completion evidence and its residual risk using multipart/form-data."""
    from .pages import _photo_transaction

    body = _photo_decision(CloseIn, decision)
    h = _transition_case(db, hazard_id, user, body)
    name = await save_photo(photo, prefix="closed_")
    with _photo_transaction(db, name):
        _close_decision(db, h, user, body, name)
    return hazard_out(h)


@router.post("/hazards/{hazard_id}/plan")
def plan_hazard(
    hazard_id: RecordId, body: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    due = body.due.replace(tzinfo=None) if body.due else None
    h = services.plan_action(
        db, _transition_case(db, hazard_id, user, body), user, body.action, owner_id=body.owner_id, due=due
    )
    db.commit()
    return hazard_out(h)


@router.post("/hazards/{hazard_id}/verify")
def verify_hazard(
    hazard_id: RecordId, body: NoteIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    h = services.verify(db, _transition_case(db, hazard_id, user, body), user, body.note)
    db.commit()
    return hazard_out(h)


@router.post("/hazards/{hazard_id}/reject")
def reject_hazard(
    hazard_id: RecordId, body: ReasonIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    h = services.reject(db, _transition_case(db, hazard_id, user, body), user, body.reason)
    db.commit()
    return hazard_out(h)


@router.post("/hazards/{hazard_id}/reopen")
def reopen_hazard(
    hazard_id: RecordId, body: ReasonIn, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    h = services.reopen(db, _transition_case(db, hazard_id, user, body), user, body.reason)
    db.commit()
    return hazard_out(h)


@router.get("/hazards")
def list_hazards(
    status: Status | None = None,
    area: str | None = None,
    category: str = "",
    db: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> list[dict]:
    q = select(Hazard).where(Hazard.status != Status.DRAFT).order_by(Hazard.created_at.desc())
    if status:
        q = q.where(Hazard.status == status)
    if area:
        q = q.join(Area).where(Area.code == area)
    if category:
        q = q.where(classification_reporting.category_filter(category))
    return [hazard_out(h) for h in db.scalars(q.limit(500))]


@router.get("/hazards/{hazard_id}")
def get_hazard(hazard_id: RecordId, db: Session = Depends(get_session), user: User = Depends(current_user)) -> dict:
    return hazard_out(_get(db, hazard_id, user))


@router.get("/monitoring")
def monitoring(db: Session = Depends(get_session), user: User = Depends(current_user)) -> dict:
    return services.ai_monitoring(db)


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_session), user: User = Depends(current_user)) -> dict:
    d = services.dashboard(db)
    d["areas"] = [{**{k: v for k, v in r.items() if k != "area"}, "code": r["area"].code} for r in d["areas"]]
    return d
