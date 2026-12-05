"""Photo feedback uses real sign-in, independent human decisions and private export."""

import re
from dataclasses import replace
from html import unescape
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest

from shms import auth
from shms import settings as settings_module
from shms.models import Hazard
from tests.conftest import OPEN_RESPONSE, login
from tests.test_api import OWNER_DIG, REPORTER, SUPERVISOR, create, h

QUEUE = "/monitoring/photo-feedback"
MANAGER = 9


def confirmed_photo(client, reporter=REPORTER):
    case = create(client, uid=reporter).json()["id"]
    confirmed = client.post(
        f"/api/hazards/{case}/confirm",
        headers=h(reporter),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 2, "likelihood": 2},
    )
    assert confirmed.status_code == 200
    return case


def proposed_photo(client):
    case = confirmed_photo(client)
    login(client, REPORTER)
    response = client.post(f"/hazards/{case}/photo-feedback", data={"category": "no_hard_hat", "label": "uncertain"})
    assert response.status_code == 200
    return case


def review_form(client, **filters):
    page = client.get(QUEUE, params={"category": "no_hard_hat", **filters}).text
    action = unescape(re.search(r'<form[^>]+action="(/monitoring/photo-feedback/\d+/review[^"]*)"', page)[1])
    revision = int(re.search(r'name="revision" value="(\d+)"', page)[1])
    return action, {"revision": revision, "status": "approved", "label": "no", "notes": "Head visible in full photo"}


def test_reporter_proposes_once_on_own_confirmed_photo(client):
    case = confirmed_photo(client)
    path = f"/hazards/{case}/photo-feedback"
    login(client, OWNER_DIG)
    assert path not in client.get(f"/hazards/{case}").text
    assert client.post(path, data={"category": "no_gloves", "label": "no"}).status_code == 403
    login(client, REPORTER)
    assert f'href="{path}"' in client.get(f"/hazards/{case}").text
    form = client.get(path)
    assert form.status_code == 200 and 'value="not_assessable"' in form.text
    data = {"category": "no_gloves", "label": "not_assessable"}
    assert client.post(path, data={**data, "csrf_token": "invalid"}).status_code == 403
    assert client.post(path, data={**data, "category": "other_condition"}).status_code == 422
    assert client.post(path, data=data).status_code == 200
    assert client.post(path, data=data).status_code == 409
    assert 'value="no_gloves"' not in client.get(path).text


