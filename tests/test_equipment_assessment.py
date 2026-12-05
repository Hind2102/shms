"""New v1.8 behaviour: assessed risk, equipment recurrence and capture-context provenance."""

import io
import json
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from shms import equipment, heatmap, report_context, services, site_layout, taxonomy
from shms.models import Role, Status
from shms.photo_metadata import PhotoCapture
from shms.settings import override_settings
from tests.conftest import CLOSE, OPEN_RESPONSE, jpeg_bytes, login
from tests.test_api import REPORTER, create, h
from tests.test_workflow import area, report, users


def test_all_equipment_ids_are_unique_and_inside_their_zones():
    assets = equipment.all_equipment()
    # The map was explicitly expanded; the original seed register remains 36 assets.
    assert len(assets) == 130 and "HYD-PU210" in assets
    assert len(equipment.all_equipment(equipment.REGISTER)) == 36
    assert all(site_layout.REPORTING[a.area_code].contains(a.x, a.y) for a in assets.values())
    assert all(a.latitude is None and a.longitude is None for a in assets.values())


def test_gps_matching_needs_configured_coordinates_and_does_not_guess():
    a = equipment.all_equipment()["HYD-PU210"]
    assert equipment.gps_candidates(24.5, 54.5, {a.id: a}) == []
    surveyed = replace(a, latitude=24.5, longitude=54.5)
    matches = equipment.gps_candidates(24.50001, 54.5, {a.id: surveyed})
    assert len(matches) == 1 and matches[0]["distance_m"] < 2
    assert equipment.gps_candidates(25.0, 55.0, {a.id: surveyed}) == []


def test_ambiguous_photo_gps_requires_a_choice(monkeypatch):
    a = replace(equipment.all_equipment()["HYD-PU210"], latitude=24.5, longitude=54.5)
    b = replace(a, id="HYD-PU220", latitude=24.50001)
    monkeypatch.setattr(equipment, "all_equipment", lambda: {a.id: a, b.id: b})
    result = report_context.context_for_photo(PhotoCapture(latitude=24.5, longitude=54.5))
    assert len(result["candidates"]) == 2 and result["equipment_id"] is None


def test_photo_gps_not_upload_location_controls_matching():
    photo = PhotoCapture("2026-12-01T10:00:00+04:00", 24.5, 54.5)
    device = services.DeviceLocation(25.0, 55.0, 8)
    assert services.report_location(photo, device) == (24.5, 54.5, None, "photo")


def test_metadata_preview_is_authenticated_csrf_protected_and_does_not_store_photos(client, settings):
    login(client, REPORTER)
    original = set(settings.upload_dir.iterdir())
    exif = Image.Exif()
    exif[34665] = {36867: "2026:12:01 10:30:12", 36881: "+04:00"}
    exif[34853] = {1: "N", 2: (24, 30, 0), 3: "E", 4: (54, 30, 0)}
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, "JPEG", exif=exif)
    result = client.post("/report/photo-context", files={"photo": ("photo.jpg", buf.getvalue(), "image/jpeg")})
    assert result.status_code == 200
    assert result.json()["captured_at"] == "2026-12-01T10:30:12+04:00"
    assert result.json()["equipment_id"] is None  # synthetic plan has no surveyed GPS
    assert set(settings.upload_dir.iterdir()) == original
    bad = client.post("/report/photo-context", data={"csrf_token": "forged"}, files={"photo": ("p.jpg", jpeg_bytes())})
    assert bad.status_code == 403


def test_missing_capture_time_stays_unknown(client):
    result = create(client).json()
    assert result["observed_at"] is None and result["photo_captured_at"] is None
    assert result["created_at"]  # upload time remains available, separately


def test_draft_context_edits_preserve_original_photo_metadata(empty_db):
    reporter = users(empty_db)[Role.REPORTER][0]
    capture = PhotoCapture("2026-12-01T10:00:00+04:00", 24.5, 54.5)
    draft = services.create_draft(empty_db, reporter, area(empty_db), "p.jpg", None, capture=capture)
    report_context.update_draft(
        empty_db,
        draft,
        reporter,
        equipment_id="DIG-PU112",
        observed_at="2026-12-01T09:30:00+04:00",
        latitude="24.6",
        longitude="54.6",
    )
    assert draft.equipment_id == "DIG-PU112" and draft.x == equipment.all_equipment()["DIG-PU112"].x
    assert draft.observed_at == "2026-12-01T09:30:00+04:00" and draft.observation_source == "reporter"
    assert draft.photo_captured_at == capture.taken_at and draft.photo_latitude == 24.5
    assert draft.location_latitude == 24.6 and draft.location_source == "manual"
    assert draft.events[-1].kind == "context_updated"


def test_wrong_area_equipment_and_nonreporter_edits_rejected(empty_db):
    roles = users(empty_db)
    draft = services.create_draft(empty_db, roles[Role.REPORTER][0], area(empty_db), "p.jpg", None)
    with pytest.raises(services.WorkflowError, match="different area"):
        report_context.update_draft(empty_db, draft, roles[Role.REPORTER][0], equipment_id="HYD-PU210")
    with pytest.raises(services.PermissionDenied):
        report_context.update_draft(empty_db, draft, roles[Role.AREA_OWNER][0], observed_at="2026-12-01T10:00:00")


def test_new_report_requires_assessed_likelihood(client):
    hid = create(client).json()["id"]
    response = client.post(
        f"/api/hazards/{hid}/confirm",
        headers=h(REPORTER),
        json={**OPEN_RESPONSE, "category_code": "no_hard_hat", "consequence": 3},
    )
    assert response.status_code == 422


