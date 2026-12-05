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
        assert client.get("/?period=month").url.params["return_to"] == "/?period=month"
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
        assert page.text.count('action="/review/select"') == 4
        token = client.cookies[auth.CSRF_COOKIE]
        assert page.text.count(f'name="csrf_token" value="{token}"') == 4
        for persona in PERSONAS:
            assert f'value="{persona}"' in page.text
        assert client.post("/review/role", data={"persona": "mariam"}).status_code == 403
        selected = client.post(
            "/review/role", data={"persona": "mariam", "password": "123", "csrf_token": token}, follow_redirects=False
        )
        assert selected.status_code == 303 and auth.SESSION_COOKIE in selected.cookies
        home = client.get("/")
        assert home.url.path == "/" and home.status_code == 200 and "Mariam" in home.text
    with TestClient(app, client=("192.0.2.5", 55000)) as remote:
        assert remote.get("/welcome").status_code == 403


def test_selected_person_gets_a_password_prompt_before_entry_or_switch(app, settings, monkeypatch):
    monkeypatch.setattr(settings_module, "_settings", replace(settings, review_mode=True))
    with TestClient(app) as client:
        page = client.get("/work")
        assert page.url.path == "/welcome"
        destination = page.url.params["return_to"]
        assert destination == "/work"
        form = {"persona": "fatima", "return_to": destination, "csrf_token": client.cookies[auth.CSRF_COOKIE]}
        assert client.post("/review/select", data={"persona": "fatima"}).status_code == 403
        prompt = client.post("/review/select", data=form)
        assert prompt.status_code == 200 and "Fatima" in prompt.text and "(123)" in prompt.text
        assert 'type="password"' in prompt.text and 'action="/review/role"' in prompt.text
        assert auth.SESSION_COOKIE not in client.cookies
        for incomplete in ({}, {"password": "incorrect"}):
            denied = client.post("/review/role", data={**form, **incomplete})
            assert denied.status_code == 422 and 'role="alert"' in denied.text
            assert 'aria-invalid="true"' in denied.text
            assert auth.SESSION_COOKIE not in client.cookies
            assert client.get("/work").url.path == "/welcome"
        assert client.post("/review/role", data={"persona": "fatima", "password": "123"}).status_code == 403
        opened = client.post("/review/role", data={**form, "password": "123"})
        assert opened.url.path == "/work" and 'value="fatima" selected' in opened.text
        session = client.cookies[auth.SESSION_COOKIE]
        switch = {**form, "persona": "sara"}
        assert "Sara" in client.post("/review/select", data=switch).text
        assert client.post("/review/role", data={**switch, "password": "incorrect"}).status_code == 422
        assert client.cookies[auth.SESSION_COOKIE] == session
        assert 'value="fatima" selected' in client.get("/work").text


def test_preview_form_respects_ordinary_sign_in_and_local_navigation(app, settings, monkeypatch):
    with TestClient(app) as client:
        assert "(123)" not in client.get("/login").text
        form = {"persona": "sara", "password": "123", "csrf_token": client.cookies[auth.CSRF_COOKIE]}
        for url in ("/review/select", "/review/role"):
            assert client.post(url, data=form).status_code == 404
        assert client.post("/login", data={**form, "username": "sara"}).status_code == 401
        assert auth.SESSION_COOKIE not in client.cookies
        monkeypatch.setattr(settings_module, "_settings", replace(settings, review_mode=True))
        for target in ("https://example.org", "//example.org"):
            opened = client.post("/review/role", data={**form, "return_to": target}, follow_redirects=False)
            assert opened.headers["location"] == "/"