@pytest.mark.parametrize("uid", [REPORTER, OWNER_DIG])
def test_operational_roles_cannot_browse_queue_or_export(client, uid):
    response = client.get(QUEUE, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    login(client, uid)
    assert f'href="{QUEUE}"' not in client.get("/monitoring").text
    assert client.get(QUEUE).status_code == 403
    assert client.get(f"{QUEUE}/export").status_code == 403


def test_manager_filters_read_only_and_supervisor_corrects_with_history(client):
    case = proposed_photo(client)
    login(client, MANAGER)
    assert f'href="{QUEUE}"' in client.get("/monitoring").text
    result = client.get(QUEUE, params={"area": "DIG", "category": "no_hard_hat", "status": "pending"})
    assert result.status_code == 200
    assert f'href="/hazards/{case}"' in result.text and "Uncertain" in result.text
    assert 'aria-label="Enlarge photo' in result.text and "Mock" in result.text
    assert f"{QUEUE}/export" not in result.text and 'name="revision"' not in result.text
    assert f'href="/hazards/{case}"' not in client.get(QUEUE, params={"area": "LAB"}).text
    assert f'href="/hazards/{case}"' not in client.get(QUEUE, params={"status": "approved"}).text
    assert client.get(f"{QUEUE}/export").status_code == 403

    login(client, SUPERVISOR)
    action, data = review_form(client)
    assert client.post(action, data={**data, "csrf_token": "invalid"}).status_code == 403
    login(client, MANAGER)
    assert client.post(action, data=data).status_code == 403
    login(client, SUPERVISOR)
    reviewed = client.post(action, data=data)
    assert reviewed.status_code == 200 and data["notes"] in reviewed.text
    assert client.post(action, data=data).status_code == 409
    assert f'href="/hazards/{case}"' in client.get(QUEUE, params={"status": "approved"}).text
    archive = client.get(f"{QUEUE}/export")
    assert archive.status_code == 200 and archive.headers["content-type"] == "application/zip"
    assert "no-store" in archive.headers["cache-control"] and ZipFile(BytesIO(archive.content)).namelist()
    action, data = review_form(client)
    rejected = client.post(action, data={**data, "status": "rejected", "notes": "Visibility disputed"})
    assert rejected.status_code == 200
    assert "Visibility disputed" in rejected.text and "Head visible in full photo" in rejected.text
    assert f'href="/hazards/{case}"' not in client.get(QUEUE, params={"status": "approved"}).text


@pytest.mark.parametrize("mode", ["review_mode", "demo_mode"])
def test_walkthrough_and_public_demo_allow_view_only(client, settings, monkeypatch, mode):
    proposed_photo(client)
    login(client, SUPERVISOR)
    action, data = review_form(client)
    monkeypatch.setattr(settings_module, "_settings", replace(settings, **{mode: True}))
    if mode == "review_mode":
        client.post("/review/role", data={"persona": "sara", "password": "123"}).raise_for_status()
    else:
        login(client, SUPERVISOR)
    page = client.get(QUEUE)
    assert page.status_code == 200 and "Uncertain" in page.text
    assert 'name="revision"' not in page.text and f"{QUEUE}/export" not in page.text
    assert client.post(action, data=data).status_code == 403
    assert client.get(f"{QUEUE}/export").status_code == 403


@pytest.mark.parametrize("mode", ["review_mode", "demo_mode"])
def test_preview_and_public_demo_sessions_are_scoped_to_their_mode(settings, monkeypatch, mode):
    with monkeypatch.context() as context:
        context.setattr(settings_module, "_settings", replace(settings, **{mode: True}))
        session = auth.sign_session(SUPERVISOR)
        assert auth.read_session(session) == SUPERVISOR
    assert auth.read_session(session) is None


def test_review_returns_to_selected_queue_and_changed_photo_blocks_export(client, db, settings):
    case = proposed_photo(client)
    login(client, SUPERVISOR)
    action, data = review_form(client, area="DIG", status="pending")
    saved = client.post(action, data=data, follow_redirects=False)
    assert saved.status_code == 303
    assert parse_qs(urlsplit(saved.headers["location"]).query) == {
        "area": ["DIG"],
        "status": ["pending"],
        "category": ["no_hard_hat"],
    }
    (settings.upload_dir / db.get(Hazard, case).photo_path).unlink()
    response = client.get(f"{QUEUE}/export")
    assert response.status_code == 409 and "application/zip" not in response.headers["content-type"]
    assert f"Case #{case}" in response.text and "review" in response.text.lower()


def test_previous_session_format_requires_a_fresh_sign_in(settings, monkeypatch):
    # Older versions used this signature for normal and password-free sessions alike.
    monkeypatch.setattr(auth.time, "time", lambda: 1750000000)
    body = "8.1750000000"
    old_cookie = f"{body}.{auth._sign('session:' + body)}"
    assert auth.read_session(old_cookie) is None
    assert auth.read_session(auth.sign_session(SUPERVISOR)) == SUPERVISOR


def test_enlarge_and_thumbnail_serve_identical_frozen_report_photo(client, db, settings):
    case = proposed_photo(client)
    login(client, MANAGER)
    page = client.get(QUEUE, params={"category": "no_hard_hat"}).text
    thumbnail = re.search(r'<a class="feedback-photo[^"]*" href="([^"]+)"[^>]*><img[^>]*src="([^"]+)"', page)
    assert thumbnail and thumbnail[1] == thumbnail[2] and thumbnail[1].startswith(QUEUE + "/")
    image_url = thumbnail[1]
    stored = settings.upload_dir / db.get(Hazard, case).photo_path
    photo = client.get(image_url)
    assert photo.status_code == 200 and photo.content == stored.read_bytes()
    assert photo.headers["content-type"] == "image/jpeg" and "no-store" in photo.headers["cache-control"]
    login(client, REPORTER)
    assert client.get(image_url).status_code == 403
    login(client, SUPERVISOR)
    stored.write_bytes(b"changed")
    assert client.get(image_url).status_code == 409
