"""Printable equipment labels and the reporting entry point encoded in their QR codes."""

import base64
import io
from ipaddress import ip_address
from urllib.parse import quote, urlsplit

import qrcode
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Area, User
from ..settings import get_settings
from .deps import current_user_optional
from .pages import equipment_report_path, page_user, registered_equipment, render

router = APIRouter(include_in_schema=False)


def _loopback_origin(request: Request) -> str:
    """Use the listening port, independent of proxy headers or the incoming Host."""
    server = request.scope.get("server")
    port = server[1] if server else None
    if port is None:
        port = 8766 if get_settings().review_mode else 8000
    return f"{request.url.scheme}://127.0.0.1:{port}"


def _is_loopback(origin: str) -> bool:
    host = (urlsplit(origin).hostname or "").rstrip(".")
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


@router.get("/equipment/{equipment_id}/label")
def equipment_label(
    equipment_id: str, request: Request, user: User = Depends(page_user), db: Session = Depends(get_session)
) -> HTMLResponse:
    asset = registered_equipment(equipment_id)
    settings = get_settings()
    origin = settings.public_base_url
    if settings.review_mode or not origin:
        origin = _loopback_origin(request)
    scan_url = f"{origin}/scan/{quote(asset.id, safe='')}"
    image = io.BytesIO()
    qrcode.make(scan_url).save(image, format="PNG")
    return render(
        request,
        "equipment_label.html",
        user,
        db,
        asset=asset,
        area_name=db.scalar(select(Area.name).where(Area.code == asset.area_code)),
        scan_url=scan_url,
        qr_png=base64.b64encode(image.getvalue()).decode("ascii"),
        local_only=_is_loopback(origin),
    )


@router.get("/scan/{equipment_id}", response_model=None)
def scan_equipment(
    equipment_id: str,
    request: Request,
    user: User | None = Depends(current_user_optional),
    db: Session = Depends(get_session),
) -> HTMLResponse | RedirectResponse:
    asset = registered_equipment(equipment_id)
    if user is None and not get_settings().review_mode:
        return render(request, "login.html", None, db, asset=asset)
    return RedirectResponse(equipment_report_path(asset), status_code=303)
