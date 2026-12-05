"""The public reporting contract, shared photo evidence and independent close-out."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from shms import db as dbmod
from shms import report_context
from shms.main import create_app
from shms.models import Hazard, Notification
from tests.conftest import jpeg_bytes, login
from tests.test_api import OWNER_DIG, REPORTER, SUPERVISOR, h

EXCEPTION = {
    "photo_exception_reason": "Cameras are prohibited in this enclosure.",
    "photo_follow_up": "Area owner to record the inspection from the permitted access point.",
}
NO = {
    "fixed_on_spot": False,
    "no_safe_action_reason": "Entry is restricted. The area owner has the access permit.",
    "category_code": "floor_liquid",
    "consequence": 4,
    "likelihood": 2,
    "assessment_note": "Regular access to the wet grating could expose a worker to the liquid.",
}
YES = {
    "fixed_on_spot": True,
    "category_code": "floor_liquid",
    "consequence": 3,
    "likelihood": 2,
    "assessment_note": "People regularly pass the leaking connection.",
    "closure_action": "Repaired and inspected the leaking connection.",
    "control_type": "engineering",
    "residual_consequence": 3,
    "residual_likelihood": 1,
    "residual_assessment_note": "Repair removes the leak during normal operation.",
}


def upload(client, *, key="new-field", file=False, **fields):
    return client.post(
        "/api/hazards",
        headers={**h(REPORTER), "Idempotency-Key": key},
        data={"area_code": "DIG", **fields},
        files={"photo": ("report_no_hard_hat.jpg", jpeg_bytes(), "image/jpeg")} if file else None,
    )


def test_intake_records_exceptions_only_with_reason_follow_up_and_reviewed_time(app, settings, monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr("shms.web.pages.run_detector", lambda _: (_ for _ in ()).throw(AssertionError("unexpected AI")))
    for fields in (
        {},
        {"time_unknown": True},
        {"time_unknown": True, "photo_exception_reason": "Camera prohibited"},
        {"time_unknown": True, "photo_follow_up": "Inspection scheduled"},
        EXCEPTION,
    ):
        assert upload(client, **fields).status_code == 422
    assert upload(client, file=True, time_unknown=True, **EXCEPTION).status_code == 422
    before = set(settings.upload_dir.iterdir())
    first = upload(client, time_unknown=True, **EXCEPTION)
    assert first.status_code == 201
    case = first.json()
    assert case["photo_path"] is None and case["ai_model"] is None and case["ai_suggestions"] == []
    assert case["photo_exception_reason"] == EXCEPTION["photo_exception_reason"]
    assert case["intake_context"]["time_unknown"] is True
    assert EXCEPTION["photo_follow_up"] in case["events"][0]["note"]
    assert upload(client, time_unknown=True, **EXCEPTION).json()["id"] == case["id"]
    assert upload(client, time_unknown=True, **{**EXCEPTION, "photo_follow_up": "Different visit"}).status_code == 409
    assert before == set(settings.upload_dir.iterdir())


@pytest.mark.parametrize(
    "decision", [NO, {**YES, "closure_evidence_note": "Inspector recorded the leak test in the work order."}]
)
def test_photography_follow_up_reaches_area_owner_once_on_either_branch(app, db, settings, client, decision):
    api = TestClient(app)
    case = upload(api, time_unknown=True, **EXCEPTION).json()
    path = f"/api/hazards/{case['id']}/confirm"
    # Use a Low initial score to isolate the in-app photography follow-up from risk alerts.
    body = {**decision, "consequence": 2, "likelihood": 1}
    prior_mail = set(settings.mail_outbox.glob("*.eml"))
    first = api.post(path, headers=h(REPORTER), json=body)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == ("pending_verification" if body["fixed_on_spot"] else "open")
    assert api.post(path, headers=h(REPORTER), json=body).status_code != 200
    assert upload(api, time_unknown=True, **EXCEPTION).json()["replayed"]
    notices = db.scalars(sa.select(Notification).where(Notification.hazard_id == case["id"])).all()
    assert len(notices) == 1 and notices[0].user_id == OWNER_DIG and EXCEPTION["photo_follow_up"] in notices[0].message
    task_events = [e for e in first.json()["events"] if e["kind"] == "photo_follow_up_assigned"]
    assert len(task_events) == 1 and task_events[0]["actor_id"] == REPORTER and task_events[0]["at"]
    assert EXCEPTION["photo_follow_up"] in task_events[0]["note"]
    assert set(settings.mail_outbox.glob("*.eml")) == prior_mail
    login(client, OWNER_DIG)
    assert EXCEPTION["photo_follow_up"] in client.get("/notifications").text
    detail = client.get(f"/hazards/{case['id']}").text
    assert EXCEPTION["photo_exception_reason"] in detail and EXCEPTION["photo_follow_up"] in detail


def test_reported_time_is_reviewed_before_ai_and_original_context_survives_confirmation(app, monkeypatch):
    client = TestClient(app)
    from shms.web import pages

    detector = pages.run_detector
    runs = []
    monkeypatch.setattr(pages, "run_detector", lambda path: (runs.append(path), detector(path))[1])
    assert upload(client, file=True).status_code == 422
    assert upload(client, file=True, time_unknown=True, observed_at="2026-11-01T08:00").status_code == 422
    assert not runs
    case = upload(
        client,
        file=True,
        observed_at="2026-11-01T08:00",
        equipment_id="DIG-PU112",
        device_lat="24.5",
        device_lon="54.5",
    ).json()
    assert len(runs) == 1
    path = f"/api/hazards/{case['id']}/confirm"
    response = client.post(
        path,
        headers=h(REPORTER),
        json={
            **NO,
            "correction": {
                "equipment_id": "",
                "observed_at": "2026-11-01T08:30",
                "latitude": "24.6",
                "longitude": "54.4",
            },
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["location"]["source"] == "manual" and result["intake_context"]["device"]["latitude"] == 24.5
    assert result["intake_context"]["equipment_id"] == "DIG-PU112" and result["equipment_id"] is None
    assert (
        result["observed_at"] == "2026-11-01T08:30:00"
        and result["intake_context"]["observed_at"] == "2026-11-01T08:00:00"
    )
    assert any(
        "24.6" in e["note"] and e["actor_id"] == REPORTER for e in result["events"] if e["kind"] == "context_updated"
    )


def test_no_completion_requires_reporter_input_and_retains_initial_assessment(app):
    client = TestClient(app)
    case = upload(client, file=True, time_unknown=True).json()
    path = f"/api/hazards/{case['id']}"
    for missing in ("consequence", "likelihood", "fixed_on_spot", "no_safe_action_reason", "assessment_note"):
        assert (
            client.post(
                path + "/confirm", headers=h(REPORTER), json={k: v for k, v in NO.items() if k != missing}
            ).status_code
            == 422
        )
    for incomplete in (
        {"immediate_action": "Installed a temporary barrier."},
        {"no_safe_action_reason": "", "immediate_action": "Installed a temporary barrier."},
    ):
        assert client.post(path + "/confirm", headers=h(REPORTER), json={**NO, **incomplete}).status_code == 422
    assert client.get(path, headers=h(REPORTER)).json()["status"] == "draft"
    decision = client.post(path + "/confirm", headers=h(REPORTER), json=NO).json()
    assert (decision["risk_score"], decision["risk_level"]) == (8, "High")
    assert decision["assignee_id"] == decision["action_owner_id"] == OWNER_DIG and decision["action_due_at"]
    assert any(e["actor_id"] == REPORTER and e["at"] and NO["assessment_note"] in e["note"] for e in decision["events"])
    assert decision["no_safe_action_reason"] == NO["no_safe_action_reason"]


def test_implemented_control_has_separate_risk_and_future_action(app):
    client = TestClient(app)
    case = upload(client, file=True, time_unknown=True).json()
    now = datetime.now(UTC)
    payload = {
        **NO,
        "no_safe_action_reason": "",
        "immediate_action": "Isolated access to the affected bay.",
        "implemented_by": "Field operator",
        "implemented_at": (now - timedelta(minutes=10)).isoformat(),
        "temporary_consequence": 4,
        "temporary_likelihood": 1,
        "review_at": (now + timedelta(hours=4)).isoformat(),
        "follow_up_action": "Repair the flange and inspect under operating conditions.",
        "action_owner_id": OWNER_DIG,
        "action_due_at": (now + timedelta(days=2)).isoformat(),
    }
    response = client.post(f"/api/hazards/{case['id']}/confirm", headers=h(REPORTER), json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "open" and result["risk_score"] == 8 and result["residual_score"] is None
    assert any(e["kind"] == "control_recorded" and "C4 × L1" in e["note"] for e in result["events"])
    assert any(e["kind"] == "action_assigned" and payload["follow_up_action"] in e["note"] for e in result["events"])


def test_photo_observations_have_separate_case_lifecycles_and_a_single_image(app, settings):
    client = TestClient(app)
    case = upload(client, file=True, time_unknown=True).json()
    root = f"/api/hazards/{case['id']}"
    headers = {**h(REPORTER), "Idempotency-Key": "additional-1"}
    assert client.post(root + "/observations", headers=headers).status_code == 422
    assert client.post(root + "/confirm", json=NO, headers=h(REPORTER)).status_code == 200
    assert client.post(root + "/observations", headers={**h(OWNER_DIG), "Idempotency-Key": "other"}).status_code == 403
    child = client.post(root + "/observations", headers=headers)
    assert child.status_code == 201
    draft = child.json()
    assert draft["source_case_id"] == draft["photo_event_id"] == case["id"]
    assert draft["photo_path"] == case["photo_path"] and draft["ai_latency_ms"] is None
    assert draft["status"] == "draft" and draft["risk_score"] is None and draft["category_code"] is None
    assert client.post(root + "/observations", headers=headers).json()["id"] == draft["id"]
    child_path = f"/api/hazards/{draft['id']}"
    assert client.get(child_path, headers=h(OWNER_DIG)).status_code == 404
    confirmed = client.post(
        child_path + "/confirm", headers=h(REPORTER), json={**NO, "category_code": "no_hard_hat", "consequence": 2}
    )
    assert confirmed.status_code == 200 and confirmed.json()["risk_score"] == 4
    retry = client.post(root + "/observations", headers=headers)
    assert retry.status_code == 200 and retry.json()["status"] == "open"
    assert client.post(child_path + "/observations", headers=headers).status_code == 409
    assert len(list(settings.upload_dir.glob("*_report_no_hard_hat.jpg"))) == 1


def test_photo_close_is_independently_verified_and_keeps_evidence_after_reopen(app, client, settings):
    api = TestClient(app)
    case = upload(api, file=True, time_unknown=True).json()
    root = f"/api/hazards/{case['id']}"
    for decision in (YES, {**YES, "residual_likelihood": None, "closure_evidence_note": "Work order inspection."}):
        assert api.post(root + "/confirm", json=decision, headers=h(REPORTER)).status_code == 422
    response = api.post(
        root + "/confirm-with-photo",
        headers=h(REPORTER),
        data={"decision": json.dumps(YES)},
        files={"photo": ("after.jpg", jpeg_bytes("blue"), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    case = response.json()
    assert case["status"] == "pending_verification" and case["residual_score"] == 3
    photo = case["closure_photo_path"]
    event = next(e for e in case["events"] if e["kind"] == "closed")
    assert event["evidence_photo_path"] == photo and YES["residual_assessment_note"] in event["note"]
    assert api.post(root + "/verify", headers=h(REPORTER), json={"note": "Reviewed."}).status_code == 403
    assert (
        api.post(
            root + "/verify", headers=h(SUPERVISOR), json={"note": "Inspected the connection and photograph."}
        ).status_code
        == 200
    )
    reopened = api.post(root + "/reopen", headers=h(SUPERVISOR), json={"reason": "Liquid seen again."}).json()
    assert reopened["status"] == "open" and reopened["closure_photo_path"] is None
    assert any(e["evidence_photo_path"] == photo for e in reopened["events"])
    login(client, OWNER_DIG)
    assert client.get("/photos/" + photo).status_code == 200


def test_simultaneous_additional_observation_retries(settings, tmp_path, monkeypatch):
    app = create_app(database_url=f"sqlite:///{tmp_path / 'observations.db'}")
    client = TestClient(app)
    case = upload(client, file=True, time_unknown=True).json()
    root = f"/api/hazards/{case['id']}"
    client.post(root + "/confirm", headers=h(REPORTER), json=NO).raise_for_status()
    gate = Barrier(2)
    lookup = report_context.services.replay_or_conflict

    def synchronized(db, reporter, key, fingerprint):
        found = lookup(db, reporter, key, fingerprint)
        if found is None and key == "race-child":
            gate.wait(timeout=10)
        return found

    monkeypatch.setattr(report_context.services, "replay_or_conflict", synchronized)

    def add(_):
        with TestClient(app) as client:
            return client.post(root + "/observations", headers={**h(REPORTER), "Idempotency-Key": "race-child"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(add, range(2))
    assert sorted([a.status_code, b.status_code]) == [200, 201]
    assert a.json()["id"] == b.json()["id"]
    with dbmod.new_session() as db:
        child = db.scalars(sa.select(Hazard).where(Hazard.source_case_id == case["id"])).one()
        assert len(child.events) == 1


def test_migration_leaves_unavailable_original_evidence_unknown(tmp_path):
    from tests.test_migrations import _old_db

    url = _old_db(tmp_path / "intake.db")
    dbmod.migrate_to_head(url, revision="0017_intake_evidence")
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        prior = conn.exec_driver_sql("select id, kind, note from hazard_events order by id").all()
    dbmod.migrate_to_head(url, revision="0018_field_intake")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select id, kind, note from hazard_events order by id").all() == prior
        assert (
            conn.exec_driver_sql("select count(*) from hazard_events where evidence_photo_path is not null").scalar()
            == 0
        )
        assert (
            conn.exec_driver_sql("select source_case_id, intake_context, photo_exception_reason from hazards").all()
            == [(None, None, None)] * 2
        )
    engine.dispose()