def test_recurrence_adds_heat_without_overwriting_likelihood(empty_db):
    reporter = users(empty_db)[Role.REPORTER][0]
    cases = []
    for _ in range(2):
        draft = services.create_draft(empty_db, reporter, area(empty_db), "p.jpg", None, equipment_id="DIG-PU112")
        cases.append(
            services.confirm(empty_db, draft, reporter, services.Confirmation("floor_liquid", 3, likelihood=2))
        )
        empty_db.flush()
        heat = heatmap.compute(empty_db, heatmap.Filters())
        if len(cases) == 1:
            first = heat.zones["DIG"].weight
    assert all(c.likelihood == 2 and c.risk_score == 6 for c in cases)
    assert heat.zones["DIG"].weight == 2 * first
    assert len(equipment.case_history(empty_db, "DIG-PU112")) == 2


def test_residual_likelihood_can_fall_without_reducing_consequence(empty_db):
    hz = report(empty_db, consequence=4, likelihood=4)
    services.close(
        empty_db,
        hz,
        hz.area.owner,
        "Engineered isolation installed",
        control_type="engineering",
        residual_consequence=4,
        residual_likelihood=1,
        closure_evidence_note="Inspection and work-order evidence",
    )
    assert (hz.risk_score, hz.residual_consequence, hz.residual_likelihood, hz.residual_score) == (16, 4, 1, 4)
    assert hz.status == Status.PENDING_VERIFICATION
    with pytest.raises(services.WorkflowError, match="what you checked"):
        services.verify(empty_db, hz, users(empty_db)[Role.SUPERVISOR][0])


def test_closure_requires_evidence_and_recurring_source_action(empty_db):
    reporter = users(empty_db)[Role.REPORTER][0]
    cases = []
    for _ in range(2):
        draft = services.create_draft(empty_db, reporter, area(empty_db), "p.jpg", None, equipment_id="DIG-PU112")
        cases.append(
            services.confirm(empty_db, draft, reporter, services.Confirmation("floor_liquid", 3, likelihood=2))
        )
    hz = cases[-1]
    with pytest.raises(services.WorkflowError, match="source investigation"):
        services.close(empty_db, hz, hz.area.owner, "Cleaned", **CLOSE)
    services.close(
        empty_db,
        hz,
        hz.area.owner,
        "Corrected",
        **CLOSE,
        cause_note="Seal issue confirmed",
        source_action="Seal replaced and leak check completed",
    )
    services.verify(
        empty_db, hz, users(empty_db)[Role.SUPERVISOR][0], "Inspected the repair and checked recorded evidence"
    )
    assert hz.status == Status.CLOSED


def test_live_equipment_pages_and_map_link_to_case_history(client):
    login(client, REPORTER)
    page = client.get("/equipment/HYD-PU210")
    assert page.status_code == 200 and "Pump 210" in page.text and "/report?asset=HYD-PU210" in page.text
    page = client.get("/site")
    assert 'id="equipment-layer"' in page.text and "/equipment/HYD-PU210" in page.text
    assert 'id="toggle-heat"' in page.text and "Suggested route" not in page.text


def test_runtime_gate_fails_closed_but_manual_ppe_reporting_remains(settings, empty_db, tmp_path):
    override_settings(detector="yolo", ai_release_file=tmp_path / "absent.json")
    assert taxonomy.enabled_codes() == []
    assert "no_hard_hat" in area(empty_db).report_codes
    release = tmp_path / "wrong.json"
    release.write_text(json.dumps({"approved": ["no_hard_hat"], "runtime_contract": {"detector": "ollama:test"}}))
    override_settings(ai_release_file=release)
    assert taxonomy.enabled_codes() == []


def test_release_caveats_survive_regeneration():
    from evaluation.release_gate import decide

    root = Path(__file__).resolve().parents[1]
    metrics = json.loads((root / "evaluation/results/yolo_sh17_yolo9e/metrics.json").read_text())
    gate = json.loads((root / "evaluation/release_gate.json").read_text())
    result = decide(metrics, gate)
    assert "failed external validation" in result["notes"]["no_hard_hat"]["label"]
    assert result["runtime_contract"]["weights_sha256"]


def test_invalid_assessment_keeps_entered_form_values(client):
    login(client, REPORTER)
    hid = create(client).json()["id"]
    response = client.post(
        f"/hazards/{hid}/confirm",
        data={
            **OPEN_RESPONSE,
            "category_code": "floor_liquid",
            "consequence": "3",
            "likelihood": "0",
            "description": "Liquid beside seal; identity not confirmed",
            "assessment_note": "Walkway exposed",
            "observed_at": "2026-12-01T09:30:00+04:00",
        },
    )
    assert response.status_code == 200 and "Assess likelihood from 1-5" in response.text
    assert "Liquid beside seal; identity not confirmed" in response.text
    assert "2026-12-01T09:30:00+04:00" in response.text
    result = client.get(f"/api/hazards/{hid}", headers=h(REPORTER)).json()
    assert result["status"] == "draft" and result["observed_at"] is None


@pytest.mark.parametrize("content", ["[]", "not-json", '{"approved":null}'])
def test_malformed_release_disables_ai_without_disabling_reporting(settings, empty_db, tmp_path, content):
    release = tmp_path / "bad.json"
    release.write_text(content)
    override_settings(detector="yolo", ai_release_file=release)
    assert taxonomy.enabled_codes() == []
    assert "no_hard_hat" in area(empty_db).report_codes
