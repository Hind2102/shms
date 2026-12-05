"""Report retry identity and the original suggestion survive editable case context."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from shms import db as dbmod
from shms import equipment
from shms.main import create_app
from shms.models import Area, Hazard
from shms.web import pages
from tests.conftest import OPEN_RESPONSE, jpeg_bytes, login
from tests.test_api import REPORTER, SUPERVISOR, h


def submit(client, key, *, photo=None, **fields):
    return client.post(
        "/api/hazards",
        data={"time_unknown": True, "area_code": "DIG", **fields},
        headers={**h(REPORTER), "Idempotency-Key": key},
        files={"photo": ("intake_no_hard_hat.jpg", photo if photo is not None else jpeg_bytes(), "image/jpeg")},
    )


def test_retry_checks_original_image_and_context_after_area_correction(client, db, settings):
    asset = equipment.all_equipment()["DIG-PU112"]
    fields = {"equipment_id": asset.id, "x": asset.x, "y": asset.y, "device_lat": "1.25", "device_lon": "2.0"}
    first = submit(client, "retry", **fields).json()
    case = db.get(Hazard, first["id"])
    frozen = case.feedback_execution
    lab_id = db.scalar(select(Area.id).where(Area.code == "LAB"))
    login(client, REPORTER)
    confirmation = client.post(
        f"/hazards/{case.id}/confirm",
        data={**OPEN_RESPONSE, "area_id": lab_id, "category_code": "floor_liquid", "consequence": 2, "likelihood": 1},
        follow_redirects=False,
    )
    assert confirmation.status_code == 303
    db.expire_all()
    assert case.feedback_execution == frozen and case.area.code == "LAB"

    replay = submit(client, "retry", **{**fields, "device_lon": "2.0000"})
    assert replay.status_code == 200
    assert replay.json()["id"] == first["id"] and replay.json()["replayed"]
    assert replay.json()["category_code"] == "floor_liquid"
    assert submit(client, "retry", **fields, photo=jpeg_bytes("blue")).status_code == 409
    for changed in ({"equipment_id": ""}, {"device_lon": "4"}, {"x": asset.x + 1}):
        assert submit(client, "retry", **{**fields, **changed}).status_code == 409
    assert [path.name for path in settings.upload_dir.iterdir()] == [first["photo_path"]]

    login(client, SUPERVISOR)
    html = client.get("/monitoring/photo-feedback", params={"area": "LAB", "category": "floor_liquid"}).text
    assert "<dt>Original top PPE suggestion</dt><dd>Head protection gap</dd>" in html
    assert "<dt>Eligible suggestion for current area</dt><dd>None</dd>" in html
    assert "<dt>Selected case category</dt><dd>Possible liquid on the floor</dd>" in html


def test_form_retry_normalizes_time_and_rejects_changed_photo_or_time(client, db, settings):
    login(client, REPORTER)
    area = db.scalar(select(Area.id).where(Area.code == "DIG"))

    def form(when, data):
        return client.post(
            "/report",
            data={"area_id": area, "idem_key": "double-tap", "observed_at": when},
            files={"photo": ("photo.jpg", data, "image/jpeg")},
            follow_redirects=False,
        )

    first = form("2026-12-01T10:01", jpeg_bytes())
    again = form("2026-12-01T10:01:00", jpeg_bytes())
    assert first.status_code == again.status_code == 303 and first.headers["location"] == again.headers["location"]
    assert form("2026-12-01T10:02", jpeg_bytes()).status_code == 409
    # Original bytes differ, even though the JPEG decoder discards trailing bytes.
    assert form("2026-12-01T10:01", jpeg_bytes() + b"changed").status_code == 409
    assert len(list(settings.upload_dir.iterdir())) == 1


@pytest.mark.parametrize(("second_color", "expected"), [("red", 200), ("blue", 409)])
def test_racing_intakes_store_one_case_event_and_photo(settings, tmp_path, monkeypatch, second_color, expected):
    app = create_app(database_url=f"sqlite:///{tmp_path / 'race.db'}")
    barrier = Barrier(2)
    original = pages.run_detector

    def simultaneous(path):
        barrier.wait(timeout=10)
        return original(path)

    monkeypatch.setattr(pages, "run_detector", simultaneous)

    def make_request(color):
        with TestClient(app, raise_server_exceptions=False) as client:
            return submit(client, "race-key", photo=jpeg_bytes(color))

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(make_request, ["red", second_color]))
    assert sorted(r.status_code for r in responses) == sorted([201, expected])
    with dbmod.new_session() as db:
        case = db.scalars(select(Hazard).where(Hazard.idem_key == "race-key")).one()
        assert [ev.kind for ev in case.events] == ["reported"]
        assert [path.name for path in settings.upload_dir.iterdir()] == [case.photo_path]
        if expected == 200:
            assert {r.json()["id"] for r in responses} == {case.id}


def test_historical_key_is_unverifiable_and_intake_evidence_unknown(client, db, settings):
    from shms import services
    from shms.models import User

    reporter = db.get(User, REPORTER)
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    photos = settings.upload_dir
    (photos / "historical.jpg").write_bytes(jpeg_bytes())
    case = services.create_draft(db, reporter, area, "historical.jpg", None, idem_key="historical")
    case.ai_top_code = "no_hard_hat"
    services.confirm(db, case, reporter, services.Confirmation("no_hard_hat", 2, likelihood=1))
    db.commit()
    response = submit(client, "historical")
    assert response.status_code == 409 and "original" in response.json()["detail"].lower()
    login(client, SUPERVISOR)
    queue = client.get("/monitoring/photo-feedback").text
    assert "<dt>Original top PPE suggestion</dt><dd>Unknown" in queue
    assert "<dt>Eligible suggestion for current area</dt><dd>Head protection gap</dd>" in queue
    assert list(photos.iterdir()) == [photos / "historical.jpg"]


def test_unkeyed_upload_with_no_eligible_suggestion_records_known_absence(client):
    report = client.post(
        "/api/hazards",
        data={"time_unknown": True, "area_code": "LAB"},
        headers=h(REPORTER),
        files={"photo": ("intake_no_hard_hat.jpg", jpeg_bytes(), "image/jpeg")},
    )
    assert report.status_code == 201
    draft = report.json()
    assert draft["ai_top_code"] is None and draft["initial_suggestion"] == {"area": "LAB", "code": None}
    decision = client.post(
        f"/api/hazards/{draft['id']}/confirm",
        headers=h(REPORTER),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 2, "likelihood": 1},
    )
    assert decision.status_code == 200
    login(client, SUPERVISOR)
    html = client.get("/monitoring/photo-feedback", params={"area": "LAB", "category": "floor_liquid"}).text
    assert "<dt>Original top PPE suggestion</dt><dd>None</dd>" in html
