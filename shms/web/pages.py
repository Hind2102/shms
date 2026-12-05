"""Server-rendered HTML pages (mobile-friendly, no JavaScript build step)."""

from __future__ import annotations

import csv
import io
import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import (
    analysis,
    area_profiles,
    auth,
    check_execution,
    classification_reporting,
    equipment,
    escalate,
    flow,
    heatmap,
    management_insights,
    operations,
    operations_map,
    policy,
    recurrence,
    report_context,
    review_mode,
    risk,
    role_landing,
    schematic_map,
    services,
    site_layout,
    taxonomy,
    work_controls,
)
from ..db import get_session
from ..detection import DetectorResult, conditions_vlm, get_detector
from ..models import Area, Hazard, HazardEvent, Notification, Role, Status, User, utcnow
from ..photo_metadata import PhotoCapture
from ..settings import PACKAGE_DIR, get_settings
from .deps import (
    MAX_UPLOAD_MB,
    PHOTO_NAME,
    PhotoRejected,
    RecordId,
    current_user_optional,
    inspect_capture,
    photo_file,
    read_photo,
    save_photo,
    store_photo_bytes,
)
from .navigation import return_link

log = logging.getLogger("shms")
router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(PACKAGE_DIR / "templates"))
templates.env.globals.update(
    taxonomy=taxonomy,
    case_taxonomy=classification_reporting.for_case,
    risk=risk,
    Status=Status,
    Role=Role,
    site_layout=site_layout,
    get_settings=get_settings,
    area_profiles=area_profiles,
    flow=flow,
    services=services,
    equipment=equipment,
    operations=operations,
    operations_map=operations_map,
    review_personas=review_mode.PERSONAS,
    return_link=return_link,
)
templates.env.filters["case_label"] = classification_reporting.case_label
templates.env.filters["cat"] = taxonomy.name
templates.env.filters["ppe"] = lambda code: taxonomy.get(code).ppe
templates.env.filters["dt"] = lambda d: d.strftime("%d %b %Y %H:%M") if d else ""
templates.env.filters["localtime"] = lambda d: d + timedelta(hours=get_settings().site_utc_offset_h) if d else d
templates.env.filters["fromjson"] = lambda s: json.loads(s or "[]")
# Legacy closures have no control type: shown as "not recorded", never guessed.
templates.env.filters["control"] = lambda code: risk.control_types()[code]["name"] if code else "not recorded"


class LoginRequired(Exception):
    pass


def registered_equipment(equipment_id: str) -> equipment.Equipment:
    asset = equipment.all_equipment().get(equipment_id)
    if asset is None:
        raise HTTPException(404, "Equipment not found")
    return asset


def equipment_report_path(asset: equipment.Equipment) -> str:
    return "/report?" + urlencode({"asset": asset.id})


