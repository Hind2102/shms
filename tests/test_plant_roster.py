"""Synthetic staff profiles, preserved historical identity, and new owner tasks."""

import pytest
from sqlalchemy import func, select

from shms import services
from shms.models import Area, Hazard, HazardEvent, Notification, Role, User
from shms.review_mode import PERSONAS
from shms.roster import STAFF, ZONE_OWNER
from shms.seed import seed
from tests.conftest import OPEN_RESPONSE
from tests.test_api import create, h
from tests.test_observation_submission import JSON, draft, observation, submission


def test_all_six_plants_have_distinct_staff_and_locally_authored_seed_cases(db):
    users = list(db.scalars(select(User)))
    owners = [u for u in users if u.role == Role.AREA_OWNER]
    reporters = [u for u in users if u.role == Role.REPORTER]
    assert len(owners) == len(reporters) == 6
    assert {u.principal_plant for u in owners} == {u.principal_plant for u in reporters}
    assert len({u.employee_id for u in users}) == len(users) == len(PERSONAS)
    areas = {a.code: a for a in db.scalars(select(Area))}
    assert set(areas) == set(ZONE_OWNER) and {a.owner for a in areas.values()} == set(owners)
    for code, name in {
        "BXH": "Khalid",
        "LIM": "Mariam",
        "PWR": "Omar",
        "TNK": "Omar",
        "CAL": "Tariq",
        "WKS": "Noura",
        "LAB": "Layla",
    }.items():
        assert areas[code].owner.name == name
    assert [u.name for u in users if u.role == Role.SUPERVISOR] == ["Sara"]
    assert [u.name for u in users if u.role == Role.MANAGER] == ["Yusuf"]
    hazards = list(db.scalars(select(Hazard)))
    assert all(h.reporter.principal_plant == h.area.owner.principal_plant for h in hazards)
    assert {h.reporter.name for h in hazards} == {"Ahmad", "Fatima", "Ravi", "Nadia", "Bilal", "Hessa"}


def test_field_report_targets_actual_area_and_notifies_its_owner_even_for_low_risk(client, db):
    reporter = db.scalar(select(User).where(User.username == "ahmed"))
    area = db.scalar(select(Area).where(Area.code == "LAB"))
    assert reporter.principal_plant != area.owner.principal_plant
    case_id = create(client, area=area.code, uid=reporter.id).json()["id"]
    response = client.post(
        f"/api/hazards/{case_id}/confirm",
        headers=h(reporter.id),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 1, "likelihood": 1},
    )
    assert response.status_code == 200, response.text
    assert response.json()["assignee_id"] == response.json()["action_owner_id"] == area.owner_id
    notices = db.scalars(select(Notification).where(Notification.hazard_id == case_id)).all()
    assert len(notices) == 1 and notices[0].user_id == area.owner_id
    assert "permanent corrective action" in notices[0].message
    hazard = db.get(Hazard, case_id)
    assert hazard in services.role_home(db, area.owner)["my_work"]
    hydrate_owner = db.scalar(select(User).where(User.username == "omar"))
    assert hazard not in services.role_home(db, hydrate_owner)["my_work"]


def test_photo_batch_creates_one_owner_task_per_unresolved_observation_even_after_retry(client, db):
    path = draft(client, db)
    original = db.get(Hazard, int(path.split("/")[2]))
    form = submission(
        original.workflow_revision,
        observation("liquid_leak", "Puddle beside pump", 1, "unidentified_liquid"),
        observation("access_housekeeping", "Blocked access", 1, "walkway_obstruction"),
    )
    result = client.post(path + "/confirm", data=form, headers=JSON)
    assert result.status_code == 200, result.text
    ids = result.json()["case_ids"]
    assert client.post(path + "/confirm", data=form, headers=JSON).json()["case_ids"] == ids
    tasks = db.scalars(select(Notification).where(Notification.hazard_id.in_(ids))).all()
    assert len(tasks) == 2 and {n.hazard_id for n in tasks} == set(ids)
    assert {n.user_id for n in tasks} == {original.area.owner_id}
    db.expire_all()
    assert all(db.get(Hazard, i).action_owner_id == original.area.owner_id for i in ids)


def test_demonstration_roster_upgrade_retains_old_work_and_custom_accounts(empty_db):
    from shms.seed import _LEGACY_NAMES

    db = empty_db
    # A pre-existing deployment with unrelated users is never identified by numeric IDs.
    seed(db)
    assert not db.scalar(select(User.id).where(User.employee_id.is_not(None)))
    old_users = {
        key: User(username=key, name=name, role=STAFF[key].role, email=f"{key}@shms.example")
        for key, name in _LEGACY_NAMES.items()
    }
    db.add_all(old_users.values())
    db.flush()
    lab = Area(code="LAB", name="Laboratory", owner=old_users["noura"])
    db.add(lab)
    db.flush()
    old = services.create_draft(db, old_users["ahmed"], lab, None, None)
    services.confirm(
        db, old, old_users["ahmed"], services.Confirmation(category_code="floor_liquid", consequence=1, likelihood=1)
    )
    original_events = [(e.id, e.actor_id, e.note) for e in old.events]
    db.commit()
    seed(db)
    db.expire_all()
    assert lab.owner.username == "layla" and lab.owner.password_hash is None
    assert old.assignee_id == old_users["noura"].id and old.reporter_id == old_users["ahmed"].id
    assert [(e.id, e.actor_id, e.note) for e in old.events] == original_events
    assert old in services.role_home(db, lab.owner)["my_work"]
    assert old in services.role_home(db, old_users["noura"])["my_work"]
    counts = [db.scalar(select(func.count(m.id))) for m in (User, Hazard, HazardEvent, Notification)]
    seed(db)
    assert counts == [db.scalar(select(func.count(m.id))) for m in (User, Hazard, HazardEvent, Notification)]


