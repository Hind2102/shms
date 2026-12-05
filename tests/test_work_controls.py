"""Accountable temporary decisions, permanent work, and recurrent deadline scans."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from shms import db as dbmod
from shms import escalate, services
from shms import work_controls as work
from shms.models import Area, Hazard, HazardEvent, Notification, Role, Status, User, utcnow
from shms.settings import get_settings
from shms.work_models import ControlDecision
from tests.conftest import CLOSE, login
from tests.test_workflow import report, users


def control(db, h, actor, now, **overrides):
    fields = dict(
        hazard_addressed="Reported slippery surface",
        measure="Marked training area",
        implemented_by="Field observer",
        implemented_at=now - timedelta(minutes=1),
        residual_consequence=3,
        residual_likelihood=1,
        review_at=now + timedelta(hours=1),
        expires_at=now + timedelta(hours=2),
    )
    return work.record_control(db, h, actor, at=now, **(fields | overrides))


def test_review_history_permissions_cutoffs_and_replacement(empty_db):
    db = empty_db
    now = utcnow()
    h = report(db, at=now)
    owner, other = users(db)[Role.AREA_OWNER]
    sup = users(db)[Role.SUPERVISOR][0]
    with pytest.raises(services.PermissionDenied):
        control(db, h, other, now)
    c = control(db, h, owner, now)
    with pytest.raises(services.PermissionDenied):
        work.decide_control(db, h, owner, c.id, "accepted", "Observed")
    with pytest.raises(services.WorkflowError, match="conditions"):
        work.decide_control(db, h, sup, c.id, "accepted_with_conditions", "Observed")
    when = now + timedelta(minutes=10)
    d = work.decide_control(db, h, sup, c.id, "needs_information", "Record affected area", at=when)
    assert d.reviewer_id == sup.id and d.reviewed_at == when
    assert work.period_indicators(db, [h.id], when)["pending_controls"] == {h.id}
    assert not work.period_indicators(db, [h.id], when + timedelta(seconds=1))["pending_controls"]
    later = when + timedelta(minutes=5)
    replacement = control(db, h, owner, later, supersedes_id=c.id)
    with pytest.raises(services.WorkflowConflict):
        work.decide_control(db, h, sup, c.id, "accepted", "Too late")
    assert work.period_indicators(db, [h.id], later + timedelta(seconds=1))["pending_controls"] == {h.id}
    work.decide_control(
        db,
        h,
        sup,
        replacement.id,
        "accepted_with_conditions",
        "Checked the site record",
        "Inspect each shift",
        at=later,
    )
    work.decide_control(
        db, h, sup, replacement.id, "rejected", "Inspection evidence withdrawn", at=later + timedelta(minutes=1)
    )
    assert work.queues(db, sup, later)["groups"]["attention"][0]["h"].id == h.id
    assert not work.queues(db, other, later)["rows"]
    saved = work.case_export(db, h)["temporary_controls"]
    assert saved[0]["replaced_at"] == later.isoformat() + "Z"
    assert [d["decision"] for d in saved[1]["decisions"]] == ["accepted_with_conditions", "rejected"]
    assert saved[1]["decisions"][0]["conditions"] == "Inspect each shift"
    assert h.status == Status.OPEN and h.residual_score is None


def test_expired_control_cannot_be_accepted(empty_db):
    now = utcnow()
    h = report(empty_db, at=now)
    c = control(empty_db, h, h.area.owner, now)
    with pytest.raises(services.WorkflowError, match="expired"):
        work.decide_control(
            empty_db, h, users(empty_db)[Role.SUPERVISOR][0], c.id, "accepted", "Checked", at=c.expires_at
        )
    assert not c.decisions


def test_permanent_actions_block_verification_and_require_evidence(empty_db):
    db = empty_db
    now = utcnow()
    h = report(db, at=now)
    own = h.area.owner
    rep = users(db)[Role.REPORTER][0]
    sup = users(db)[Role.SUPERVISOR][0]
    due = now + timedelta(hours=1)
    a = work.add_action(db, h, own, "Verify replacement part", rep.id, due, at=now)
    b = work.add_action(db, h, own, "Inspect repair record", own.id, due, at=now)
    with pytest.raises(services.PermissionDenied):
        work.complete_action(db, h, users(db)[Role.AREA_OWNER][1], a.id, "Invalid actor")
    work.update_action(db, h, rep, a.id, None, at=now)
    assert a.status == "in_progress"
    assert work.queues(db, rep, now)["rows"][0]["h"].id == h.id
    with pytest.raises(services.WorkflowError, match="evidence"):
        work.complete_action(db, h, rep, a.id, " ")
    work.complete_action(db, h, rep, a.id, "Training inspection 01", at=now)
    services.close(db, h, own, "Training repair completed", at=now, **CLOSE)
    with pytest.raises(services.WorkflowError, match="outstanding"):
        services.verify(db, h, sup, "Inspected", at=due)
    assert h.status == Status.PENDING_VERIFICATION
    when = due + timedelta(hours=1)
    assert work.period_indicators(db, [h.id], when)["overdue_actions"] == {h.id}
    work.complete_action(db, h, own, b.id, "Training inspection 02", at=when)
    assert work.period_indicators(db, [h.id], when)["overdue_actions"] == {h.id}
    assert not work.period_indicators(db, [h.id], when + timedelta(seconds=1))["overdue_actions"]
    services.verify(db, h, sup, "Inspected training records 01 and 02", at=when)
    assert h.status == Status.CLOSED
    assert work.case_export(db, h)["permanent_actions"][1]["evidence"] == "Training inspection 02"


def test_scheduled_control_and_action_alerts_once_without_page_or_mail_delivery(empty_db):
    db = empty_db
    now = utcnow()
    h = report(db, at=now)
    h.area.owner.email = "owner@shms.example"
    c = control(db, h, h.area.owner, now)
    a = work.add_action(db, h, h.area.owner, "Inspection evidence", h.area.owner_id, c.review_at, at=now)
    db.commit()
    changes = escalate.run(db, c.review_at)
    db.commit()
    assert changes == [(h.id, "Temporary control review overdue"), (h.id, "Permanent action overdue")]
    assert c.review_alerted_at == a.overdue_alerted_at == c.review_at
    assert (h.id, "Temporary control expired") in escalate.run(db, c.expires_at)
    db.commit()
    count = db.scalar(select(func.count(Notification.id)))
    assert not escalate.run(db, c.expires_at + timedelta(seconds=20))
    assert count == db.scalar(select(func.count(Notification.id)))
    assert db.scalar(select(func.count(HazardEvent.id)).where(HazardEvent.kind == "work_escalated")) == 3
    assert any("Permanent action overdue" in path.read_text() for path in get_settings().mail_outbox.glob("*.eml"))


def test_rolled_back_action_has_no_notification_or_outbox_file(empty_db):
    h = report(empty_db)
    h.area.owner.email = "owner@shms.example"
    empty_db.commit()
    work.add_action(empty_db, h, h.area.owner, "Repair record", h.area.owner_id, utcnow() + timedelta(days=1))
    empty_db.rollback()
    assert not list(get_settings().mail_outbox.glob("*.eml"))
    assert not empty_db.scalar(select(func.count(Notification.id)))


def test_competing_decisions_commit_only_the_reviewed_revision(settings, tmp_path):
    dbmod.init_engine(f"sqlite:///{tmp_path / 'work.db'}")
    dbmod.create_all()
    with dbmod.new_session() as db:
        owner = User(name="Owner", role=Role.AREA_OWNER)
        sup = User(name="Safety", role=Role.SUPERVISOR)
        db.add_all([owner, sup, User(name="Field", role=Role.REPORTER)])
        db.flush()
        db.add(Area(code="DIG", name="Synthetic", owner_id=owner.id))
        h = report(db)
        c = control(db, h, owner, utcnow())
        db.commit()
        hid, cid, reviewer = h.id, c.id, sup.id
    with dbmod.new_session() as first, dbmod.new_session() as second:
        h1, h2 = first.get(Hazard, hid), second.get(Hazard, hid)
        work.decide_control(first, h1, first.get(User, reviewer), cid, "rejected", "Measured gap")
        first.commit()
        with pytest.raises(services.WorkflowConflict):
            work.decide_control(second, h2, second.get(User, reviewer), cid, "accepted", "Old form")
        second.rollback()
        assert second.scalar(select(func.count(ControlDecision.id))) == 1


def test_queue_read_and_explicit_review_are_separate(client, db):
    owner = db.scalar(select(User).where(User.role == Role.AREA_OWNER).order_by(User.id))
    area = db.scalar(select(Area).where(Area.owner_id == owner.id))
    reporter = db.scalar(select(User).where(User.role == Role.REPORTER))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    h = services.create_draft(db, reporter, area, "synthetic.jpg", None)
    services.confirm(
        db, h, reporter, services.Confirmation(category_code=area.report_codes[0], consequence=4, likelihood=4)
    )
    now = utcnow()
    c = control(db, h, owner, now)
    work.add_action(db, h, owner, "Demonstration repair evidence", owner.id, now + timedelta(days=1))
    db.commit()
    login(client, owner.id)
    page = client.get("/work")
    assert page.status_code == 200 and "Demonstration repair evidence" in page.text and "Latest update" in page.text
    path = f"/hazards/{h.id}/temporary-controls/{c.id}/decisions"
    assert (
        client.post(
            path, data={"workflow_revision": h.workflow_revision, "decision": "accepted", "reason": "Owner attempt"}
        ).status_code
        == 403
    )
    login(client, supervisor.id)
    client.get("/notifications")
    assert c.decision == "awaiting_review"
    case_page = client.get(f"/hazards/{h.id}")
    assert "Record supervisor decision" in case_page.text
    path = f"/hazards/{h.id}/temporary-controls/{c.id}/decisions"
    body = {"workflow_revision": h.workflow_revision, "decision": "accepted", "reason": "Observed synthetic evidence"}
    assert client.post(path, data=body, follow_redirects=False).status_code == 303
    assert client.post(path, data=body, follow_redirects=False).status_code == 409
    db.expire_all()
    assert c.decision == "accepted" and h.status == Status.OPEN


def test_reopening_does_not_reactivate_controls_ended_by_verified_closure(empty_db):
    db = empty_db
    start = utcnow() - timedelta(hours=6)
    h = report(db, at=start)
    owner = h.area.owner
    supervisor = users(db)[Role.SUPERVISOR][0]
    previous = control(db, h, owner, start)
    verified = start + timedelta(minutes=30)
    services.close(db, h, owner, "Synthetic completion", at=verified, **CLOSE)
    services.verify(db, h, supervisor, "Checked the completed work", at=verified)
    services.reopen(db, h, supervisor, "Separate observation after completed work", at=verified + timedelta(minutes=5))
    assert work.case_export(db, h)["temporary_controls"][0]["ended_by_verification_at"] == verified.isoformat() + "Z"
    assert work.period_indicators(db, [h.id], verified)["pending_controls"] == {h.id}
    assert not work.period_indicators(db, [h.id], utcnow())["pending_controls"]
    assert not work.queues(db, owner)["groups"]["waiting"]
    assert not escalate.run(db, now=previous.expires_at + timedelta(minutes=1))
    with pytest.raises(services.WorkflowConflict, match="earlier verified closure"):
        work.decide_control(db, h, supervisor, previous.id, "accepted", "Old decision")
    current = control(db, h, owner, utcnow())
    assert work.queues(db, owner)["groups"]["waiting"][0]["controls"] == [current]


def test_action_owner_and_completion_recorder_need_an_independent_verifier(client, db):
    from tests.test_api import h as api_user

    reporter = db.scalar(select(User).where(User.role == Role.REPORTER))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    independent = User(name="Independent training reviewer", role=Role.SUPERVISOR)
    db.add(independent)
    area = db.scalar(select(Area).order_by(Area.id))
    owner = area.owner
    previous = utcnow() - timedelta(hours=1)
    case = services.create_draft(db, reporter, area, "test.jpg", None, at=previous)
    services.confirm(db, case, reporter, services.Confirmation(area.report_codes[0], 2, likelihood=1), at=previous)
    item = work.add_action(db, case, owner, "Training repair", reporter.id, previous + timedelta(days=2), at=previous)
    work.complete_action(db, case, supervisor, item.id, "Training work order", at=previous)
    services.close(db, case, owner, "Submit repair for verification", at=previous, **CLOSE)
    db.commit()
    path = f"/hazards/{case.id}"
    for person in (reporter, supervisor):
        note = {"note": "Attempt to approve same repair", "workflow_revision": case.workflow_revision}
        assert client.post("/api" + path + "/verify", headers=api_user(person.id), json=note).status_code == 403
        login(client, person.id)
        assert client.post(path + "/verify", data=note, follow_redirects=False).status_code == 403
        page = client.get(path).text
        assert 'id="verify-form"' not in page and f'action="{path}/reject"' in page
        assert f'action="{path}/verify"' not in client.get("/queue").text
        assert f'action="{path}/verify"' not in client.get("/hazards").text
        assert case.id not in {h.id for h in services.role_home(db, person)["to_verify"]}
    # Rejection does not erase the contributors. The independent reviewer remains eligible.
    services.reject(db, case, reporter, "Recheck evidence")
    services.close(db, case, owner, "Resubmitted evidence", **CLOSE)
    assert not services.verifiable_case_ids(db, reporter, (case,))
    services.verify(db, case, independent, "Inspected the completed work independently")
    assert case.verified_by_id == independent.id
    # A later verified repair cycle has its own contributors.
    services.reopen(db, case, reporter, "Another observation after sign-off")
    services.close(db, case, owner, "New repair cycle", **CLOSE)
    assert case.id in services.verifiable_case_ids(db, reporter, (case,))
    services.verify(db, case, reporter, "Independent check of the new repair cycle")
    assert case.verified_by_id == reporter.id
