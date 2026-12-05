"""Independent Area Owner decisions and the confirmed incident inbox."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from shms import services, work_controls
from shms.models import Area, Hazard, Notification, Role, Status, User, utcnow
from tests.conftest import CLOSE, login
from tests.test_api import h as headers
from tests.test_observation_submission import JSON, draft, observation, submission


def pending(db, area, reporter, closer):
    case = services.create_draft(db, reporter, area, None, None)
    services.confirm(db, case, reporter, services.Confirmation("floor_liquid", 2, likelihood=1))
    services.close(db, case, closer, "Replaced the leaking seal", **CLOSE)
    db.commit()
    return case


def test_owner_reviews_from_home_and_queue_with_competing_submission(client, db):
    area = db.scalar(select(Area).where(Area.code == "HYD"))
    employee = db.scalar(select(User).where(User.username == "ahmed"))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    case = pending(db, area, employee, supervisor)
    # Historical demonstration data uses a synthetic basis; new owner sign-offs still require a note.
    case.risk_basis = "synthetic_assessed"
    db.commit()
    url = f"/hazards/{case.id}"
    decision = {"workflow_revision": case.workflow_revision, "note": "Checked the seal under operating pressure."}
    assert (
        client.post("/api" + url + "/verify", headers=headers(area.owner_id), json={**decision, "note": ""}).status_code
        == 422
    )
    login(client, area.owner_id)
    assert "Closures to verify" in client.get("/").text
    queue = client.get("/queue?focus=verification")
    assert f'href="{url}#verify-form"' in queue.text and case.closure_evidence_note in queue.text
    page = client.get(url).text
    assert 'id="verify-form"' in page and f'action="{url}/reject"' in page
    assert client.post(url + "/verify", data=decision, follow_redirects=False).status_code == 303
    db.refresh(case)
    assert case.status == Status.CLOSED and case.verified_by_id == area.owner_id
    assert any(e.kind == "verified" and e.note == decision["note"] for e in case.events)
    assert f'data-queue-case="{case.id}"' not in client.get("/queue?focus=verification").text
    stale = client.post(
        "/api" + url + "/reject",
        headers=headers(employee.id),
        json={"workflow_revision": decision["workflow_revision"], "reason": "Earlier view"},
    )
    assert stale.status_code == 409
    assert (
        client.post(
            "/api" + url + "/reopen",
            headers=headers(area.owner_id),
            json={"workflow_revision": case.workflow_revision, "reason": "Recheck"},
        ).status_code
        == 403
    )


def test_owner_can_return_repair_and_inspect_new_evidence_after_reopening(client, db):
    area = db.scalar(select(Area).where(Area.code == "HYD"))
    employee = db.scalar(select(User).where(User.username == "ahmed"))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    case = pending(db, area, employee, supervisor)
    login(client, area.owner_id)
    path = f"/hazards/{case.id}"
    returned = client.post(
        path + "/reject", data={"reason": "Inspection result missing", "workflow_revision": case.workflow_revision}
    )
    assert returned.status_code == 200
    db.refresh(case)
    assert case.status == Status.OPEN
    assert any(
        e.kind == "rejected" and e.actor_id == area.owner_id and e.note == "Inspection result missing"
        for e in case.events
    )
    assert db.scalar(
        select(Notification.id).where(
            Notification.hazard_id == case.id,
            Notification.user_id == supervisor.id,
            Notification.message.contains("returned after verification review"),
        )
    )
    services.close(db, case, supervisor, "Resubmitted with inspection", **CLOSE)
    services.verify(db, case, employee, "Checked the seal")
    services.reopen(db, case, supervisor, "Fresh leak")
    services.close(db, case, supervisor, "Changed the seal again", **CLOSE)
    services.verify(db, case, area.owner, "Inspected the new repair")
    assert case.verified_by_id == area.owner_id


@pytest.mark.parametrize(
    "conflict",
    [
        "reporter",
        "closer",
        "action_owner",
        "started_by",
        "completed_by",
        "former_owner",
        "earlier_closer",
        "unknown_closer",
    ],
)
def test_ineligible_owner_cannot_approve_or_return_through_direct_requests(client, db, conflict):
    area = db.scalar(select(Area).where(Area.code == "HYD"))
    owner = area.owner
    employee = db.scalar(select(User).where(User.username == "ahmed"))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    reporter = owner if conflict == "reporter" else employee
    case = services.create_draft(db, reporter, area, None, None)
    services.confirm(db, case, reporter, services.Confirmation("floor_liquid", 2, likelihood=1))
    if conflict in ("action_owner", "started_by", "completed_by"):
        assignee = owner if conflict == "action_owner" else employee
        recorder = owner if conflict == "completed_by" else supervisor
        action = work_controls.add_action(
            db, case, supervisor, "Repair seal", assignee.id, utcnow() + timedelta(days=1)
        )
        if conflict == "started_by":
            work_controls.update_action(db, case, owner, action.id, None)
        work_controls.complete_action(db, case, recorder, action.id, "Inspection WO-123")
    if conflict == "earlier_closer":
        services.close(db, case, owner, "First repair", **CLOSE)
        services.reject(db, case, supervisor, "Evidence incomplete")
    services.close(db, case, owner if conflict == "closer" else supervisor, "Repaired seal", **CLOSE)
    if conflict == "former_owner":
        area.owner = db.scalar(select(User).where(User.username == "layla"))
    if conflict == "unknown_closer":
        case.closed_by_id = None
    db.commit()
    login(client, owner.id)
    path = f"/hazards/{case.id}"
    assert f'data-queue-case="{case.id}"' not in client.get("/queue?focus=verification").text
    page = client.get(path).text
    assert 'id="verify-form"' not in page and f'action="{path}/reject"' not in page
    for action, field in (("verify", "note"), ("reject", "reason")):
        data = {"workflow_revision": case.workflow_revision, field: "Inspected the seal"}
        assert client.post("/api" + path + "/" + action, headers=headers(owner.id), json=data).status_code == 403
        assert client.post(path + "/" + action, data=data, follow_redirects=False).status_code == 403
    if conflict == "former_owner":
        assert case.id in services.verifiable_case_ids(db, area.owner, (case,))


def test_manager_alerts_only_for_high_and_extreme_and_retry_deduplicates(client, db, settings):
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    high = observation("liquid_leak", "Oil at the valve", 5, "unidentified_liquid")
    extreme = observation("access_housekeeping", "Obstructed walkway", 5, "walkway_obstruction")
    extreme["fields"]["likelihood"] = 5
    moderate = observation("restricted_entry", "Restricted entry", 4)
    moderate["group"] = "act"
    moderate["fields"]["likelihood"] = 1
    body = submission(root.workflow_revision, high, extreme, moderate)
    previous_mail = set(settings.mail_outbox.glob("*.eml"))
    result = client.post(path + "/confirm", data=body, headers=JSON)
    assert result.status_code == 200, result.text
    ids = result.json()["case_ids"]
    assert client.post(path + "/confirm", data=body, headers=JSON).json()["case_ids"] == ids
    db.expire_all()
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    manager = db.scalar(select(User).where(User.role == Role.MANAGER))
    new_mail = set(settings.mail_outbox.glob("*.eml")) - previous_mail
    manager_mail = [path for path in new_mail if f"To: {manager.email}" in path.read_text()]
    assert len(manager_mail) == 2
    for i, case_id in enumerate(ids):
        recipients = list(
            db.scalars(
                select(Notification.user_id).where(
                    Notification.hazard_id == case_id, Notification.message.contains("Alerted because:")
                )
            )
        )
        expected = [root.area.owner_id, supervisor.id] + ([manager.id] if i < 2 else [])
        assert sorted(recipients) == sorted(expected)
    login(client, manager.id)
    case = db.get(Hazard, ids[1])
    snapshot = (case.status, case.workflow_revision, len(case.events))
    # A batch of overdue reminders should never push a new incident off this panel.
    for i in range(4):
        db.add(Notification(user_id=manager.id, hazard=root, message=f"Overdue reminder {i}"))
    db.commit()
    for route in ("/", "/dashboard"):
        panel = client.get(route).text.split('id="management-alerts"', 1)[1].split("</section>", 1)[0]
        assert f'href="/hazards/{case.id}"' in panel and root.area.name in panel
    inbox = client.get("/notifications")
    assert f'href="/hazards/{case.id}"' in inbox.text and "Extreme risk" in inbox.text
    db.expire_all()
    assert (case.status, case.workflow_revision, len(case.events)) == snapshot
    assert db.scalar(
        select(Notification.read).where(Notification.hazard_id == case.id, Notification.user_id == manager.id)
    )
    assert case not in services.role_home(db, manager)["incident_alerts"]
