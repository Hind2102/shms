"""Shared confirmed-case history and independently verified closure examples."""

from __future__ import annotations

from collections import Counter
from datetime import date
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload

from .. import (
    classification_reporting,
    equipment,
    heatmap,
    operations,
    policy,
    recurrence,
    risk,
    services,
    taxonomy,
)
from ..db import get_session
from ..models import Area, Hazard, HazardEvent, Status, User, utcnow
from .pages import _register_query, _search, page_user, render

router = APIRouter(include_in_schema=False)
PAGE_SIZE = 12


def _search_text(h: Hazard, note: str | None, asset: equipment.Equipment | None) -> str:
    fields = [
        f"#{h.id}",
        h.area.name,
        h.area.code,
        h.equipment_id,
        h.category_code,
        taxonomy.name(h.category_code),
        h.description,
        h.immediate_action,
        h.planned_action,
        h.cause_note,
        h.source_action,
        h.closure_action,
        h.control_type,
        h.closure_evidence_note,
        h.assessment_note,
        note,
    ]
    if asset:
        fields.extend((asset.name, asset.label, *asset.aliases))
    if h.control_type:
        fields.append(risk.control_types()[h.control_type]["name"])
    return " ".join(value for value in fields if value).casefold()


def _date_filter(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError as exc:
        raise HTTPException(422, "Choose a valid verification date.") from exc


HISTORY_FILTERS = {
    "": "All cases",
    "unclosed": "Unclosed",
    "open": "Open",
    "planned": "Planned",
    "pending_verification": "Awaiting verification",
    "overdue": "Overdue",
    "verified": "Verified closures",
    "other_closed": "Other closed cases",
}


@router.get("/history")
def hazard_history(
    request: Request,
    status: str = "",
    area: str = "",
    level: str = "",
    category: str = "",
    q: str = "",
    page: int = Query(1, ge=1),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    if status not in HISTORY_FILTERS:
        raise HTTPException(422, "Unknown hazard history filter.")
    now = utcnow()
    query = _register_query("", area, level, category).order_by(Hazard.id.desc())
    if q.strip():
        query = query.options(
            joinedload(Hazard.area),
            selectinload(Hazard.events).load_only(HazardEvent.note),
        )
    cases = _search(list(db.scalars(query)), q, include_history=True)
    counts = Counter()
    matches = []
    for h in cases:
        state = h.status.value
        if h.status == Status.CLOSED:
            state = "verified" if h.independently_verified else "other_closed"
        groups = ["", state]
        if h.status in services.ACTIVE:
            groups.append("unclosed")
        if heatmap.is_overdue(h, now):
            groups.append("overdue")
        counts.update(groups)
        if status in groups:
            matches.append(h)
    per_page = 20
    pages = max(1, (len(matches) + per_page - 1) // per_page)
    page = min(page, pages)
    filters = dict(q=q, area=area, level=level, category=category)
    applied = {k: v for k, v in filters.items() if v}
    options = {k: label for k, label in HISTORY_FILTERS.items() if k != "other_closed" or counts[k] or k == status}
    status_urls = {}
    for key in options:
        params = applied | ({"status": key} if key else {})
        status_urls[key] = "/history?" + urlencode(params) if params else "/history"
    return render(
        request,
        "history.html",
        user,
        db,
        run_escalation=False,
        now=now,
        hazards=matches[(page - 1) * per_page : page * per_page],
        counts=counts,
        total=len(matches),
        page=page,
        pages=pages,
        areas=db.scalars(select(Area).order_by(Area.name)),
        f=filters | {"status": status},
        options=options,
        filtered=bool(applied or status),
        status_urls=status_urls,
    )


@router.get("/closures")
def closure_library(
    request: Request,
    q: str = "",
    area: str = "",
    category: str = "",
    asset: str = "",
    control: str = "",
    level: str = "",
    start: str = "",
    end: str = "",
    page: int = Query(1, ge=1),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    lower, upper = _date_filter(start), _date_filter(end)
    if lower and upper and upper < lower:
        raise HTTPException(422, "The end date must be on or after the start date.")
    # A reopened and reverified case can have several verification notes in its audit trail.
    # Select only the note belonging to the current sign-off.
    verification_note = (
        select(HazardEvent.note)
        .where(
            HazardEvent.hazard_id == Hazard.id,
            HazardEvent.kind == "verified",
            HazardEvent.at == Hazard.verified_at,
            HazardEvent.actor_id == Hazard.verified_by_id,
        )
        .order_by(HazardEvent.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(Hazard, verification_note)
        .join(Hazard.area)
        .options(contains_eager(Hazard.area), joinedload(Hazard.closed_by), joinedload(Hazard.verified_by))
        .where(Hazard.independently_verified)
        .order_by(Hazard.verified_at.desc(), Hazard.id.desc())
    )
    for column, value in (
        (Area.code, area),
        (Hazard.equipment_id, asset),
        (Hazard.control_type, control),
        (Hazard.risk_level, level),
    ):
        if value:
            query = query.where(column == value)
    if category:
        query = query.where(classification_reporting.category_filter(category))
    assets = equipment.all_equipment()
    words = q.casefold().split()
    offset = operations.offset()
    matches = []
    for hazard, note in db.execute(query):
        if not policy.can_view(user, hazard):
            continue
        day = (hazard.verified_at + offset).date()
        if (lower and day < lower) or (upper and day > upper):
            continue
        if words:
            searchable = _search_text(hazard, note, assets.get(hazard.equipment_id))
            if not all(word in searchable for word in words):
                continue
        matches.append((hazard, note))

    pages = max(1, (len(matches) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    filters = dict(q=q, area=area, category=category, asset=asset, control=control, level=level, start=start, end=end)
    visible = matches[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    return render(
        request,
        "closures.html",
        user,
        db,
        cases=visible,
        investigations=recurrence.case_investigations(db, [h for h, _ in visible]),
        current_findings=recurrence.current_findings,
        filters=filters,
        filtered=any(filters.values()),
        assets=assets,
        areas=db.scalars(select(Area).order_by(Area.name)),
        total=len(matches),
        page=page,
        pages=pages,
    )
