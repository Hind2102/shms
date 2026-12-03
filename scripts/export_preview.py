"""Export actual server-rendered pages for offline visual review (no live server).

Run with the project installed: python scripts/export_preview.py --out preview
Forms are deliberately disabled in these snapshots; use the running app to save.
"""

from __future__ import annotations

import argparse
import base64
import html
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import select

from shms import auth, db, services
from shms.main import create_app
from shms.models import Area, User
from shms.seed import DEMO_PASSWORD
from shms.settings import override_settings


def export(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shms-preview-") as tmp:
        scratch = Path(tmp)
        override_settings(
            database_url="sqlite://",
            detector="mock",
            experimental_conditions=False,
            demo_mode=False,
            demo_header_auth=False,
            upload_dir=scratch / "uploads",
            mail_outbox=scratch / "outbox",
            instance_dir=scratch / "instance",
        )
        app = create_app(database_url="sqlite://")
        with TestClient(app) as client:
            client.get("/login")
            with db.new_session() as session:
                user = session.get(User, 8)
                username = user.username
                area = session.scalar(select(Area).where(Area.code == "HYD"))
                draft = services.create_draft(session, user, area, None, None, equipment_id="HYD-PU210")
                session.commit()
                draft_id = draft.id
            client.post(
                "/login",
                data={
                    "username": username,
                    "password": DEMO_PASSWORD,
                    "csrf_token": client.cookies.get(auth.CSRF_COOKIE),
                },
            )
            routes = {
                "/": "index.html",
                "/site": "map.html",
                "/site?unit=DIG": "map-digestion.html",
                "/equipment/HYD-PU210": "pump210.html",
                "/equipment/DIG-TK003": "tank3.html",
                "/report": "report.html",
                "/report?asset=DIG-TK003": "report-tank3.html",
                "/report?asset=HYD-PU210": "report-pump210.html",
                "/hazards": "register.html",
                "/dashboard": "dashboard.html",
                "/matrix": "matrix.html",
                "/analysis": "analysis.html",
                "/queue": "queue.html",
                "/notifications": "notifications.html",
                "/board": "board.html",
                f"/hazards/{draft_id}/confirm": "confirm.html",
            }
            assets = {}

            def inline_asset(match):
                attr, url = match.group(1), html.unescape(match.group(2))
                if url not in assets:
                    response = client.get(url)
                    response.raise_for_status()
                    mime = response.headers.get("content-type", "application/octet-stream").split(";")[0]
                    assets[url] = f"data:{mime};base64," + base64.b64encode(response.content).decode()
                return f'{attr}="{assets[url]}"'

            for route, filename in routes.items():
                response = client.get(route)
                response.raise_for_status()
                page = response.text
                page = re.sub(
                    r'(src|href)="(/(?:static/[^\"]+|site/heat.png[^\"]*|photos/[^\"]+))"', inline_asset, page
                )

                def link(match):
                    target = html.unescape(match.group(1))
                    return f'href="{routes.get(target, routes.get(urlsplit(target).path, "#"))}"'

                page = re.sub(r'href="(/[^\"]*)"', link, page)
                notice = (
                    '<div style="background:#fff4d6;padding:10px 20px;text-align:center;font:14px system-ui;position:relative;z-index:50">'
                    "<strong>Offline design preview</strong> · Synthetic data · Forms do not save. "
                    '<a href="confirm.html">Preview report assessment</a></div>'
                )
                page = page.replace("<main ", notice + "<main ", 1)
                page = page.replace(
                    "</body>",
                    '<script>document.querySelectorAll("form").forEach(f=>{const notice=()=>alert("This is an offline design preview. Open the live SHMS app to save or filter records.");f.addEventListener("submit",e=>{e.preventDefault();notice();});f.submit=notice;});</script></body>',
                )
                (out / filename).write_text(page, encoding="utf-8")
    print(out.resolve() / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("preview"))
    export(parser.parse_args().out)
