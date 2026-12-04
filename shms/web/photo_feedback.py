"""Photo label proposals, assisted supervisor review and private export."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload
from starlette.background import BackgroundTask

from .. import photo_feedback as feedback
from .. import policy
from ..check_execution import for_category
from ..db import get_session
from ..feedback_export import approved_archive
from ..models import Area, Hazard, PhotoFeedback, PhotoFeedbackDecision, Role, Status, User
from ..settings import get_settings
from .deps import MAX_RECORD_ID, RecordId
from .pages import csrf_protect, page_user, render

router = APIRouter(include_in_schema=False, dependencies=[Depends(csrf_protect)])
QUEUE = "/monitoring/photo-feedback"
PAGE_SIZE = 12
STATUSES = ("pending", "approved", "rejected")


def _read_only_mode() -> bool:
    settings = get_settings()
    return settings.review_mode or settings.demo_mode


def _monitor(user: User = Depends(page_user)) -> User:
    if user.role not in (Role.MANAGER, Role.SUPERVISOR):
        raise HTTPException(403, "Photo feedback is available to management and safety supervisors.")
    return user


def _supervisor(user: User = Depends(_monitor)) -> User:
    if user.role != Role.SUPERVISOR or _read_only_mode():
        raise HTTPException(403, "Sign in as a safety supervisor in the private workspace to review or export labels.")
    return user


def _own_report(hazard_id: RecordId, user: User = Depends(page_user), db: Session = Depends(get_session)) -> Hazard:
    if _read_only_mode() or user.role == Role.MANAGER:
        raise HTTPException(403, "Photo label proposals require a signed-in reporter in the private workspace.")
    hazard = db.get(Hazard, hazard_id)
    if hazard is None or not policy.can_view(user, hazard):
        raise HTTPException(404, "Case not found.")
    if hazard.reporter_id != user.id:
        raise HTTPException(403, "Only the reporter can propose a photo label here.")
    if hazard.status == Status.DRAFT or not hazard.photo_path:
        raise HTTPException(422, "Confirm a report with a photo before proposing a label.")
    return hazard


@contextmanager
def _save(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except (feedback.FeedbackError, PermissionError) as exc:
        db.rollback()
        if isinstance(exc, PermissionError):
            raise HTTPException(403, str(exc)) from exc
        raise HTTPException(409 if isinstance(exc, feedback.FeedbackConflict) else 422, str(exc)) from exc


@router.get("/hazards/{hazard_id}/photo-feedback")
def proposal_form(
    request: Request,
    hazard: Hazard = Depends(_own_report),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    proposed = {sample.category for sample in hazard.photo_feedback}
    return render(
        request,
        "photo_proposal.html",
        user,
        db,
        h=hazard,
        categories=[c for c in feedback.CATEGORIES if c not in proposed],
        labels=feedback.LABELS,
    )


@router.post("/hazards/{hazard_id}/photo-feedback")
def propose(
    category: str = Form(...),
    label: str = Form(...),
    hazard: Hazard = Depends(_own_report),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    with _save(db):
        feedback.propose_label(db, hazard, user, category, label)
    return RedirectResponse(f"/hazards/{hazard.id}/photo-feedback", status_code=303)


@router.get(QUEUE)
def queue(
    request: Request,
    status: str = "",
    category: str = "",
    area: str = "",
    conflicts: bool = False,
    page: int = Query(1, ge=1),
    user: User = Depends(_monitor),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    if (status and status not in STATUSES) or (category and category not in feedback.CATEGORIES):
        raise HTTPException(422, "Choose a listed photo category and review status.")
    query = select(PhotoFeedback).join(PhotoFeedback.hazard).join(Hazard.area).where(Hazard.status != Status.DRAFT)
    if area:
        query = query.where(Area.code == area)
    if category:
        query = query.where(PhotoFeedback.category == category)
    pair = tuple_(PhotoFeedback.image_sha256, PhotoFeedback.category)
    if conflicts:
        query = query.where(pair.in_(feedback.conflicting_labels()))
    counts = dict(
        db.execute(query.with_only_columns(PhotoFeedback.status, func.count()).group_by(PhotoFeedback.status)).all()
    )
    total = counts.get(status, 0) if status else sum(counts.values())
    if status:
        query = query.where(PhotoFeedback.status == status)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    samples = db.scalars(
        query.options(
            contains_eager(PhotoFeedback.hazard).contains_eager(Hazard.area),
            joinedload(PhotoFeedback.proposer),
            selectinload(PhotoFeedback.decisions).joinedload(PhotoFeedbackDecision.auditor),
        )
        .order_by(PhotoFeedback.proposed_at.desc(), PhotoFeedback.id.desc())
        .limit(PAGE_SIZE)
        .offset((page - 1) * PAGE_SIZE)
    ).all()
    page_pairs = [(s.image_sha256, s.category) for s in samples]
    conflict_pairs = set(db.execute(feedback.conflicting_labels().where(pair.in_(page_pairs))))
    response = render(
        request,
        "photo_feedback.html",
        user,
        db,
        entries=[(sample, for_category(sample.hazard, sample.category)) for sample in samples],
        counts=counts,
        total=total,
        page=page,
        pages=pages,
        areas=db.scalars(select(Area).order_by(Area.name)).all(),
        categories=feedback.CATEGORIES,
        labels=feedback.LABELS,
        provenances=feedback.PROVENANCES,
        statuses=STATUSES,
        filters={"status": status, "category": category, "area": area, "conflicts": conflicts},
        conflict_pairs=conflict_pairs,
        can_review=user.role == Role.SUPERVISOR and not _read_only_mode(),
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _sample(db: Session, sample_id: RecordId) -> PhotoFeedback:
    sample = db.get(PhotoFeedback, sample_id)
    if sample is None or sample.hazard.status == Status.DRAFT:
        raise HTTPException(404, "Photo label not found.")
    return sample


@router.get(QUEUE + "/{sample_id}/photo", dependencies=[Depends(_monitor)])
def original_photo(sample_id: RecordId, db: Session = Depends(get_session)) -> Response:
    sample = _sample(db, sample_id)
    try:
        data = feedback.verified_photo(sample)
    except feedback.FeedbackError as exc:
        raise HTTPException(409, f"Case #{sample.hazard_id}: {exc}") from exc
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.post(QUEUE + "/{sample_id}/review")
def review(
    request: Request,
    sample_id: RecordId,
    revision: int = Form(..., ge=0, lt=MAX_RECORD_ID),
    status: str = Form(...),
    label: str = Form(""),
    notes: str = Form("", max_length=2000),
    provenance: str = Form(""),
    user: User = Depends(_supervisor),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    sample = _sample(db, sample_id)
    with _save(db):
        feedback.review_label(
            db,
            sample,
            user,
            revision=revision,
            status=status,
            label=label if status == "approved" else None,
            notes=notes,
            provenance=provenance or None,
        )
    filters = str(request.query_params)
    target = f"{QUEUE}?{filters}" if filters else QUEUE
    return RedirectResponse(f"{target}#label-{sample_id}", status_code=303)


@router.get(QUEUE + "/export")
def export(user: User = Depends(_supervisor), db: Session = Depends(get_session)) -> StreamingResponse:
    try:
        archive = approved_archive(db, user)
    except feedback.FeedbackError as exc:
        raise HTTPException(409, str(exc)) from exc
    return StreamingResponse(
        iter(lambda: archive.read(64 * 1024), b""),
        media_type="application/zip",
        background=BackgroundTask(archive.close),
        headers={
            "Content-Disposition": 'attachment; filename="approved-photo-labels.zip"',
            "Cache-Control": "no-store",
        },
    )
