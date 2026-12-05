"""Equipment interaction geometry, isolated personas, metadata and learning analytics."""

from datetime import datetime
from itertools import combinations
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from shms import auth, equipment, management_insights, report_context, schematic_map
from shms import db as dbmod
from shms.main import create_app
from shms.models import Hazard, Status
from shms.operations import compute
from shms.photo_metadata import PhotoCapture, photo_capture
from shms.review_mode import PERSONAS, check_config
from shms.review_seed import seed_review_history
from shms.settings import PACKAGE_DIR, override_settings
from tests.test_operations import NOW, case, selection


def test_native_geometry_is_selectable_non_overlapping_and_keeps_ids():
    rows = schematic_map.assets()
    assert len(rows) == 130 and {a["id"] for a in rows} == set(equipment.all_equipment())
    for a in rows:
        x, y, w, h = schematic_map.BOXES[a["area_code"]]
        assert x < a["display_x"] - a["radius"] < a["display_x"] + a["radius"] < x + w
        assert y + 30 < a["display_y"] - a["radius"] < a["display_y"] + a["radius"] < y + h
        original = equipment.all_equipment()[a["id"]]
        assert (a["x"], a["y"]) == (original.x, original.y)
    for a, b in combinations(rows, 2):
        assert (
            abs(a["display_x"] - b["display_x"]) > a["radius"] + b["radius"] + 5
            or abs(a["display_y"] - b["display_y"]) > a["radius"] + b["radius"] + 5
        )


def test_schematic_projects_default_and_custom_pin_without_mutating_it():
    a = equipment.all_equipment()["HYD-PU210"]
    h = SimpleNamespace(equipment_id=a.id, x=a.x, y=a.y, area=SimpleNamespace(code=a.area_code))
    visual = next(r for r in schematic_map.assets() if r["id"] == a.id)
    assert schematic_map.position(h) == (visual["display_x"], visual["display_y"])
    before = (h.x, h.y)
    h.x += 2
    assert schematic_map.position(h) != (visual["display_x"], visual["display_y"])
    assert (h.x, h.y) == (before[0] + 2, before[1])
    h.x = h.y = None
    assert schematic_map.position(h) == (None, None)


@pytest.fixture
def review_app(settings, tmp_path):
    folder = tmp_path / "review-instance"
    folder.mkdir()
    override_settings(
        review_mode=True,
        demo_mode=False,
        database_url=f"sqlite:///{folder}/shms_review.db",
        upload_dir=folder / "uploads",
        mail_outbox=folder / "outbox",
        instance_dir=folder / "instance",
    )
    try:
        yield create_app()
    finally:
        override_settings(review_mode=False)


def test_every_review_persona_requires_the_walkthrough_password_and_csrf(review_app):
    with TestClient(review_app) as client:
        r = client.get("/")
        assert r.status_code == 200 and 'id="preview-role"' in r.text and "Sign out" not in r.text
        assert "Site Hazard<br>Management System" in r.text
        assert client.post("/review/role", data={"persona": "sara"}).status_code == 403
        for persona in PERSONAS:
            form = {"persona": persona, "csrf_token": client.cookies[auth.CSRF_COOKIE]}
            assert client.post("/review/role", data=form).status_code == 422
            r = client.post("/review/role", data={**form, "password": "123"})
            assert r.status_code == 200
            assert f'value="{persona}" selected' in r.text
            assert client.get("/work").status_code == 200
        bad = client.post("/review/role", data={"persona": "admin", "csrf_token": client.cookies[auth.CSRF_COOKIE]})
        assert bad.status_code == 422
        # JSON API never accepts the role-preview cookie as authentication.
        assert client.get("/api/hazards").status_code == 401


def test_review_rejects_remote_requests_and_ordinary_database(review_app, settings):
    with TestClient(review_app, client=("203.0.113.5", 1234)) as remote:
        assert remote.get("/").status_code == 403
    with pytest.raises(RuntimeError):
        check_config(settings, "sqlite:///shms.db")


