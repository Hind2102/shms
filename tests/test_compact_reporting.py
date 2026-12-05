"""The staged browser form uses the same durable case and transition permissions as native forms."""

import json

import pytest
from sqlalchemy import select

from shms.models import Area, Hazard, Status
from shms.web.pages import _photo_review
from tests.conftest import jpeg_bytes, login
from tests.test_api import REPORTER

JSON = {"Accept": "application/json"}


def test_negotiated_intake_validates_without_creating_duplicates(client, db):
    login(client, REPORTER)
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    fields = {"area_id": area.id, "time_unknown": "true", "idem_key": "compact-case"}
    photo = {"photo": ("sample.jpg", jpeg_bytes(), "image/jpeg")}
    invalid = client.post("/report", data=fields, headers=JSON)
    assert invalid.status_code == 422 and "photo" in invalid.json()["error"].lower()
    url = client.post("/report", data=fields, files=photo, headers=JSON).json()["case_url"]
    assert client.post("/report", data=fields, files=photo, headers=JSON).json()["case_url"] == url
    conflicting = client.post(
        "/report", data=fields, files={"photo": ("different.jpg", jpeg_bytes("red"))}, headers=JSON
    )
    assert conflicting.status_code == 409 and conflicting.json()["idem_key"] != fields["idem_key"]
    case = db.scalar(select(Hazard).where(Hazard.idem_key == fields["idem_key"]))
    revision = case.workflow_revision
    note = "Liquid across the walkway could expose a passer-by."
    decision = dict(
        category_code="floor_liquid",
        consequence=4,
        likelihood=2,
        assessment_note=note,
        combined_observation=True,
        action_path="none",
        workflow_revision=revision,
    )
    failed = client.post(url, data=decision, headers=JSON)
    assert failed.status_code == 422 and failed.json()["error"]
    db.refresh(case)
    assert case.status == Status.DRAFT and case.workflow_revision == revision
    decision["no_safe_action_reason"] = "Access restricted."
    decision["immediate_action"] = "Abandoned input from the other radio branch"
    result = client.post(url, data=decision, headers=JSON)
    assert result.json()["case_url"] == f"/hazards/{case.id}?created=1"
    db.refresh(case)
    assert case.immediate_action is None and case.no_safe_action_reason == "Access restricted."
    assert case.description == case.assessment_note == note
    assert case.status == Status.OPEN and case.assignee_id == area.owner_id
    receipt = client.get(result.json()["case_url"])
    assert receipt.status_code == 200 and f"Case #{case.id}" in receipt.text and area.name in receipt.text
    before = len(case.events)
    stale = client.post(url, data=decision, headers=JSON)
    assert stale.status_code == 409 and stale.json()["case_url"] == f"/hazards/{case.id}"
    db.expire_all()
    assert len(case.events) == before


def test_native_equipment_selection_supplies_its_area(client, db):
    login(client, REPORTER)
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    fields = dict(equipment_id="HYD-PU210", time_unknown=True, area_id=area.id, idem_key="native-location")
    photo = {"photo": ("sample.jpg", jpeg_bytes(), "image/jpeg")}
    mismatch = client.post("/report", data=fields, files=photo, headers=JSON)
    assert mismatch.status_code == 422
    result = client.post("/report", data={**fields, "area_from_equipment": True}, files=photo, follow_redirects=False)
    assert result.status_code == 303
    case = db.scalar(select(Hazard).where(Hazard.idem_key == fields["idem_key"]))
    assert (case.area.code, case.equipment_id) == ("HYD", "HYD-PU210")


@pytest.mark.parametrize(
    ("status", "prediction", "expected"),
    [
        ("ran", None, "unassessable"),
        ("ran", "no", "negative"),
        ("mock", None, "mock"),
        ("failed", None, "failed"),
        ("disabled", None, "disabled"),
        ("unknown", None, "unknown"),
    ],
)
def test_review_text_only_calls_recorded_assessable_checks_negative(db, status, prediction, expected):
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    case = Hazard(
        area=area,
        photo_path="test.jpg",
        feedback_execution=json.dumps(
            {code: {"status": status, "prediction": prediction} for code in area.check_codes}
        ),
    )
    review = _photo_review(case)
    assert review["state"] == expected
    assert bool(review["negative_labels"]) == (prediction == "no")
    assert review["incomplete"] == (prediction != "no")
    case.photo_path = None
    assert _photo_review(case)["state"] == "no_photo"


def test_partial_negative_never_clears_unassessable_checks(db):
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    case = Hazard(
        area=area,
        photo_path="fixture.jpg",
        feedback_execution=json.dumps(
            {
                "no_hard_hat": {"status": "ran", "prediction": "no"},
                "no_gloves": {"status": "ran", "prediction": None},
                "no_eye_protection": {"status": "failed", "prediction": None},
            }
        ),
    )
    assert _photo_review(case) == {"state": "negative", "negative_labels": ["hard hat"], "incomplete": True}