def page_user(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise LoginRequired
    return user


def render(
    request: Request,
    name: str,
    user: User | None,
    db: Session,
    status_code: int = 200,
    *,
    run_escalation: bool = True,
    **ctx,
) -> HTMLResponse:
    unread = 0
    if user is not None:
        if run_escalation:
            _escalate_on_page_load(db)
        unread = db.query(Notification).filter_by(user_id=user.id, read=False).count()
    token = request.cookies.get(auth.CSRF_COOKIE)
    if not auth.csrf_valid(token, token):
        token = auth.new_csrf_token()
    resp = templates.TemplateResponse(
        request, name, {"user": user, "unread": unread, "csrf_token": token, **ctx}, status_code=status_code
    )
    resp.set_cookie(auth.CSRF_COOKIE, token, httponly=True, samesite="lax", secure=request.url.scheme == "https")
    return resp


class CsrfError(Exception):
    pass


async def csrf_protect(request: Request) -> None:
    """Every HTML form POST must echo the CSRF cookie in its hidden csrf_token field (double-submit, signed)."""
    if request.method == "POST":
        form = await request.form()
        if not auth.csrf_valid(request.cookies.get(auth.CSRF_COOKIE), form.get("csrf_token")):
            raise CsrfError


# Applies to every route declared below (FastAPI copies router dependencies when a route is added).
router.dependencies.append(Depends(csrf_protect))


def _escalate_on_page_load(db: Session) -> None:
    """Overdue escalation also runs on page loads (at most once a minute), so a demo needs no scheduler.
    A failure here must never break the page; it is logged instead."""
    try:
        escalate.maybe_run(db)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Escalation check failed")


def _hazard(db: Session, hazard_id: RecordId, user: User | None = None) -> Hazard:
    """The hazard, or 404 if it does not exist or this user may not see it (no hint that it exists)."""
    h = db.get(Hazard, hazard_id)
    if h is None or (user is not None and not policy.can_view(user, h)):
        raise HTTPException(404, "Hazard not found")
    return h


def _transition_case(
    hazard_id: RecordId,
    workflow_revision: int | None = Form(None, ge=0),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
) -> Hazard:
    h = _hazard(db, hazard_id, user)
    services.check_request_revision(h, workflow_revision)
    return h


# ------------------------------------------------------------------ sign in


@router.get("/welcome", response_model=None)
def welcome(
    request: Request, user: User | None = Depends(current_user_optional), db: Session = Depends(get_session)
) -> HTMLResponse | RedirectResponse:
    if not get_settings().review_mode:
        return RedirectResponse("/" if user else "/login", status_code=303)
    people = db.scalars(select(User).where(User.username.in_(review_mode.PERSONAS)).order_by(User.name)).all()
    return render(
        request,
        "welcome.html",
        None,
        db,
        return_to=review_mode.local_destination(request.query_params.get("return_to", "/")),
        owners=[person for person in people if person.role == Role.AREA_OWNER],
        employees=[person for person in people if person.role == Role.REPORTER],
    )


@router.get("/login")
def login_form(request: Request, db: Session = Depends(get_session)):
    if get_settings().review_mode:
        review_mode.check_request(request)
        return RedirectResponse("/welcome", status_code=303)
    return render(request, "login.html", None, db)


@router.post("/login")
def login(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    report_asset: str = Form(""),
    db: Session = Depends(get_session),
):
    if get_settings().review_mode:
        review_mode.check_request(request)
        return RedirectResponse("/welcome", status_code=303)
    asset = registered_equipment(report_asset) if report_asset else None
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if user is None or not auth.check_password(password, user.password_hash):
        # Same message whether the user exists or not.
        return render(
            request, "login.html", None, db, status_code=401, error="Wrong username or password.", asset=asset
        )
    resp = RedirectResponse(equipment_report_path(asset) if asset else "/", status_code=303)
    resp.set_cookie(
        auth.SESSION_COOKIE,
        auth.sign_session(user.id),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=auth.SESSION_SECONDS,
    )
    return resp


@router.post("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(auth.SESSION_COOKIE)
    return resp


def review_person(request: Request, persona: str = Form(...), db: Session = Depends(get_session)) -> User:
    if not get_settings().review_mode:
        raise HTTPException(404, "Role preview is disabled")
    review_mode.check_request(request)
    if persona not in review_mode.PERSONAS:
        raise HTTPException(422, "Choose one of the demonstration roles")
    user = db.scalar(select(User).where(User.username == persona))
    if user is None:
        raise HTTPException(404, "Demonstration user is unavailable")
    return user


def review_password_form(request: Request, db: Session, person: User, return_to: str, error: str = "") -> HTMLResponse:
    return render(
        request,
        "review_password.html",
        None,
        db,
        status_code=422 if error else 200,
        person=person,
        password_hint=review_mode.WALKTHROUGH_PASSWORD,
        error=error,
        return_to=review_mode.local_destination(return_to),
        chooser_url=review_mode.welcome_path(return_to),
    )


@router.post("/review/select")
def review_select(
    request: Request,
    return_to: str = Form("/"),
    person: User = Depends(review_person),
    db: Session = Depends(get_session),
) -> HTMLResponse:
    return review_password_form(request, db, person, return_to)


@router.post("/review/role", response_model=None)
def review_role(
    request: Request,
    password: str = Form(""),
    return_to: str = Form("/"),
    person: User = Depends(review_person),
    db: Session = Depends(get_session),
) -> HTMLResponse | RedirectResponse:
    if password != review_mode.WALKTHROUGH_PASSWORD:
        error = "Enter the demo password shown below." if not password else "Incorrect demo password. Try again."
        return review_password_form(request, db, person, return_to, error)
    response = RedirectResponse(review_mode.local_destination(return_to), status_code=303)
    response.set_cookie(
        auth.SESSION_COOKIE,
        auth.sign_session(person.id),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=auth.SESSION_SECONDS,
    )
    return response


# ------------------------------------------------------------------ dashboard & areas


@router.get("/")
def home(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    """Role-specific landing page with a shared equipment map."""
    return _operations_page(request, user, db)


def _operations_page(request: Request, user: User, db: Session):
    dashboard = request.url.path in ("/dashboard", "/analysis")
    params = request.query_params
    now = utcnow()
    selected = operations.Selection.parse(params, now)
    legacy_window = dashboard and "period" not in params and (request.url.path == "/analysis" or "window" in params)
    table_filters = None
    if legacy_window:
        table_filters = heatmap.Filters.from_query(params, default_status="all", default_window="365")
        today = operations.site_date(now)
        days = table_filters.window_days
        start = today - timedelta(days=days - 1) if days else operations.shift_month(today, -36)
        selected = operations.Selection.parse(dict(params, period="custom", start=str(start), end=str(today)), now)
    if dashboard and (table_filters is None or table_filters.window_days):
        table_filters = heatmap.Filters.from_query(params, period=selected, default_status="all")
    data = operations.compute(db, selected, now)
    insights = management_insights.build(data)
    measure = request.query_params.get("evidence")
    if measure is not None:
        if measure in ("matrix", "recorded_type"):
            cell_area = request.query_params.get("cell_area")
            cell_category = request.query_params.get("cell_category")
            rows = [
                row
                for row in data["cohort"]
                if (measure == "recorded_type" or row["hazard"].area.code == cell_area)
                and (row["hazard"].category_code or "") == cell_category
            ]
            scope = f"{cell_area} · " if measure == "matrix" else ""
            title = f"Reports received · {scope}{taxonomy.name(cell_category)}"
        elif measure in insights["evidence"]:
            rows = insights["evidence"][measure]
            title = management_insights.EVIDENCE_TITLES[measure]
        else:
            raise HTTPException(status_code=404, detail="Unknown briefing measure")
        rows = [row for row in rows if policy.can_view(user, row["hazard"])]
        return render(
            request,
            "management_evidence.html",
            user,
            db,
            title=title,
            selected=selected,
            comparison_interval=next((i for i in insights["change"]["intervals"] if i["key"] == measure), None),
            rows=sorted(rows, key=lambda r: (operations.received_at(r["hazard"]), r["hazard"].id), reverse=True),
        )
    home = services.role_home(db, user)
    for row in home.get("today", []):
        row["high"] = role_landing.high_outstanding(row["area"])
    assigned = role_landing.assigned_codes(user, data["areas"]) if not dashboard else set()
    scope = assigned or None
    if selected.area:
        scope = {selected.area}
    elif selected.map_scope == "site":
        scope = None
    rank = "risk" if params.get("rank") == "risk" else "frequency"
    return render(
        request,
        "operations.html",
        user,
        db,
        op=data,
        insights=insights,
        selected=selected,
        mapdata=role_landing.map_payload(data, scope),
        home=home,
        current_cases=role_landing.current_preview(home) if not dashboard else [],
        map_scope=scope,
        assigned_codes=assigned,
        assigned_cases=[h for h in home["outstanding"] if h.area.code in assigned] if assigned else [],
        area_briefing=role_landing.area_briefing(data, home, scope, user.principal_plant) if not dashboard else [],
        dashboard=dashboard,
        an=analysis.compute(db, table_filters, now) if table_filters else None,
        category_rows=management_insights.compare_types(data, rank) if dashboard else [],
        rank=rank,
        basis=analysis.BASIS,
        statuses=heatmap.STATUSES,
        heat_class=analysis.heat_class,
        zones=site_layout.REPORTING,
    )


@router.get("/overview/heat.png")
def operations_heat(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    data = operations.compute(db, operations.Selection.parse(request.query_params))
    if request.query_params.get("scope") == "assigned":
        data["map_rows"] = role_landing.scoped_map_rows(data, role_landing.assigned_codes(user, data["areas"]))
    return Response(schematic_map.png(data), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/overview.csv")
def operations_csv(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    data = operations.compute(db, operations.Selection.parse(request.query_params))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "period_start",
            "period_end",
            "area_code",
            "area",
            "reported_in_period",
            "outstanding_at_period_end",
            "high_extreme_at_period_end",
            "overdue_known_deadline",
            "sum_initial_risk_scores",
            *data["workflow_rows"],
            "reopened_in_period",
            "submissions_represented_in_area",
            "distinct_hazard_cases",
            "category_assignments_including_tags",
            "historical_categories_needing_review",
            "available_through_site_date",
        ]
    )
    for row in data["charts"]["areas"]:
        if data["selection"].area and row["code"] != data["selection"].area:
            continue
        scoped = classification_reporting.counts(
            r["hazard"] for r in data["cohort"] if r["hazard"].area.code == row["code"]
        )
        writer.writerow(
            [
                data["selection"].start,
                data["selection"].end,
                row["code"],
                row["name"],
                row["reports"],
                row["active"],
                row["high"],
                row["overdue"],
                row["score"],
                *(sum(r["hazard"].area.code == row["code"] for r in rows) for rows in data["workflow_rows"].values()),
                sum(r["hazard"].area.code == row["code"] for r in data["reopened"]),
                scoped["submissions"],
                scoped["cases"],
                scoped["assignments"],
                scoped["unmapped_cases"],
                data["available_end"],
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="shms_management_period.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/work")
def work_page(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    home = services.role_home(db, user)
    control_queues = work_controls.queues(db, user, home["now"])
    mine = (
        []
        if user.role == Role.REPORTER
        else list(
            db.scalars(
                select(Hazard).where(Hazard.reporter_id == user.id).order_by(Hazard.created_at.desc(), Hazard.id.desc())
            )
        )
    )
    queues = []
    if user.role in (Role.SUPERVISOR, Role.AREA_OWNER):
        queues = role_landing.queue_dashboard(home, control_queues, user, {h.id for h in home["to_verify"]})
    return render(
        request,
        "work.html",
        user,
        db,
        home=home,
        mine=mine,
        control_queues=control_queues,
        queues=queues,
    )


@router.get("/site")
def site_plan(
    request: Request,
    unit: str = "",
    route: str = "",
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    """Weather-style risk heat map from live data, with the check-before-entering card for a chosen zone."""
    filters = heatmap.Filters.from_query(request.query_params)
    heat = heatmap.compute(db, filters)
    selected = site_layout.REPORTING.get(unit)
    focused_area = db.scalar(select(Area).where(Area.code == unit)) if selected else None
    detail = services.area_overview(db, focused_area) if focused_area else None
    if detail:
        now = utcnow()
        detail["overdue"] = sum(
            1 for h in detail["open"] if h.status in services.AWAITING_ACTION and h.due_at and h.due_at < now
        )
    # A conceptual hazard map does not establish a safe walking route.
    flagged, path = set(), []
    return render(
        request,
        "site.html",
        user,
        db,
        heat=heat,
        v={"pin_groups": services.pin_groups(heat.hazards), "overlay": "heat"},
        statuses=heatmap.STATUSES,
        windows=heatmap.WINDOWS,
        calculation=heatmap.CALCULATION,
        zones=site_layout.REPORTING,
        detail=detail,
        route_requested=route == "1",
        path=path,
        flagged=flagged,
        assets=operations_map.projected_equipment(db, heat.hazards),
    )


@router.get("/site/heat.png")
def site_heat(
    request: Request,
    layout: str = "approved",
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    """The heat layer for the current filters, computed from the live database on every request."""
    heat = heatmap.compute(db, heatmap.Filters.from_query(request.query_params))
    return Response(
        heatmap.png(heat) if layout == "reference" else operations_map.png(operations_map.legacy_rows(heat)),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/equipment/{equipment_id}")
def equipment_detail(
    equipment_id: str, request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)
):
    asset = registered_equipment(equipment_id)
    cases = equipment.case_history(db, equipment_id)
    return render(
        request,
        "equipment.html",
        user,
        db,
        asset=asset,
        cases=cases,
        active=sum(h.status != Status.CLOSED for h in cases),
    )


@router.get("/equipment/{equipment_id}/timeline")
def equipment_timeline(
    equipment_id: str,
    request: Request,
    page: int = Query(1, ge=1, le=1_000_000),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    asset = registered_equipment(equipment_id)
    history = db.scalars(
        select(HazardEvent)
        .join(Hazard)
        .where(Hazard.equipment_id == asset.id, Hazard.status != Status.DRAFT)
        .order_by(HazardEvent.at.desc(), HazardEvent.id.desc())
        .offset((page - 1) * 50)
        .limit(51)
    ).all()
    return render(
        request,
        "equipment_timeline.html",
        user,
        db,
        asset=asset,
        events=history[:50],
        page=page,
        more=len(history) > 50,
    )


@router.get("/analysis.csv")
def analysis_csv(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    filters = heatmap.Filters.from_query(request.query_params, default_window="365", default_status="all")
    an = analysis.compute(db, filters)
    return Response(
        analysis.csv_text(an),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="shms_analysis.csv"', "Cache-Control": "no-store"},
    )


@router.get("/analysis")
@router.get("/dashboard")
def dashboard(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    return _operations_page(request, user, db)


@router.get("/areas/{code}")
def area_page(code: str, request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    area = db.scalar(select(Area).where(Area.code == code))
    if area is None:
        raise HTTPException(404, "Area not found")
    return render(request, "area.html", user, db, **services.area_overview(db, area))


@router.get("/monitoring")
def monitoring(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    from .telemetry import snapshot

    now = utcnow()
    today = operations.site_date(now)
    default_days = services.slo_config()["window_days"]
    dates = {"period": "custom", "start": str(today - timedelta(days=default_days - 1)), "end": str(today)}
    dates.update({key: request.query_params[key] for key in ("start", "end") if key in request.query_params})
    period = operations.Selection.parse(dates, now)
    calls = [r for r in snapshot() if r["count"]]
    for r in calls:
        r["avg_ms"] = 1000 * r["seconds"] / r["count"]
    return render(
        request,
        "monitoring.html",
        user,
        db,
        period=period,
        m=services.ai_monitoring(db, now, period=period),
        calls=sorted(calls, key=lambda r: -r["count"])[:12],
    )


@router.get("/board")
def board(request: Request, theme: str = "light", user: User = Depends(page_user), db: Session = Depends(get_session)):
    """Read-only control-room view for a large screen: open-risk map, High/Extreme list, overdue count.
    Refreshes every 60 s; sign-in required like every other page."""
    now = utcnow()
    active = list(db.scalars(select(Hazard).where(Hazard.status.in_(services.ACTIVE))))
    urgent = sorted(
        (h for h in active if h.risk_level in services.HIGH_LEVELS), key=lambda h: (-(h.risk_score or 0), h.id)
    )
    overdue = sum(1 for h in active if h.status in services.AWAITING_ACTION and h.due_at and h.due_at < now)
    return render(
        request,
        "board.html",
        user,
        db,
        heat=heatmap.compute(db, heatmap.Filters(), now=now),
        calculation=heatmap.CALCULATION,
        zones=site_layout.REPORTING,
        urgent=urgent,
        overdue=overdue,
        active=len(active),
        now=now,
        dark=theme == "dark",
        refresh_s=60,
    )


@router.get("/matrix")
def matrix(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    return render(request, "matrix.html", user, db, table=risk.matrix_table())


# ------------------------------------------------------------------ stage 1: report and score


def _json_form(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _next_page(request: Request, url: str) -> Response:
    if _json_form(request):
        return JSONResponse({"case_url": url})
    return RedirectResponse(url, status_code=303)


def _report_form(request: Request, user: User, db: Session, idem_key: str, **fields) -> Response:
    if fields.get("error") and _json_form(request):
        return JSONResponse({"error": fields["error"], "idem_key": idem_key}, status_code=fields["status_code"])
    return render(
        request,
        "report.html",
        user,
        db,
        areas=list(db.scalars(select(Area).order_by(Area.name))),
        bounds=site_layout.REPORTING,
        idem_key=idem_key,
        max_upload_mb=MAX_UPLOAD_MB,
        assets=equipment.all_equipment(),
        **fields,
    )


@router.get("/report")
def report_form(
    request: Request,
    area: str = "",
    asset: str = "",
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    # A fresh idempotency key per form: a double submit or a browser retry returns the same draft.
    # The area is pre-selected: ?area=CODE (from an area card), else the area of this reporter's last report.
    selected_asset = equipment.all_equipment().get(asset)
    if selected_asset:
        area = selected_asset.area_code
    chosen = db.scalar(select(Area).where(Area.code == area)) if area else None
    if chosen is None:
        last = db.scalar(
            select(Hazard).where(Hazard.reporter_id == user.id).order_by(Hazard.created_at.desc()).limit(1)
        )
        chosen = last.area if last else None
    fields = {"area_id": chosen.id, "area_source": "link" if area and chosen else "last"} if chosen else {}
    fields["equipment_id"] = selected_asset.id if selected_asset else ""
    return _report_form(request, user, db, uuid.uuid4().hex, **fields)


@router.post("/report/photo-context")
async def photo_context(photo: UploadFile = File(...), user: User = Depends(page_user)):
    """Authenticated, CSRF-protected metadata preview; does not create a report or retain the photo."""
    return report_context.context_for_photo(await inspect_capture(photo))


@router.get("/report/location-sample.jpg")
def location_sample(user: User = Depends(page_user)):
    if not get_settings().review_mode:
        raise HTTPException(404, "Location fixture is available in local review mode")
    return FileResponse(PACKAGE_DIR / "static" / "location_demo.jpg", filename="SHMS_simulated_location.jpg")


@router.post("/report/device-context")
def device_context(
    latitude: str = Form(...), longitude: str = Form(...), accuracy: str = Form(""), user: User = Depends(page_user)
):
    device = services.parse_device_location(latitude, longitude, accuracy)
    if device is None:
        raise HTTPException(422, "Share a device location or choose equipment manually")
    candidates = equipment.gps_candidates(device.latitude, device.longitude)
    return {
        "candidates": candidates,
        "source": "device",
        "message": "Choose from nearby registered equipment."
        if candidates
        else "Current location recorded. This illustrative site has no surveyed GPS register; choose the equipment manually.",
    }


@router.post("/report")
async def report_submit(
    request: Request,
    area_id: RecordId | None = Form(None),
    area_from_equipment: bool = Form(False),
    x: int | None = Form(None),
    y: int | None = Form(None),
    pin_source: str | None = Form(None, max_length=20),
    photo: UploadFile | None = File(None),
    idem_key: str = Form("", max_length=64),
    device_lat: str = Form(""),
    device_lon: str = Form(""),
    device_accuracy: str = Form(""),
    equipment_id: str = Form(""),
    observed_at: str = Form(""),
    time_unknown: bool = Form(False),
    photo_exception_reason: str = Form("", max_length=2000),
    photo_follow_up: str = Form("", max_length=2000),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    asset = equipment.all_equipment().get(equipment_id) if equipment_id else None
    if asset and (area_from_equipment or area_id is None):
        area = db.scalar(select(Area).where(Area.code == asset.area_code))
    else:
        area = db.get(Area, area_id) if area_id is not None else None
    if area is None:
        return _report_form(
            request, user, db, idem_key, error="Choose the area where you saw the hazard.", status_code=422
        )
    fields = {
        "area_id": area.id,
        "equipment_id": equipment_id,
        "x": x,
        "y": y,
        "pin_source": pin_source,
        "observed_at": observed_at,
        "time_unknown": time_unknown,
        "photo_exception_reason": photo_exception_reason,
        "photo_follow_up": photo_follow_up,
    }
    try:
        h, _ = await submit_report(
            db,
            user,
            area,
            photo,
            idem_key or None,
            x,
            y,
            equipment_id,
            services.parse_device_location(device_lat, device_lon, device_accuracy),
            observed_at,
            pin_source=pin_source,
            time_unknown=time_unknown,
            photo_exception_reason=photo_exception_reason,
            photo_follow_up=photo_follow_up,
        )
    except services.IdempotencyConflict as exc:
        return _report_form(request, user, db, uuid.uuid4().hex, error=str(exc), status_code=409, **fields)
    except services.WorkflowError as exc:
        return _report_form(request, user, db, idem_key, error=str(exc), status_code=422, **fields)
    except PhotoRejected as exc:
        return _report_form(request, user, db, idem_key, error=exc.detail, status_code=exc.status_code, **fields)
    return _next_page(request, f"/hazards/{h.id}/confirm")


@contextmanager
def _photo_transaction(db: Session, name: str | None) -> Iterator[None]:
    """Commit the case and keep its upload only if the database references it."""
    try:
        yield
    except BaseException:
        db.rollback()
        if name:
            photo_file(name).unlink(missing_ok=True)
        raise
    try:
        db.commit()
    except BaseException:
        # A commit error may arrive after the database persisted the case. Release the
        # original transaction, then check the durable reference before deleting evidence.
        db.close()
        if name:
            reference = select(Hazard.id).where(
                (Hazard.photo_path == name)
                | (Hazard.closure_photo_path == name)
                | Hazard.events.any(HazardEvent.evidence_photo_path == name)
            )
            if db.scalar(reference.limit(1)) is None:
                photo_file(name).unlink(missing_ok=True)
        raise


async def submit_report(
    db: Session,
    user: User,
    area: Area,
    photo: UploadFile | None,
    key: str | None,
    x: int | None,
    y: int | None,
    equipment_id: str,
    device: services.DeviceLocation | None,
    observed_at: str | None = None,
    *,
    pin_source: str | None = None,
    time_unknown: bool = False,
    photo_exception_reason: str = "",
    photo_follow_up: str = "",
) -> tuple[Hazard, bool]:
    """Create or replay a single durable submission from either intake route."""
    x, y, pin_source = report_context.intake_pin(area, equipment_id, x, y, pin_source)
    when = report_context.observation_time(observed_at)
    has_photo = bool(photo and photo.filename)
    reason, follow_up = photo_exception_reason.strip(), photo_follow_up.strip()
    if has_photo and (reason or follow_up):
        raise services.WorkflowError("Choose the photo or the photography exception.")
    if not has_photo and not (reason and follow_up):
        raise PhotoRejected(
            422, "Please add a photo, or explain why photography is unsafe or prohibited and record a follow-up."
        )
    data = await read_photo(photo) if has_photo else b""
    fingerprint = services.intake_fingerprint(
        data,
        area.code,
        equipment_id or None,
        x,
        y,
        device,
        when,
        time_unknown=time_unknown,
        photo_exception_reason=reason,
        photo_follow_up=follow_up,
        pin_source=pin_source,
    )
    existing = services.replay_or_conflict(db, user, key, fingerprint)
    if existing is not None:
        return existing, True
    if bool(when) == time_unknown:
        raise services.WorkflowError("Confirm the observation time or explicitly select time unknown.")
    name, capture = store_photo_bytes(photo.filename, data, capture=True) if has_photo else (None, PhotoCapture())
    path = photo_file(name) if name else None
    context = {
        "area": area.code,
        "equipment_id": equipment_id or None,
        "pin": [x, y],
        **({"pin_source": pin_source} if pin_source else {}),
        "observed_at": when,
        "time_unknown": time_unknown,
        "device": {"latitude": device.latitude, "longitude": device.longitude, "accuracy_m": device.accuracy_m}
        if device
        else None,
    }
    try:
        with _photo_transaction(db, name):
            case = services.create_draft(
                db,
                user,
                area,
                name,
                run_detector(path) if path else None,
                idem_key=key,
                x=x,
                y=y,
                experimental=_experimental(path) if path else None,
                capture=capture,
                device=device,
                equipment_id=equipment_id or None,
                intake_fingerprint=fingerprint,
                intake_context=context,
                use_equipment_point=pin_source is None,
                photo_exception_reason=reason or None,
                photo_follow_up=follow_up or None,
            )
            if when is not None or (time_unknown and capture.taken_at):
                report_context.update_draft(db, case, user, observed_at=when or "")
        return case, False
    except IntegrityError:
        # A concurrent request may have inserted this reporter/key after the initial lookup.
        # Read its committed fingerprint following rollback. Other integrity errors propagate.
        winner = services.replay_or_conflict(db, user, key, fingerprint)
        if winner is None:
            raise
        return winner, True


def run_detector(path) -> DetectorResult:
    """Analysis always gives the reporter a visible result: if the detector itself fails, the draft is still created
    and the confirm page says the AI could not analyse the photo, so the reporter classifies it by hand."""
    try:
        return get_detector().detect(path)
    except Exception as exc:  # noqa: BLE001 - any detector failure must not lose the report
        log.error("Detector failed on %s", path, exc_info=exc)
        return DetectorResult(model=get_settings().detector, suggestions=[], latency_ms=0.0, error="analysis failed")


def _experimental(path) -> conditions_vlm.ConditionCheck:
    """EXPERIMENTAL unsafe-condition observations, only when SHMS_EXPERIMENTAL_CONDITIONS=1."""
    return (
        conditions_vlm.run(path)
        if get_settings().experimental_conditions
        else conditions_vlm.ConditionCheck("disabled")
    )


def _photo_review(h: Hazard) -> dict:
    """Summarise only recorded, eligible PPE checks. An empty suggestion list is ambiguous."""
    labels = {"no_hard_hat": "hard hat", "no_eye_protection": "eye protection", "no_gloves": "gloves"}
    checks = {code: check_execution.for_category(h, code) for code in h.area.check_codes}
    statuses = {item.get("status") for item in checks.values()}
    negatives = [
        labels[code]
        for code, item in checks.items()
        if code in labels and item.get("status") == "ran" and item.get("prediction") == "no"
    ]
    if not h.photo_path:
        state = "no_photo"
    elif h.ai_error:
        state = "failed"
    elif "mock" in statuses or (h.ai_model == "mock" and checks):
        state = "mock"
    elif h.ai_top_code in checks:
        state = "suggestion"
    elif negatives:
        state = "negative"
    elif not checks or statuses == {"disabled"}:
        state = "disabled"
    elif "failed" in statuses:
        state = "failed"
    elif "unknown" in statuses:
        state = "unknown"
    else:
        state = "unassessable"
    incomplete = any(c.get("status") != "ran" or c.get("prediction") not in {"yes", "no"} for c in checks.values())
    review = {"state": state, "negative_labels": negatives, "incomplete": incomplete}
    glove = checks.get("no_gloves", {})
    if glove.get("status") == "ran" and (glove.get("model") or "").startswith("yolo:"):
        if glove.get("prediction") is None:
            review["glove_note"] = "The glove check did not locate a hand it could assess."
        elif glove.get("prediction") == "no":
            review["glove_note"] = "The glove check matched a glove to each hand it assessed."
    return review


def _confirm_page(request: Request, user: User, db: Session, h: Hazard, **context) -> HTMLResponse:
    return render(
        request,
        "confirm.html",
        user,
        db,
        h=h,
        suggestions=services.stored_suggestions(h),
        ppe_regions=check_execution.ppe_regions(h),
        photo_review=_photo_review(h),
        photo_offers=check_execution.offered_ppe(h),
        consequences=risk.consequence_levels(),
        areas=list(db.scalars(select(Area).order_by(Area.name))),
        related=equipment.other_equipment_events(db, h),
        **context,
    )


@router.get("/hazards/{hazard_id}/confirm")
def confirm_form(
    hazard_id: RecordId,
    request: Request,
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
    error: str | None = None,
):
    h = _hazard(db, hazard_id, user)
    if h.status != Status.DRAFT:
        return RedirectResponse(f"/hazards/{h.id}", status_code=303)
    return _confirm_page(request, user, db, h, error=error)


@router.post("/hazards/{hazard_id}/confirm")
async def confirm_submit(
    request: Request,
    category_code: str = Form(...),
    consequence: int = Form(...),
    description: str = Form(""),
    combined_observation: bool = Form(False),
    action_path: str | None = Form(None),
    fixed_on_spot: bool | None = Form(None),
    closure_action: str = Form(""),
    closure_photo: UploadFile | None = File(None),
    control_type: str = Form(""),
    residual_consequence: str = Form(""),
    likelihood: int | None = Form(None),
    assessment_note: str = Form(""),
    residual_likelihood: str = Form(""),
    immediate_action: str = Form(""),
    no_safe_action_reason: str = Form(""),
    implemented_by: str = Form(""),
    implemented_at: datetime | None = Form(None),
    temporary_consequence: int | None = Form(None),
    temporary_likelihood: int | None = Form(None),
    review_at: datetime | None = Form(None),
    expires_at: datetime | None = Form(None),
    follow_up_action: str = Form(""),
    action_owner_id: RecordId | None = Form(None),
    action_due_at: datetime | None = Form(None),
    residual_assessment_note: str = Form(""),
    cause_note: str = Form(""),
    source_action: str = Form(""),
    closure_evidence_note: str = Form(""),
    area_id: RecordId | None = Form(None),
    equipment_id: str | None = Form(None),
    observed_at: str | None = Form(None),
    location_latitude: str | None = Form(None),
    location_longitude: str | None = Form(None),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    if h.status != Status.DRAFT and _json_form(request):
        return JSONResponse(
            {"error": "This report was already submitted.", "case_url": f"/hazards/{h.id}"}, status_code=409
        )
    if h.status != Status.DRAFT:  # refuse before anything is stored (security review, Phase 1b)
        return RedirectResponse(
            f"/hazards/{h.id}?error=This report has already been confirmed and cannot be confirmed again.",
            status_code=303,
        )
    try:
        if action_path is not None:
            if action_path not in {"corrected", "temporary", "none"}:
                raise services.WorkflowError("Choose how the hazard was addressed.")
            if fixed_on_spot is not None and fixed_on_spot != (action_path == "corrected"):
                raise services.WorkflowError("Choose one action response.")
            # Native forms submit collapsed controls too. Only the reporter's selected path is evidence.
            fixed_on_spot = action_path == "corrected"
            if action_path != "temporary":
                immediate_action = ""
            if action_path != "none":
                no_safe_action_reason = ""
        if combined_observation and not description.strip():
            description = assessment_note
        report_context.update_draft(
            db,
            h,
            user,
            area_id=area_id,
            equipment_id=equipment_id,
            observed_at=observed_at,
            latitude=location_latitude,
            longitude=location_longitude,
        )
        photo = await save_photo(closure_photo, prefix="closed_") if fixed_on_spot else None
        with _photo_transaction(db, photo):
            services.confirm(
                db,
                h,
                user,
                services.Confirmation(
                    category_code,
                    consequence,
                    description,
                    fixed_on_spot,
                    closure_action,
                    photo,
                    control_type=control_type or None,
                    residual_consequence=_level(residual_consequence),
                    likelihood=likelihood,
                    assessment_note=assessment_note,
                    residual_likelihood=_level(residual_likelihood),
                    immediate_action=immediate_action,
                    no_safe_action_reason=no_safe_action_reason,
                    implemented_by=implemented_by,
                    implemented_at=implemented_at,
                    temporary_consequence=temporary_consequence,
                    temporary_likelihood=temporary_likelihood,
                    review_at=review_at,
                    expires_at=expires_at,
                    follow_up_action=follow_up_action,
                    action_owner_id=action_owner_id,
                    action_due_at=action_due_at,
                    residual_assessment_note=residual_assessment_note,
                    cause_note=cause_note,
                    source_action=source_action,
                    closure_evidence_note=closure_evidence_note,
                ),
                field_submission=True,
            )
    except (services.WorkflowError, services.PermissionDenied, PhotoRejected) as exc:
        db.rollback()
        if isinstance(exc, services.WorkflowConflict):
            raise
        message = exc.detail if isinstance(exc, PhotoRejected) else str(exc)
        if _json_form(request):
            code = (
                exc.status_code
                if isinstance(exc, PhotoRejected)
                else 403
                if isinstance(exc, services.PermissionDenied)
                else 422
            )
            return JSONResponse({"error": message}, status_code=code)
        submitted = {
            key: value
            for key, value in (await request.form()).items()
            if isinstance(value, str) and key != "csrf_token"
        }
        return _confirm_page(
            request,
            user,
            db,
            h,
            submitted=submitted,
            error=message,
            status_code=exc.status_code if isinstance(exc, PhotoRejected) else 200,
        )
    return _next_page(request, f"/hazards/{h.id}?created=1")


# ------------------------------------------------------------------ stage 2: close and document


def _register_query(status: str, area: str, level: str, category: str):
    stmt = select(Hazard).where(Hazard.status != Status.DRAFT).order_by(Hazard.created_at.desc())
    if status == "unclosed":
        stmt = (
            stmt.where(Hazard.status.in_(services.ACTIVE))
            .order_by(None)
            .order_by(
                Hazard.risk_score.desc(),
                Hazard.due_at.asc().nulls_last(),
                Hazard.id,
            )
        )
    elif status in {s.value for s in Status if s != Status.DRAFT}:
        stmt = stmt.where(Hazard.status == Status(status))
    if area:
        stmt = stmt.join(Area).where(Area.code == area)
    if level:
        stmt = stmt.where(Hazard.risk_level == level)
    if category:
        stmt = stmt.where(classification_reporting.category_filter(category))
    return stmt


def _search(hazards: list[Hazard], q: str, *, include_history: bool = False) -> list[Hazard]:
    """Free-text search over id, hazard type, area, description, planned and closure action."""
    words = q.lower().split()
    if not words:
        return hazards

    def text(h: Hazard) -> str:
        cat = classification_reporting.case_label(h) if h.category_code else ""
        fields = [
            f"#{h.id}",
            cat,
            h.area.name,
            h.area.code,
            h.description,
            h.planned_action,
            h.closure_action,
        ]
        if include_history:
            fields.extend(
                (
                    h.equipment_id,
                    h.immediate_action,
                    h.no_safe_action_reason,
                    h.source_action,
                    h.closure_evidence_note,
                )
            )
            fields.extend(event.note for event in h.events)
        return " ".join(value for value in fields if value).lower()

    matches = []
    for h in hazards:
        searchable = text(h)
        if all(word in searchable for word in words):
            matches.append(h)
    return matches


@router.get("/hazards")
def hazard_list(
    request: Request,
    status: str = "",
    area: str = "",
    level: str = "",
    category: str = "",
    q: str = "",
    page: int = Query(1, ge=1),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    hazards = _search(list(db.scalars(_register_query(status, area, level, category))), q)
    counts = {s.value: 0 for s in Status if s != Status.DRAFT}
    for st, n in db.execute(
        select(Hazard.status, func.count()).where(Hazard.status != Status.DRAFT).group_by(Hazard.status)
    ):
        counts[st.value] = n
    areas = list(db.scalars(select(Area).order_by(Area.name)))
    f = {"status": status, "area": area, "level": level, "category": category, "q": q}
    page_size = 300
    page_count = max(1, (len(hazards) + page_size - 1) // page_size) if status == "unclosed" else 1
    page = min(page, page_count)
    offset = (page - 1) * page_size
    visible = hazards[offset : offset + page_size]
    return render(
        request,
        "hazards.html",
        user,
        db,
        hazards=visible,
        page=page,
        page_count=page_count,
        offset=offset,
        now=utcnow(),
        verifiable_ids=services.verifiable_case_ids(db, user, visible),
        total=len(hazards),
        counts=counts,
        areas=areas,
        f=f,
        query=urlencode({k: v for k, v in f.items() if v}),
    )


@router.get("/hazards.csv")
def hazard_csv(
    status: str = "",
    area: str = "",
    level: str = "",
    category: str = "",
    q: str = "",
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    """The hazard register with the same filters as the page (all matching rows, no 300-row limit)."""
    hazards = _search(list(db.scalars(_register_query(status, area, level, category))), q)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "id",
            "reported_utc",
            "area_code",
            "area",
            "hazard",
            "status",
            "stage",
            "risk_level",
            "risk_score",
            "due_utc",
            "overdue",
            "assignee",
            "planned_action",
            "closure_action",
            "control_type",
            "residual_level",
            "submission_id",
            "original_category_code",
            "source_taxonomy_version",
            "view_taxonomy_version",
            "observation_group",
            "primary_category",
            "subtype",
            "secondary_tags",
            "taxonomy_review_needed",
        ]
    )
    now = utcnow()
    for h in hazards:
        c = flow.chip(h, now)
        classification = classification_reporting.for_case(h)
        w.writerow(
            [
                h.id,
                f"{h.created_at:%Y-%m-%d %H:%M}",
                h.area.code,
                h.area.name,
                classification_reporting.case_label(h) if h.category_code else "",
                h.status.value,
                c["label"],
                h.risk_level or "",
                h.risk_score or "",
                f"{h.due_at:%Y-%m-%d}" if h.due_at else "",
                "yes" if "overdue" in c["flags"] else "no",
                h.assignee.name if h.assignee else "",
                h.planned_action or "",
                h.closure_action or "",
                h.control_type or "",
                h.residual_level or "",
                classification_reporting.submission_id(h),
                h.category_code,
                classification["source_taxonomy_version"],
                classification["view_taxonomy_version"],
                classification["group"],
                classification["category"],
                classification["subtype"],
                json.dumps(classification["tags"]),
                "yes" if classification["needs_review"] else "no",
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="shms_hazard_register.csv"', "Cache-Control": "no-store"},
    )


@router.get("/process")
def process_help(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    """How hazards are processed: the full lifecycle diagram with side paths and who acts at each stage."""
    return render(request, "process.html", user, db, stages=flow.STAGES, side_paths=flow.SIDE_PATHS)


@router.get("/queue")
def my_queue(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    home = services.role_home(db, user)
    controls = work_controls.queues(db, user, home["now"])
    verifiable = services.verifiable_case_ids(db, user, home["outstanding"])
    queues = role_landing.queue_dashboard(home, controls, user, verifiable)
    default = "active" if user.role == Role.AREA_OWNER else "verification"
    key = request.query_params.get("focus", default)
    selected = next((queue for queue in queues if queue["key"] == key), None)
    if selected is None:
        raise HTTPException(422, "Unknown queue for this workspace")
    return render(
        request,
        "queue.html",
        user,
        db,
        home=home,
        queues=queues,
        selected_queue=selected,
        focus=key,
        verifiable_ids=verifiable,
        rows_by_id={row["h"].id: row for row in controls["rows"]},
    )


@router.get("/hazards/{hazard_id}")
def hazard_detail(
    hazard_id: RecordId,
    request: Request,
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
    created: int = 0,
    error: str | None = None,
):
    h = _hazard(db, hazard_id, user)
    if h.status == Status.DRAFT:
        return RedirectResponse(f"/hazards/{h.id}/confirm", status_code=303)
    from .observations import evidence_for

    return render(
        request,
        "hazard.html",
        user,
        db,
        h=h,
        description_evidence=evidence_for(db, h),
        observation_key=uuid.uuid4().hex,
        related_observations=report_context.related_observations(db, h, user),
        work_control=work_controls.case_context(db, h, user),
        recurrence_summary=recurrence.case_evidence(db, h),
        can_act=services.can_act_on(user, h),
        fl=flow.build(h),
        can_verify=h.id in services.verifiable_case_ids(db, user, (h,)),
        can_reject=services.can_reject(db, user, h),
        can_reopen=services.can_reopen(user, h),
        owners=list(
            db.scalars(select(User).where(User.role.in_([Role.AREA_OWNER, Role.SUPERVISOR])).order_by(User.id))
        ),
        suggestions=services.stored_suggestions(h),
        ppe_regions=check_execution.ppe_regions(h),
        related=equipment.case_history(db, h.equipment_id, h.id),
        created=created,
        error=error,
    )


def _do(db: Session, h: Hazard, fn, *, forbid_denied: bool = False) -> RedirectResponse:
    """Run one workflow step; show the rule that refused it instead of failing."""
    try:
        fn()
    except (services.WorkflowError, services.PermissionDenied) as exc:
        db.rollback()
        if isinstance(exc, services.WorkflowConflict):
            raise
        if forbid_denied and isinstance(exc, services.PermissionDenied):
            raise HTTPException(403, str(exc)) from exc
        return RedirectResponse(f"/hazards/{h.id}?error={exc}", status_code=303)
    db.commit()
    return RedirectResponse(f"/hazards/{h.id}", status_code=303)


@router.post("/hazards/{hazard_id}/observations")
def additional_observation(
    hazard_id: RecordId,
    idem_key: str = Form(..., min_length=1, max_length=64),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    source = _hazard(db, hazard_id, user)
    try:
        case, _ = report_context.add_observation(db, source, user, idem_key)
    except services.IdempotencyConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return RedirectResponse(f"/hazards/{case.id}/confirm", status_code=303)


@router.post("/hazards/{hazard_id}/plan")
def plan(
    planned_action: str = Form(...),
    owner_id: RecordId | None = Form(None),
    due: str = Form(""),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    try:
        due_at = datetime.strptime(due, "%Y-%m-%d").replace(hour=17) if due else None
    except ValueError:
        return RedirectResponse(f"/hazards/{h.id}?error=Invalid deadline date", status_code=303)
    return _do(db, h, lambda: services.plan_action(db, h, user, planned_action, owner_id=owner_id, due=due_at))


@router.post("/hazards/{hazard_id}/verify")
def verify(
    note: str = Form(""),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    return _do(db, h, lambda: services.verify(db, h, user, note), forbid_denied=True)


@router.post("/hazards/{hazard_id}/reject")
def reject(
    reason: str = Form(""),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    return _do(db, h, lambda: services.reject(db, h, user, reason), forbid_denied=True)


@router.post("/hazards/{hazard_id}/reopen")
def reopen(
    reason: str = Form(""),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    return _do(db, h, lambda: services.reopen(db, h, user, reason))


def _level(value: str) -> int | None:
    """A 1-5 level from a form field; anything else is None and rejected by the service with a clear message."""
    level = value.strip()
    return int(level) if level in {"1", "2", "3", "4", "5"} else None


@router.post("/hazards/{hazard_id}/close")
async def close(
    action: str = Form(...),
    control_type: str = Form(""),
    residual_consequence: str = Form(""),
    residual_likelihood: str = Form(""),
    cause_note: str = Form(""),
    source_action: str = Form(""),
    closure_evidence_note: str = Form(""),
    residual_assessment_note: str = Form(""),
    photo: UploadFile | None = File(None),
    h: Hazard = Depends(_transition_case),
    user: User = Depends(page_user),
    db: Session = Depends(get_session),
):
    try:
        name = await save_photo(photo, prefix="closed_")
        with _photo_transaction(db, name):
            services.close(
                db,
                h,
                user,
                action,
                name,
                control_type=control_type or None,
                residual_consequence=_level(residual_consequence),
                residual_likelihood=_level(residual_likelihood),
                cause_note=cause_note,
                source_action=source_action,
                closure_evidence_note=closure_evidence_note,
                residual_assessment_note=residual_assessment_note,
            )
    except (services.WorkflowError, services.PermissionDenied, PhotoRejected) as exc:
        db.rollback()
        if isinstance(exc, services.WorkflowConflict):
            raise
        message = exc.detail if isinstance(exc, PhotoRejected) else str(exc)
        return RedirectResponse(f"/hazards/{h.id}?error={quote(message)}", status_code=303)
    return RedirectResponse(f"/hazards/{h.id}", status_code=303)


# ------------------------------------------------------------------ notifications


@router.get("/notifications")
def notifications(request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)):
    items = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.read, Notification.created_at.desc(), Notification.id.desc())
            .limit(50)
        )
    )
    resp = render(request, "notifications.html", user, db, items=items)
    for n in items:
        n.read = True
    db.commit()
    return resp


# ------------------------------------------------------------------ photos (replaces the public /uploads folder)


@router.get("/photos/{name}")
def photo(name: str, user: User = Depends(page_user), db: Session = Depends(get_session)):
    if not PHOTO_NAME.match(name):
        raise HTTPException(404, "Not found")
    owners = db.scalars(
        select(Hazard).where(
            (Hazard.photo_path == name)
            | (Hazard.closure_photo_path == name)
            | Hazard.events.any(HazardEvent.evidence_photo_path == name)
        )
    ).all()
    visible = any(policy.can_view(user, case) for case in owners) if owners else policy.can_view_photo(user, None)
    path = photo_file(name)
    if not visible or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
