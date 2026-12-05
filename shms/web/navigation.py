"""Return from a detail page to the same filtered SHMS view that opened it."""

from urllib.parse import urlsplit

from fastapi import Request

from ..models import Role

_LIST_PAGES = {
    "/": "Home",
    "/dashboard": "Management overview",
    "/site": "Site map",
    "/work": "My workspace",
    "/hazards": "Hazard register",
    "/history": "Hazard history",
    "/closures": "Closure library",
    "/analysis": "Management overview",
    "/notifications": "Alerts",
}


def return_link(request: Request, role: Role) -> tuple[str, str] | None:
    path = request.url.path
    if path.startswith(("/equipment/", "/areas/")):
        fallback = ("/site", "Site map")
    elif path.startswith("/hazards/"):
        fallback = ("/work#my-reports", "My reports") if role == Role.REPORTER else ("/hazards", "Hazard register")
    elif path == "/report" or "evidence" in request.query_params:
        fallback = ("/", "Home")
    else:
        return None

    try:
        previous = urlsplit(request.headers.get("referer", ""))
    except ValueError:
        return fallback
    if (previous.scheme, previous.netloc) != (request.url.scheme, request.url.netloc):
        return fallback
    label = _LIST_PAGES.get(previous.path)
    if previous.path == "/queue" and role in (Role.AREA_OWNER, Role.SUPERVISOR):
        label = "Area actions" if role == Role.AREA_OWNER else "Verification queue"
    if label and (previous.path, previous.query) != (path, request.url.query):
        return previous.path + (f"?{previous.query}" if previous.query else ""), label
    return fallback
