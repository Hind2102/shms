"""Authenticated, revision-bound forms for temporary control decisions and corrective work."""

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .. import services, work_controls
from ..db import get_session
from ..models import Hazard, User
from .deps import RecordId
from .pages import _hazard, csrf_protect, page_user

router = APIRouter(dependencies=[Depends(csrf_protect)], include_in_schema=False)


def _case(
    hazard_id: RecordId,
    workflow_revision: int = Form(..., ge=0),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> Hazard:
    h = _hazard(db, hazard_id, user)
    services.check_request_revision(h, workflow_revision)
    return h


def _save(db: Session, h: Hazard, change: Callable[[], object]) -> RedirectResponse:
    try:
        change()
        db.commit()
    except services.WorkflowConflict:
        db.rollback()
        raise
    except (services.PermissionDenied, services.WorkflowError) as exc:
        db.rollback()
        raise HTTPException(403 if isinstance(exc, services.PermissionDenied) else 422, str(exc)) from exc
    return RedirectResponse(f"/hazards/{h.id}", status_code=303)


@router.post("/hazards/{hazard_id}/temporary-controls")
def record_control(
    hazard_addressed: str = Form(...),
    measure: str = Form(...),
    implemented_by: str = Form(...),
    implemented_at: datetime = Form(...),
    residual_consequence: int = Form(..., ge=1, le=5),
    residual_likelihood: int = Form(..., ge=1, le=5),
    review_at: datetime = Form(...),
    expires_at: datetime = Form(...),
    supersedes_id: RecordId | None = Form(None),
    h: Hazard = Depends(_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    return _save(
        db,
        h,
        lambda: work_controls.record_control(
            db,
            h,
            user,
            hazard_addressed=hazard_addressed,
            measure=measure,
            implemented_by=implemented_by,
            implemented_at=services.field_utc(implemented_at),
            residual_consequence=residual_consequence,
            residual_likelihood=residual_likelihood,
            review_at=services.field_utc(review_at),
            expires_at=services.field_utc(expires_at),
            supersedes_id=supersedes_id,
        ),
    )


@router.post("/hazards/{hazard_id}/temporary-controls/{control_id}/decisions")
def review_control(
    control_id: RecordId,
    decision: str = Form(...),
    reason: str = Form(...),
    conditions: str = Form(""),
    h: Hazard = Depends(_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    return _save(db, h, lambda: work_controls.decide_control(db, h, user, control_id, decision, reason, conditions))


@router.post("/hazards/{hazard_id}/actions")
def add_action(
    description: str = Form(...),
    owner_id: RecordId = Form(...),
    due_at: datetime = Form(...),
    h: Hazard = Depends(_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    return _save(
        db, h, lambda: work_controls.add_action(db, h, user, description, owner_id, services.field_utc(due_at))
    )


@router.post("/hazards/{hazard_id}/actions/{action_id}/start")
def start_action(
    action_id: RecordId, h: Hazard = Depends(_case), user: User = Depends(page_user), db: Session = Depends(get_session)
) -> RedirectResponse:
    return _save(db, h, lambda: work_controls.update_action(db, h, user, action_id, None))


@router.post("/hazards/{hazard_id}/actions/{action_id}/complete")
def complete_action(
    action_id: RecordId,
    evidence: str = Form(...),
    h: Hazard = Depends(_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    return _save(db, h, lambda: work_controls.complete_action(db, h, user, action_id, evidence))
