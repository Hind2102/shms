"""Explicit local walkthrough mode; ordinary authentication and API policy are unchanged."""

import re
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy.engine import make_url

from .roster import STAFF

PERSONAS = {username: staff.label for username, staff in STAFF.items()}
# Shown in the local walkthrough so reviewers can rehearse sign-in.
WALKTHROUGH_PASSWORD = "123"


def local_destination(value: str) -> str:
    """Accept the application's root-relative page paths and their existing filters."""
    path = value.partition("?")[0]
    return value if re.fullmatch(r"/(?:[\w-]+(?:[./][\w-]+)*)?", path, re.ASCII) else "/"


def welcome_path(destination: str = "/") -> str:
    destination = local_destination(destination)
    return "/welcome" if destination == "/" else "/welcome?" + urlencode({"return_to": destination})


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
