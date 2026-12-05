"""Photo highlights must correspond to an eligible detector result, including on the case record."""

import json

import pytest
from sqlalchemy import select

from shms import check_execution
from shms.detection.base import Box, DetectorResult, Suggestion
from shms.models import Area, Hazard, Status
from tests.conftest import OPEN_RESPONSE, jpeg_bytes, login
from tests.test_api import REPORTER


def finding():
    face = Box("face", 0.85, 0.25, 0.125, 0.5, 0.375)
    return DetectorResult(
        "yolo:fixture",
        [Suggestion("no_eye_protection", 0.85, [face], "An uncovered face in this test fixture")],
        latency_ms=1,
        visible_parts={"no_eye_protection": [face]},
    )


def test_reporter_sees_the_recorded_face_region_before_classifying_and_after_correction(client, db, monkeypatch):
    from shms.web import pages

    monkeypatch.setattr(pages, "run_detector", lambda path: finding())
    login(client, REPORTER)
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    response = client.post(
        "/report",
        data={"time_unknown": True, "area_id": area.id},
        files={"photo": ("ppe-fixture.jpg", jpeg_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200
    visible = response.text.split('<details id="photo-check-details">')[0]
    assert 'data-region="face"' in visible and "Check eye protection" in visible
    assert 'aria-label="Enlarge marked photo"' in visible
    h = db.scalar(select(Hazard).where(Hazard.status == Status.DRAFT).order_by(Hazard.id.desc()))
    saved = h.feedback_execution
    url = f"/api/hazards/{h.id}/confirm"
    result = client.post(
        url,
        headers={"X-User-Id": str(REPORTER)},
        json={
            **OPEN_RESPONSE,
            "category_code": "floor_liquid",
            "consequence": 2,
            "likelihood": 2,
            "workflow_revision": h.workflow_revision,
        },
    )
    assert result.status_code == 200, result.text
    record = client.get(f"/hazards/{h.id}")
    assert 'data-region="face"' in record.text and "Reporter selected a different category" in record.text
    db.refresh(h)
    assert h.category_code == "floor_liquid" and h.feedback_execution == saved


@pytest.mark.parametrize("status", ["disabled", "failed", "mock", "unknown"])
def test_ineligible_or_unverified_findings_never_draw_ppe_rectangles(status):
    output = {"suggestion": finding().suggestions[0].to_dict()}
    h = Hazard(
        feedback_execution=json.dumps({"no_eye_protection": {"status": status, "prediction": "yes", "output": output}})
    )
    assert check_execution.ppe_regions(h) == []


def test_absent_inverted_or_mismatched_geometry_is_never_reconstructed():
    suggestion = finding().suggestions[0].to_dict()
    box = suggestion["evidence"][0]
    suggestion["evidence"] = [{**box, "x1": 0.9}, {**box, "label": "hand"}, {**box, "y2": 1.4}, {}]
    h = Hazard(
        feedback_execution=json.dumps(
            {"no_eye_protection": {"status": "ran", "prediction": "yes", "output": {"suggestion": suggestion}}}
        )
    )
    assert check_execution.ppe_regions(h) == []