def test_delegated_plan_and_individual_repairs_keep_the_owner_informed_through_reopening(empty_db):
    from datetime import timedelta

    from shms import work_controls
    from shms.models import utcnow
    from tests.conftest import CLOSE

    db = empty_db
    start = utcnow()
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    owner = area.owner
    delegate = db.scalar(select(User).where(User.role == Role.REPORTER))
    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    mechanic = User(name="Mechanic", role=Role.REPORTER)
    db.add(mechanic)
    db.flush()
    case = services.create_draft(db, delegate, area, None, None, at=start)
    services.confirm(
        db,
        case,
        delegate,
        services.Confirmation(category_code="floor_liquid", consequence=2, likelihood=1, **OPEN_RESPONSE),
        field_submission=True,
        at=start,
    )
    services.plan_action(db, case, supervisor, "Coordinate the repair", delegate.id, at=start)
    item = work_controls.add_action(
        db, case, supervisor, "Replace the damaged valve", mechanic.id, start + timedelta(days=2), at=start
    )
    db.commit()

    def notices(fragment):
        return set(
            db.scalars(
                select(Notification.user_id).where(
                    Notification.hazard_id == case.id, Notification.message.contains(fragment)
                )
            )
        )

    assert notices(f"corrective action assigned to {delegate.name}") == {owner.id, delegate.id}
    assert notices(f"assigned to {mechanic.name}") == {owner.id, mechanic.id}
    for person in (owner, delegate, mechanic):
        assert case in services.role_home(db, person)["assigned_work"]
        rows = work_controls.queues(db, person)["rows"]
        row = next(r for r in rows if r["h"].id == case.id)
        assert row["h"].action_owner_id == delegate.id and [a.owner for a in row["actions"]] == [mechanic]

    services.close(db, case, owner, "Valve replaced; mechanic to record inspection", **CLOSE)
    # The owner retains the pending case until the separately assigned work is finished.
    assert case not in services.role_home(db, supervisor)["to_verify"]
    with pytest.raises(services.WorkflowError, match="outstanding"):
        services.verify(db, case, supervisor, "Checked replacement")
    assert case in services.role_home(db, owner)["my_work"]
    assert case in services.role_home(db, mechanic)["assigned_work"]
    work_controls.update_action(db, case, mechanic, item.id, None)
    work_controls.complete_action(db, case, mechanic, item.id, "Inspected replacement valve")
    assert notices("Completion evidence recorded") == {owner.id}
    assert case in services.role_home(db, supervisor)["to_verify"]
    services.reject(db, case, supervisor, "Supply the leak inspection result")
    assert notices("returned after verification review") == {owner.id, delegate.id}
    assert case.action_owner_id == delegate.id and item.completed_by_id == mechanic.id
    services.close(db, case, owner, "Leak inspection recorded", **CLOSE)
    services.verify(db, case, supervisor, "Reviewed the leak inspection")
    assert case not in services.role_home(db, owner)["my_work"]
    # A later accountability change leaves the earlier assignment and completed work intact.
    new_owner = db.scalar(select(User).where(User.role == Role.AREA_OWNER, User.id != owner.id))
    area.owner = new_owner
    db.commit()
    services.reopen(db, case, supervisor, "Leak observed again")
    assert notices("reopened") == {owner.id, delegate.id, new_owner.id}
    assert (case.assignee_id, case.action_owner_id, item.owner_id) == (owner.id, delegate.id, mechanic.id)
    assert case in services.role_home(db, new_owner)["my_work"]
    assert case not in services.role_home(db, mechanic)["assigned_work"]


@pytest.mark.parametrize("changed", ["name", "email", "principal_plant", "area_owner", "partial"])
def test_custom_review_databases_start_without_adding_scenarios(db, changed):
    from shms.review_seed import seed_review_history

    reporter = db.scalar(select(User).where(User.username == "ahmed"))
    if changed == "area_owner":
        area = db.scalar(select(Area).where(Area.code == "WTR"))
        area.owner_id = db.scalar(select(User.id).where(User.username == "khalid"))
    elif changed == "partial":
        reporter.username = "custom-login"
    else:
        setattr(reporter, changed, "Custom assignment")
    db.commit()
    before = [(m, db.scalar(select(func.count(m.id)))) for m in (User, Hazard, HazardEvent, Notification)]
    seed(db)
    seed_review_history(db)
    assert [(m, db.scalar(select(func.count(m.id)))) for m, _ in before] == before
    if changed != "area_owner" and changed != "partial":
        assert getattr(reporter, changed) == "Custom assignment"


def test_pending_repair_page_explains_why_it_cannot_yet_be_verified(client, db):
    from datetime import timedelta

    from shms import work_controls
    from shms.models import utcnow
    from tests.conftest import CLOSE, login

    area = db.scalar(select(Area).where(Area.code == "CAL"))
    reporter = db.scalar(select(User).where(User.username == "nadia"))
    supervisor = db.scalar(select(User).where(User.username == "sara"))
    case = services.create_draft(db, reporter, area, None, None)
    services.confirm(
        db, case, reporter, services.Confirmation(category_code="floor_liquid", consequence=2, likelihood=1)
    )
    work_controls.add_action(db, case, area.owner, "Inspect the repair", area.owner_id, utcnow() + timedelta(days=1))
    services.close(db, case, area.owner, "Repaired the valve, inspection pending", **CLOSE)
    db.commit()
    login(client, supervisor.id)
    page = client.get(f"/hazards/{case.id}")
    assert page.status_code == 200 and "Complete the outstanding permanent work" in page.text
    assert 'id="verify-form"' not in page.text and "because you owned" not in page.text
