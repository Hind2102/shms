"""Export real SHMS pages and period snapshots for offline design review.

This is a read-only review package, not a replacement for the FastAPI application.
Map selection, layers and charts work; workflow forms cannot save offline.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import select

from shms import auth, db, equipment, operations
from shms.main import create_app
from shms.models import Hazard, Status, User
from shms.seed import DEMO_PASSWORD
from shms.settings import override_settings


def export(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shms-operations-review-") as temporary:
        scratch = Path(temporary)
        override_settings(
            database_url="sqlite://",
            detector="mock",
            demo_mode=False,
            experimental_conditions=False,
            demo_header_auth=False,
            upload_dir=scratch / "uploads",
            mail_outbox=scratch / "outbox",
            instance_dir=scratch / "instance",
        )
        app = create_app(database_url="sqlite://")
        with TestClient(app) as client:
            client.get("/login")

            def sign_in(user_id: int):
                with db.new_session() as session:
                    username = session.get(User, user_id).username
                response = client.post(
                    "/login",
                    data={
                        "username": username,
                        "password": DEMO_PASSWORD,
                        "csrf_token": client.cookies.get(auth.CSRF_COOKIE),
                    },
                )
                response.raise_for_status()

            sign_in(8)
            routes = {
                "/": "index.html",
                "/work": "supervisor-work.html",
                "/site": "equipment-map.html",
                "/process": "workflow.html",
                "/hazards": "register.html",
                "/matrix": "risk-matrix.html",
                "/report": "report.html",
                "/queue": "action-queue.html",
                "/notifications": "alerts.html",
                "/analysis": "analysis.html",
                "/board": "board.html",
                "/monitoring": "ai-monitoring.html",
            }
            for period in operations.PERIODS:
                if period != "custom":
                    routes[f"/?period={period}"] = f"period-{period}.html"
            routes["/dashboard"] = "dashboard.html"
            for asset in equipment.all_equipment():
                routes[f"/equipment/{asset}"] = f"equipment-{asset}.html"
                routes[f"/report?asset={asset}"] = f"report-{asset}.html"
            with db.new_session() as session:
                for item in session.scalars(select(Hazard).where(Hazard.status != Status.DRAFT)):
                    routes[f"/hazards/{item.id}"] = f"hazard-{item.id}.html"
            assets = {}

            def asset(match):
                attribute, url = match.group(1), html.unescape(match.group(2))
                if url not in assets:
                    response = client.get(url)
                    response.raise_for_status()
                    extension = Path(urlsplit(url).path).suffix or ".bin"
                    filename = "assets/" + hashlib.sha256(url.encode()).hexdigest()[:16] + extension
                    (out / filename).write_bytes(response.content)
                    assets[url] = filename
                return f'{attribute}="{assets[url]}"'

            def write_page(route, filename, role="Safety supervisor"):
                response = client.get(route)
                response.raise_for_status()
                page = re.sub(
                    r'(src|href)="(/(?:static/[^\"]+|(?:site|overview)/heat.png[^\"]*|photos/[^\"]+))"',
                    asset,
                    response.text,
                )

                def link(match):
                    original = html.unescape(match.group(1))
                    parts = urlsplit(original)
                    target = routes.get(original, routes.get(parts.path, "offline-notice.html"))
                    if parts.path == "/site" and parse_qs(parts.query).get("asset"):
                        target += "?" + parts.query
                    return f'href="{target}"'

                page = re.sub(r'href="(/[^\"]*)"', link, page)
                period_links = " · ".join(
                    f'<a href="period-{key}.html">{label}</a>'
                    for key, label in operations.PERIODS.items()
                    if key != "custom"
                )
                banner = (
                    '<div class="review-notice" style="padding:14px 20px;background:#edf4fb;border-bottom:1px solid #c6d8eb;font:13px/1.7 system-ui">'
                    "<strong>Offline design review · synthetic data</strong> — Map controls and equipment links work. "
                    "Workflow forms do not save; custom filters require the running app. "
                    "<details><summary>Compare periods and roles</summary><div>" + period_links + "</div>"
                    '<div><a href="manager-work.html">Manager</a> · <a href="owner-work.html">Area owner</a> · '
                    '<a href="supervisor-work.html">Safety supervisor</a> · <a href="employee-work.html">Employee</a></div>'
                    "</details><span>Page role: " + role + "</span></div>"
                )
                page = page.replace('<main id="main" tabindex="-1">', '<main id="main" tabindex="-1">' + banner, 1)
                hook = """<script>
const reviewRoutes=ROUTES;
document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(!a)return;const raw=a.getAttribute('href');if(!raw.startsWith('/'))return;
e.preventDefault();e.stopImmediatePropagation();location.href=reviewRoutes[raw]||reviewRoutes[raw.split('?')[0]]||'offline-notice.html';},true);
document.querySelectorAll('form').forEach(f=>{const notify=()=>{if(f.id==='overview-filters'&&f.elements.period.value!=='custom'){location.href='period-'+f.elements.period.value+'.html';return;}alert('This package is a read-only design review. Use the running SHMS application to save reports or apply custom filters.');};f.addEventListener('submit',e=>{e.preventDefault();notify();});f.submit=notify;});
const filters=document.getElementById('overview-filters');if(filters){for(const el of filters.querySelectorAll('input,select'))if(el.name!=='period')el.disabled=true;}
const mode=document.getElementById('ops-map-mode');if(mode){mode.disabled=true;mode.title='Use the running app to change the map cohort.';}
document.querySelectorAll('[data-area-focus],[data-filter-area],[data-filter-category]').forEach(el=>el.addEventListener('click',e=>{e.preventDefault();e.stopImmediatePropagation();alert('Area and category filtering is available in the running app. This preview includes complete period snapshots.');},true));
</script>""".replace("ROUTES", json.dumps(routes))
                # Deferred application scripts run before this DOMContentLoaded hook is installed.
                page = page.replace(
                    "</body>",
                    "<script>window.addEventListener('DOMContentLoaded',()=>{"
                    + hook.removeprefix("<script>").removesuffix("</script>")
                    + "});</script></body>",
                )
                (out / filename).write_text(page)

            for route, filename in routes.items():
                write_page(route, filename)
            for uid, name, label in [
                (9, "manager", "Management"),
                (4, "owner", "Area owner"),
                (1, "employee", "Employee"),
            ]:
                sign_in(uid)
                write_page("/work", f"{name}-work.html", label)
            (out / "offline-notice.html").write_text(
                '<!doctype html><meta charset="utf-8"><title>SHMS review</title><main style="font:18px/1.7 system-ui;max-width:700px;margin:80px auto;padding:24px"><h1>Available in the running application</h1><p>This is an offline design review. Saving reports, verifying closures, custom filters and authentication require the FastAPI application.</p><a href="index.html">Return to site overview</a></main>'
            )
            (out / "START_HERE.txt").write_text(
                "SHMS MAP-FIRST DESIGN REVIEW\n\nOpen index.html in Safari after extracting this ZIP.\nThe approved drawing has 130 selectable equipment records.\nUse Compare periods and roles above the page for saved date/role views.\nEquipment selection, search, zoom, layers and local history links work.\nThis package is a read-only export of the tested application.\nForms do not save. Custom filters and the complete workflow require the running FastAPI app.\nAll history and locations are synthetic. No measured heat-stress data is represented.\n"
            )
    return {"pages": len(routes) + 4, "assets": len(assets), "path": str(out.resolve() / "index.html")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(export(parser.parse_args().out)))
