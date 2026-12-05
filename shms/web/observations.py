"""Session-authenticated text analysis and atomic multi-case intake on the original reporting draft."""

from __future__ import annotations

import hashlib
import json
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .. import auth, check_execution, description_model, services
from .. import observation_batch as batch
from .. import observation_taxonomy as taxonomy
from ..db import get_session
from ..models import Hazard, HazardEvent, Status, User, utcnow
from ..observation_models import DescriptionRun, ObservationSubmission
from ..settings import get_settings
from .deps import RecordId, photo_file, read_photo, save_photo
from .pages import CsrfError, _hazard, page_user
from .ratelimit import RateLimiter

router = APIRouter(prefix="/hazards/{hazard_id}/observations")


def _own(draft: Hazard, actor: User):
    if draft.reporter_id != actor.id:
        raise services.PermissionDenied("Only the original reporter can review this description.")


def _view(run: DescriptionRun) -> dict:
    return {
        "run_id": run.id,
        "model": run.model,
        "prompt_version": run.prompt_version,
        "taxonomy_version": run.taxonomy_version,
        "description": run.description,
        "status": run.status,
        "observations": run.observations,
    }


@router.get("")
def workspace(hazard_id: RecordId, user: User = Depends(page_user), db: Session = Depends(get_session)):
    draft = _hazard(db, hazard_id, user)
    _own(draft, user)
    projection = taxonomy.project_legacy(draft.ai_top_code)
    return {
        "catalog": taxonomy.catalog(),
        "taxonomy_version": taxonomy.VERSION,
        "ppe_projection": projection if projection["category"] else None,
        "ppe_findings": [taxonomy.project_legacy(code) for code in check_execution.offered_ppe(draft)],
        "history": [_view(run) for run in batch.runs_for(db, draft.id)],
    }


def configure(app):
    app.state.description_limiter = RateLimiter(8)
    app.state.description_slots = BoundedSemaphore(2)
    app.include_router(router)


@router.post("/suggest")
async def suggest(
    hazard_id: RecordId, request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)
):
    if not auth.csrf_valid(request.cookies.get(auth.CSRF_COOKIE), request.headers.get("X-CSRF-Token")):
        raise CsrfError
    draft = _hazard(db, hazard_id, user)
    _own(draft, user)
    if draft.status != Status.DRAFT:
        raise services.WorkflowConflict("This report is already confirmed.")
    if get_settings().demo_mode:
        return JSONResponse(
            {"error": "Text analysis is unavailable in public demo mode. Add observations manually."}, 503
        )
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 24050:
            raise HTTPException(413, "The description is too long.")
        payload.extend(chunk)
    try:
        fields = json.loads(payload)
        if (
            not isinstance(fields, dict)
            or fields.keys() != {"description"}
            or not isinstance(fields["description"], str)
        ):
            raise ValueError
        desc = fields["description"]
        if not desc.strip() or len(desc) > 4000:
            raise ValueError
    except (ValueError, RecursionError):
        return JSONResponse({"error": "Enter a description between 1 and 4,000 characters."}, 422)
    actor_id, draft_id = user.id, draft.id
    model_id = description_model.model_id()

    def previous():
        runs = batch.runs_for(db, draft_id)
        for run in reversed(runs):
            if (run.description, run.prompt_version, run.model, run.taxonomy_version) == (
                desc,
                description_model.PROMPT_VERSION,
                model_id,
                taxonomy.VERSION,
            ):
                return run
        if len(runs) >= 12:
            raise services.WorkflowError(
                "This draft already has 12 analyses. Review them or add observations manually."
            )
        return None

    cached = previous()
    if cached:
        return _view(cached)
    db.rollback()  # no database transaction remains open during inference
    wait = request.app.state.description_limiter.retry_after(str(actor_id))
    if wait:
        return JSONResponse(
            {"error": "Too many analyses. Try again later or add observations manually."},
            429,
            headers={"Retry-After": str(wait)},
        )
    slots = request.app.state.description_slots
    if not slots.acquire(blocking=False):
        return JSONResponse(
            {"error": "Text service busy. Retry shortly or add observations manually."},
            429,
            headers={"Retry-After": "5"},
        )
    try:
        result = await run_in_threadpool(description_model.classify, desc)
    except description_model.ModelUnavailable as exc:
        return JSONResponse({"error": str(exc)}, 503)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, 422)
    finally:
        slots.release()
    db.refresh(draft)
    if draft.status != Status.DRAFT:
        raise services.WorkflowConflict("This report was confirmed during analysis.")
    services._claim_transition(db, draft)
    cached = previous()
    if cached:
        return _view(cached)
    run = DescriptionRun(
        draft_id=draft.id,
        actor_id=actor_id,
        created_at=utcnow(),
        model=model_id,
        prompt_version=description_model.PROMPT_VERSION,
        taxonomy_version=taxonomy.VERSION,
        description=desc,
        status=result["status"],
        observations=result["observations"],
    )
    db.add(run)
    db.commit()
    return _view(run)


