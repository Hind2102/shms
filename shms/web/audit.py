"""Read-only case and period audit-support downloads."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import audit_package, operations, policy
from ..db import get_session
from ..models import Hazard, Status, User
from .deps import RecordId
from .pages import page_user

router = APIRouter(include_in_schema=False)


def authorized(user: User = Depends(page_user), db: Session = Depends(get_session)) -> User:
    if not audit_package.allowed(user):
        raise HTTPException(
            403, "Sign in as a manager or safety supervisor in the private workspace to download evidence."
        )
    # sqlite3 legacy transaction control does not start a transaction for SELECT.
    # Pin selection, history and manifest to the same read snapshot during concurrent decisions.
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN")
    return user


def download(archive, name: str) -> StreamingResponse:
    return StreamingResponse(
        iter(lambda: archive.read(65536), b""),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"', "Cache-Control": "no-store"},
        background=BackgroundTask(archive.close),
    )


@router.get("/hazards/{hazard_id}/audit.zip")
def case(hazard_id: RecordId, user: User = Depends(authorized), db: Session = Depends(get_session)):
    hazard = db.get(Hazard, hazard_id)
    if hazard is None or hazard.status == Status.DRAFT or not policy.can_view(user, hazard):
        raise HTTPException(404, "Confirmed case not found.")
    return download(
        audit_package.build(db, [hazard], user, {"case": hazard_id}, f"Confirmed case #{hazard_id}"),
        f"SHMS-case-{hazard_id}-audit",
    )


@router.get("/overview/audit.zip")
def period(request: Request, user: User = Depends(authorized), db: Session = Depends(get_session)):
    params = request.query_params
    selected = operations.Selection.parse(params)
    for key in ("area", "level", "category", "period", "map_mode"):
        if params.get(key) and params[key] != getattr(selected, key):
            raise HTTPException(422, f"Unknown {key} selection.")
    if selected.period == "custom":
        try:
            start, end = (date.fromisoformat(params.get(k, "")) for k in ("start", "end"))
        except ValueError as e:
            raise HTTPException(422, "Choose both valid dates.") from e
        if start != selected.start or end != selected.end:
            raise HTTPException(422, "Choose dates in order within the available period.")
    data = operations.compute(db, selected)
    population = "outstanding" if selected.map_mode == "outstanding" else "cohort"
    rows = data[population]
    filters = dict(
        start=selected.start.isoformat(),
        end=selected.end.isoformat(),
        available_through=data["available_end"].isoformat() if data["available_end"] else None,
        area=selected.area,
        category=selected.category,
        level=selected.level,
        map_mode=selected.map_mode,
    )
    scope = f"{'Outstanding at period end' if population == 'outstanding' else 'Confirmed during period'} | {selected.start} to {selected.end} | {selected.area or 'all areas'} | {selected.category or 'all categories'} | {selected.level or 'all risk bands'}"
    if data["available_end"] != selected.end:
        scope += (
            f" | Recorded through {data['available_end']}" if data["available_end"] else " | Period has not started"
        )
    ids = [row["hazard"].id for row in rows]
    return download(
        audit_package.build(db, [r["hazard"] for r in rows], user, filters, scope, {population: ids}),
        "SHMS-period-audit",
    )
