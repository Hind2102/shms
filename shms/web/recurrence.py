"""Human review of related reports, with a separate recurrence investigation record."""

from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import policy
from .. import recurrence as r
from ..db import get_session
from ..models import Hazard, Role, Status, User
from ..recurrence_models import Investigation
from ..reporting import offset
from .deps import MAX_RECORD_ID, RecordId
from .pages import csrf_protect, page_user, registered_equipment, render

router = APIRouter(include_in_schema=False, dependencies=[Depends(csrf_protect)])
PAGE_SIZE = 12


def _case(db: Session, case_id: int, user: User) -> Hazard:
    h = db.get(Hazard, case_id)
    if h is None or h.status == Status.DRAFT or not policy.can_view(user, h):
        raise HTTPException(404, "Confirmed case not found.")
    return h


def _investigation(db: Session, investigation_id: int, user: User) -> tuple[Investigation, Hazard]:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found.")
    return inv, _case(db, inv.hazard_id, user)


@contextmanager
def _save(db: Session):
    try:
        yield
        db.commit()
    except (PermissionError, r.ReviewError) as exc:
        db.rollback()
        code = 403 if isinstance(exc, PermissionError) else 409 if isinstance(exc, r.ReviewConflict) else 422
        raise HTTPException(code, str(exc)) from exc


@router.get("/hazards/{hazard_id}/recurrence")
def related_reports(
    request: Request,
    hazard_id: RecordId,
    page: int = Query(1, ge=1),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    h = _case(db, hazard_id, user)
    candidates = r.candidates(db, h)
    pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    prior_closures = [
        row for row in r.closure_history(db, (other for other, _, _ in candidates)) if row["at"] < r.event_time(h)[0]
    ]
    return render(
        request,
        "recurrence.html",
        user,
        db,
        h=h,
        summary=r.case_evidence(db, h),
        rule=r.Rule.configured(),
        candidates=candidates[(page - 1) * PAGE_SIZE : page * PAGE_SIZE],
        total=len(candidates),
        page=page,
        pages=pages,
        prior_closures=prior_closures,
        decisions=r.DECISIONS,
        bases=r.MATCH,
        event_time=r.event_time,
        can_review=r.can_review(user, h),
    )


@router.post("/hazards/{hazard_id}/recurrence/{other_id}")
def review(
    hazard_id: RecordId,
    other_id: RecordId,
    decision: str = Form(...),
    reason: str = Form(..., max_length=2000),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    h, other = _case(db, hazard_id, user), _case(db, other_id, user)
    with _save(db):
        r.review_link(db, h, other, user, decision, reason)
    return RedirectResponse(f"/hazards/{h.id}/recurrence#decisions", status_code=303)


@router.get("/investigations/{investigation_id}")
def investigation(
    request: Request, investigation_id: RecordId, user: User = Depends(page_user), db: Session = Depends(get_session)
) -> HTMLResponse:
    inv, h = _investigation(db, investigation_id, user)
    owners = db.scalars(
        select(User).where((User.id == h.area.owner_id) | (User.role == Role.SUPERVISOR)).order_by(User.name)
    ).all()
    return render(
        request,
        "investigation.html",
        user,
        db,
        h=h,
        inv=inv,
        owners=owners,
        owner=db.get(User, inv.owner_id),
        fields=r.FINDINGS,
        facts=r.current_findings(inv),
        can_review=r.can_review(user, h) and inv.status in r.ACTIVE,
        decisions=r.DECISIONS,
        actor=db.get(User, inv.created_by_id),
        summary=r.case_evidence(db, h),
    )


@router.post("/investigations/{investigation_id}")
async def revise(
    request: Request,
    investigation_id: RecordId,
    revision: int = Form(..., ge=0, lt=MAX_RECORD_ID),
    owner_id: int = Form(..., ge=1, le=MAX_RECORD_ID),
    status: str = Form(...),
    due_at: datetime = Form(...),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    inv, _ = _investigation(db, investigation_id, user)
    form = await request.form()
    findings = {key: str(form.get(key, "")) for key in r.FINDINGS}
    with _save(db):
        try:
            due = due_at.astimezone(UTC).replace(tzinfo=None) if due_at.tzinfo else due_at - offset()
        except (ValueError, OverflowError) as exc:
            raise r.ReviewError("Choose a valid site-local deadline.") from exc
        r.update_investigation(
            db, inv, user, revision=revision, status=status, owner_id=owner_id, due_at=due, findings=findings
        )
    return RedirectResponse(f"/investigations/{inv.id}", status_code=303)


@router.get("/equipment/{equipment_id}/recurrence")
def equipment_timeline(
    request: Request, equipment_id: str, user: User = Depends(page_user), db: Session = Depends(get_session)
) -> HTMLResponse:
    asset = registered_equipment(equipment_id)
    cases = db.scalars(select(Hazard).where(Hazard.equipment_id == asset.id, Hazard.status != Status.DRAFT)).all()
    cases = sorted((h for h in cases if policy.can_view(user, h)), key=lambda h: (r.event_time(h)[0], h.id))
    investigations = {i.id: i for group in r.case_investigations(db, cases).values() for i in group}
    return render(
        request,
        "recurrence_equipment.html",
        user,
        db,
        asset=asset,
        cases=cases,
        closures=r.closure_history(db, cases),
        investigations=investigations.values(),
        event_time=r.event_time,
    )