def _context(form):
    data = {}
    for target, field in [
        ("equipment_id", "equipment_id"),
        ("observed_at", "observed_at"),
        ("latitude", "location_latitude"),
        ("longitude", "location_longitude"),
    ]:
        if field in form:
            data[target] = form[field]
            if not isinstance(data[target], str) or len(data[target]) > 160:
                raise services.WorkflowError("Invalid observation context.")
    if form.get("area_id"):
        value = form["area_id"]
        if (
            not isinstance(value, str)
            or not value.isascii()
            or not value.isdecimal()
            or len(value) > 19
            or not 1 <= int(value) < 2**63
        ):
            raise services.WorkflowError("Choose a valid reporting area.")
        data["area_id"] = int(value)
    return data


def _result(ids):
    return {"case_ids": ids, "url": f"/hazards/{ids[0]}?created=1"}


@router.post("/confirm")
async def confirm(
    hazard_id: RecordId, request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)
):
    draft = _hazard(db, hazard_id, user)
    _own(draft, user)
    form = await request.form(max_files=12, max_fields=128)
    if not auth.csrf_valid(request.cookies.get(auth.CSRF_COOKIE), form.get("csrf_token")):
        raise CsrfError
    for field in ("workflow_revision", "description", "observations", "decisions"):
        if not isinstance(form.get(field), str) or len(form.getlist(field)) != 1:
            raise services.WorkflowError(f"Missing or duplicated {field}.")
    submission = batch.parse_batch(
        form["workflow_revision"], form["description"], form["observations"], form["decisions"]
    )
    context = _context(form)
    references = [item.evidence_field for item in submission.observations if item.evidence_field]
    uploads = {k: v for k, v in form.multi_items() if isinstance(v, UploadFile) and v.filename}
    if (
        len(references) != len(set(references))
        or set(references) != uploads.keys()
        or any(len(form.getlist(k)) != 1 for k in uploads)
    ):
        raise services.WorkflowError("Attach each completion photo to its own observation.")
    checksums = {}
    for key, file in uploads.items():
        checksums[key] = hashlib.sha256(await read_photo(file)).hexdigest()
        await file.seek(0)
    digest = batch.fingerprint(submission, context, checksums)
    receipt = db.get(ObservationSubmission, draft.id)
    if receipt and receipt.fingerprint == digest:
        return _result(receipt.case_ids)
    if receipt or draft.status != Status.DRAFT:
        raise services.WorkflowConflict("This case has already been submitted. Open it to see the current result.")
    photos = {}
    try:
        for key, file in uploads.items():
            photos[key] = await save_photo(file, prefix="closed_")
        ids = batch.confirm_batch(db, draft, user, submission, context, digest, photos)
        db.commit()
    except BaseException:
        db.rollback()
        for name in photos.values():
            if (
                name
                and db.scalar(select(HazardEvent.id).where(HazardEvent.evidence_photo_path == name).limit(1)) is None
                and db.scalar(select(Hazard.id).where(Hazard.closure_photo_path == name).limit(1)) is None
            ):
                photo_file(name).unlink(missing_ok=True)
        # A concurrent identical request may have won while this one waited on the database.
        winner = db.get(ObservationSubmission, hazard_id)
        if winner and winner.fingerprint == digest:
            return _result(winner.case_ids)
        raise
    return _result(ids)


def evidence_for(db: Session, hazard: Hazard) -> dict | None:
    from .. import observation_evidence

    return observation_evidence.for_case(db, hazard, include_shared_dismissals=True)
