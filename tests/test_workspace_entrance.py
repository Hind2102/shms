"""Sign-in and local role selection share an entrance while enforcing their distinct access policies."""

from dataclasses import replace

from fastapi.testclient import TestClient

from shms import auth
from shms import settings as settings_module
from shms.review_mode import PERSONAS
from tests.conftest import login


def test_normal_welcome_uses_the_signed_in_session(client):
    response = client.get("/welcome", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    page = client.get(response.headers["location"]).text
    assert 'src="/site-photo"' in page and 'action="/login"' in page
    assert 'action="/review/role"' not in page and "shms-demo-2026" not in page
    login(client, 1)
    response = client.get("/welcome", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"


def test_local_welcome_offers_every_review_persona_with_csrf(app, settings, monkeypatch):
    monkeypatch.setattr(settings_module, "_settings", replace(settings, review_mode=True))
    with TestClient(app) as client:
        assert client.get("/?period=month", follow_redirects=False).status_code == 200
        page = client.get("/")
        assert page.url.path == "/welcome"
        assert page.status_code == 200 and 'src="/site-photo"' in page.text
        assert "Academic walkthrough" not in page.text and "Synthetic data" not in page.text
        for role in ("Employee", "Area Owner", "Safety Supervisor", "Manager"):
            assert f"<strong>{role}</strong>" in page.text
        employees = page.text.split("Choose an employee", 1)[1].split("</select>", 1)[0]
        assert 'name="persona"' in employees
        assert 'value="ahmed">Ahmad · EMP-1001 · Hydrate &amp; Precipitation' in employees
        assert 'value="fatima">Fatima · EMP-1002 · Clarification' in employees
        assert page.text.count('action="/review/role"') == 4
        token = client.cookies[auth.CSRF_COOKIE]
        assert page.text.count(f'name="csrf_token" value="{token}"') == 4
        for persona in PERSONAS:
            assert f'value="{persona}"' in page.text
        assert client.post("/review/role", data={"persona": "mariam"}).status_code == 403
        selected = client.post("/review/role", data={"persona": "mariam", "csrf_token": token}, follow_redirects=False)
        assert selected.status_code == 303 and auth.SESSION_COOKIE in selected.cookies
        home = client.get("/")
        assert home.url.path == "/" and home.status_code == 200 and "Mariam" in home.text
    with TestClient(app, client=("192.0.2.5", 55000)) as remote:
        assert remote.get("/welcome").status_code == 403
