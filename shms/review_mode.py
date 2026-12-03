"""Explicit local walkthrough mode; ordinary authentication and API policy are unchanged."""

from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.engine import make_url

PERSONAS = {
    "yousef": "Management · site performance",
    "ahmed": "Employee · report and follow up",
    "khalid": "Area owner · Digestion & feed",
    "mariam": "Area owner · Clarification & CCL wash",
    "omar": "Area owner · Hydrate, precipitation & calcination",
    "noura": "Area owner · Utilities & support areas",
    "sara": "Safety supervisor · verify and investigate",
}


def check_config(settings, database_url):
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or Path(url.database).name != "shms_review.db":
        raise RuntimeError("Review mode needs its own shms_review.db; use python scripts/start_review.py")
    folder = Path(url.database).resolve().parent
    if folder.name != "review-instance" or settings.upload_dir.resolve().parent != folder:
        raise RuntimeError("Review mode data and uploads must be inside review-instance/.")
    if settings.demo_mode:
        raise RuntimeError("Use review mode or public demo mode, not both.")


def check_request(request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, "Role preview is available on this computer only.")
