"""Competing reviewers act on the case revision they inspected."""

import re

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from shms import db as dbmod
from shms import services
from shms.models import Area, Hazard, Role, Status, User
from tests.conftest import CLOSE, login
from tests.test_api import OWNER_DIG, REPORTER, SUPERVISOR, h
from tests.test_web_workflow import _pending
from tests.test_workflow import report


@pytest.fixture()
def pending_case(tmp_path, settings):
    """Separate physical connections to a disposable SQLite file."""
    dbmod.init_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    dbmod.create_all()
    with dbmod.new_session() as s:
        reporter = User(name="Reporter", role=Role.REPORTER)
        owner = User(name="Owner", role=Role.AREA_OWNER)
        reviewer = User(name="Reviewer", role=Role.SUPERVISOR)
        s.add_all([reporter, owner, reviewer])
        s.flush()
        s.add(Area(code="DIG", name="Test area", owner_id=owner.id))
        case = report(s)
        services.close(s, case, owner, "Replaced the guard", **CLOSE)
        s.commit()
        return case.id, reporter.id, reviewer.id


@pytest.mark.parametrize("winner", ["verify", "reject"])
def test_only_first_decision_commits_its_fields_and_a_contiguous_event(pending_case, winner):
    case_id, reporter_id, supervisor_id = pending_case
    with dbmod.new_session() as a, dbmod.new_session() as b:
        first, second = a.get(Hazard, case_id), b.get(Hazard, case_id)
        reporter, supervisor = a.get(User, reporter_id), b.get(User, supervisor_id)
        revision = second.workflow_revision
        decide, competing = (
            (services.verify, services.reject) if winner == "verify" else (services.reject, services.verify)
        )
        decide(a, first, reporter, "Inspected this closure")
        a.commit()
        with pytest.raises(services.WorkflowConflict):
            competing(b, second, supervisor, "Competing inspection")
        b.rollback()

    with dbmod.new_session() as s:
        case = s.get(Hazard, case_id)
        assert case.workflow_revision == revision + 1
        moves = [e for e in case.events if e.to_status]
        assert [e.kind for e in moves] == ["assigned", "closed", "verified" if winner == "verify" else "rejected"]
        assert all(a.to_status == b.from_status for a, b in zip(moves, moves[1:], strict=False))
        assert moves[-1].actor_id == reporter_id
        assert case.status.value == moves[-1].to_status
        if winner == "verify":
            assert case.verified_by_id == reporter_id and case.verified_at == moves[-1].at
            assert case.closure_action == "Replaced the guard" and case.closed_by_id != reporter_id
        else:
            assert case.verified_by_id is case.verified_at is case.closed_at is case.closed_by_id is None


def test_failure_to_append_decision_rolls_back_verification_and_revision(pending_case):
    case_id, _, supervisor_id = pending_case
    with dbmod.new_session() as s:
        case = s.get(Hazard, case_id)
        revision = case.workflow_revision
        s.execute(
            text("""
            CREATE TRIGGER reject_test_event BEFORE INSERT ON hazard_events WHEN NEW.kind='verified'
            BEGIN SELECT RAISE(ABORT, 'simulated event failure'); END
        """)
        )
        with pytest.raises(IntegrityError, match="simulated event failure"):
            services.verify(s, case, s.get(User, supervisor_id), "Site check")
        s.rollback()
        assert case.workflow_revision == revision and case.status == Status.PENDING_VERIFICATION
        assert case.verified_at is case.verified_by_id is None
        assert all(e.kind != "verified" for e in case.events)


@pytest.mark.parametrize("interface", ["html", "api"])
def test_old_review_cannot_decide_a_later_closure_even_without_the_token(client, interface):
    case_id = _pending(client)
    path = f"/api/hazards/{case_id}"
    page = f"/hazards/{case_id}"
    login(client, SUPERVISOR)
    first = client.get(path, headers=h(SUPERVISOR)).json()
    revision = first["workflow_revision"]
    token_field = rf'name="workflow_revision" value="{revision}"'
    assert len(re.findall(token_field, client.get(page).text)) == 2
    queue = client.get("/queue").text
    assert re.search(rf'action="{page}/verify"[^<]+.*?{token_field}', queue, re.S)

    rejected = client.post(
        path + "/reject", headers=h(REPORTER), json={"reason": "More evidence", "workflow_revision": revision}
    )
    assert rejected.status_code == 200
    later = client.post(
        path + "/close",
        headers=h(OWNER_DIG),
        json={
            "action": "Second repair",
            **CLOSE,
            "workflow_revision": rejected.json()["workflow_revision"],
        },
    )
    assert later.status_code == 200
    before = later.json()
    for version in ({"workflow_revision": revision}, {}):
        fields = {"note": "Checked the first repair", **version}
        if interface == "html":
            stale = client.post(page + "/verify", data=fields, follow_redirects=False)
        else:
            stale = client.post(path + "/verify", headers=h(SUPERVISOR), json=fields)
        assert stale.status_code == 409 and "Reload" in stale.text
        assert client.get(path, headers=h(SUPERVISOR)).json() == before

    fresh = client.post(
        page + "/verify", data={"note": "Checked the second repair", "workflow_revision": before["workflow_revision"]}
    )
    assert fresh.status_code == 200
    saved = client.get(path, headers=h(SUPERVISOR)).json()
    assert saved["verified_by_id"] == SUPERVISOR and saved["workflow_revision"] == before["workflow_revision"] + 1
    assert [e["kind"] for e in saved["events"] if e["to_status"]] == [
        "assigned",
        "closed",
        "rejected",
        "closed",
        "verified",
    ]


def test_unversioned_competing_rejection_receives_conflict(client):
    path = f"/api/hazards/{_pending(client)}"
    first = client.post(path + "/verify", headers=h(REPORTER), json={"note": "Checked the guard"})
    assert first.status_code == 200
    second = client.post(path + "/reject", headers=h(SUPERVISOR), json={"reason": "Reviewed an old closure"})
    assert second.status_code == 409
    assert client.get(path, headers=h(REPORTER)).json() == first.json()