def test_extra_history_is_idempotent_has_full_coverage_and_independent_closure(review_app):
    with dbmod.new_session() as db:
        initial = list(db.scalars(select(Hazard).where(Hazard.idem_key.like("review-v2-%"))))
        assert len(initial) == 390
        assert {h.equipment_id for h in initial} == set(equipment.all_equipment())
        assert (max(h.created_at for h in initial) - min(h.created_at for h in initial)).days > 1000
        assert {h.status for h in initial} == {Status.OPEN, Status.PLANNED, Status.PENDING_VERIFICATION, Status.CLOSED}
        assert all(h.verified_by_id != h.closed_by_id for h in initial if h.status == Status.CLOSED)
        assert all(h.risk_basis == "synthetic_assessed" and not h.ai_model for h in initial)
        seed_review_history(db)
        assert len(list(db.scalars(select(Hazard).where(Hazard.idem_key.like("review-v2-%"))))) == 390


def test_fixture_metadata_nearby_requires_explicit_review_mode(settings):
    with Image.open(PACKAGE_DIR / "static/location_demo.jpg") as im:
        capture = photo_capture(im)
    assert capture == PhotoCapture("2026-12-03T10:00:00+04:00", 0.0, 0.0)
    assert report_context.context_for_photo(capture)["candidates"] == []
    try:
        override_settings(review_mode=True)
        result = report_context.context_for_photo(capture)
        assert result["simulated"] and "SIMULATED" in result["message"]
        assert result["equipment_id"] is None  # multiple options still need a human selection
        assert [r["id"] for r in result["candidates"]][0] == "HYD-PU210"
        assert result["candidates"][0]["distance_m"] == 0
        real = report_context.context_for_photo(PhotoCapture(None, 24.5, 54.5))
        assert not real["simulated"] and real["candidates"] == []
        assert all(a.latitude is None for a in equipment.all_equipment().values())
    finally:
        override_settings(review_mode=False)


def test_management_repeats_mean_same_equipment_and_type(empty_db):
    a = case(empty_db, datetime(2026, 12, 1))
    b = case(empty_db, datetime(2026, 12, 2))
    b.category_code = "walkway_obstruction"
    empty_db.commit()
    insight = management_insights.build(compute(empty_db, selection(), NOW))
    assert insight["repeat"] is None
    case(empty_db, datetime(2026, 12, 2))
    insight = management_insights.build(compute(empty_db, selection(), NOW))
    assert insight["repeat"]["id"] == a.equipment_id and insight["repeat"]["n"] == 2
    assert sum(c["n"] for r in insight["matrix"] for c in r["cells"]) == 3


def test_review_photo_flow_preserves_exif_and_allows_time_correction(review_app):
    with TestClient(review_app) as client:
        client.get("/report?asset=HYD-PU210")
        csrf = client.cookies[auth.CSRF_COOKIE]
        client.post("/review/role", data={"persona": "ahmed", "password": "123", "csrf_token": csrf}).raise_for_status()
        picture = (PACKAGE_DIR / "static/location_demo.jpg").read_bytes()
        context = client.post(
            "/report/photo-context", data={"csrf_token": csrf}, files={"photo": ("fixture.jpg", picture, "image/jpeg")}
        )
        assert context.status_code == 200 and context.json()["captured_at"].endswith("+04:00")
        with dbmod.new_session() as db:
            from shms.models import Area

            area = db.scalar(select(Area).where(Area.code == "HYD"))
            area_id = area.id
        r = client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "area_id": area_id,
                "equipment_id": "HYD-PU210",
                "observed_at": "2026-12-03T11:00:00+04:00",
                "device_lat": "24.5",
                "device_lon": "54.5",
                "device_accuracy": "12",
            },
            files={"photo": ("fixture.jpg", picture, "image/jpeg")},
            follow_redirects=False,
        )
        assert r.status_code == 303
        hazard_id = int(r.headers["location"].split("/")[2])
        with dbmod.new_session() as db:
            h = db.get(Hazard, hazard_id)
            assert h.equipment_id == "HYD-PU210"
            assert h.photo_captured_at == "2026-12-03T10:00:00+04:00"
            assert h.observed_at == "2026-12-03T11:00:00+04:00"
            assert h.location_source == "photo" and h.location_latitude == h.location_longitude == 0
            assert h.observation_source == "reporter"
        assert client.get(r.headers["location"]).status_code == 200
