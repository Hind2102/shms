"""Synthetic cases for occurrence adjudication, chronology, investigation safeguards and concurrency."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from shms import db as dbmod
from shms import recurrence as r
from shms import services
from shms.models import Area, Hazard, HazardEvent, Notification, Role, Status, User
from shms.recurrence_models import Investigation, OccurrenceLink

START = datetime(2026, 1, 1, 9)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def case(db, day, *, asset="DIG-1", category="floor_liquid", area_id=1, status=Status.OPEN, source=None):
    h = Hazard(
        area_id=area_id,
        equipment_id=asset,
        reporter_id=1,
        category_code=category,
        confirmed_at=START + DAY * day,
        created_at=START + DAY * day,
        status=status,
        consequence=3,
        likelihood=2,
        risk_level="Moderate",
        risk_score=6,
        description="Synthetic shift observation",
        source_case_id=source,
    )
    db.add(h)
    db.flush()
    return h


def review(db, a, b, decision="repeat", *, day=25, reason="Separate inspection with a documented dry interval."):
    return r.review_link(db, a, b, db.get(User, 4), decision, reason, at=START + day * DAY)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def verify(db, h, day):
    close_time = START + day * DAY
    services.close(
        db,
        h,
        db.get(User, 2),
        "Site-authorized synthetic repair",
        at=close_time,
        control_type="engineering",
        residual_consequence=3,
        residual_likelihood=1,
        cause_note="Synthetic inspection",
        source_action="Repair work order",
        closure_evidence_note="Inspection record and dry floor",
    )
    services.verify(db, h, db.get(User, 4), "Independent synthetic check", at=close_time + HOUR)


def test_candidates_prefer_equipment_skip_other_assets_and_drafts_and_keep_verified(empty_db):
    db = empty_db
    anchor, known, unknown, different, wrong_type, draft, wrong_area = (
        case(db, 8),
        case(db, 0),
        case(db, 7, asset=None),
        case(db, 7, asset="DIG-2"),
        case(db, 7, category="open_panel"),
        case(db, 7, status=Status.DRAFT),
        case(db, 7, area_id=2, asset=None),
    )
    verify(db, known, 1)
    matches = r.candidates(db, anchor)
    assert [(h.id, basis) for h, basis, _ in matches] == [(known.id, "equipment"), (unknown.id, "area_fallback")]
    assert {other.id for other, _, _ in r.candidates(db, unknown)} == {anchor.id, known.id, different.id}
    for h in [different, wrong_type, draft, wrong_area]:
        with pytest.raises(r.ReviewError):
            review(db, anchor, h)
    assert not r.case_evidence(db, draft)["occurrence_case_ids"]


def test_permissions_reason_rejection_cross_asset_bridge_and_contradiction(empty_db):
    db = empty_db
    a, b, c, d, e = (case(db, 0), case(db, 1), case(db, 2, asset=None), case(db, 3, asset="DIG-2"), case(db, 4))
    for actor_id in (1, 3):
        with pytest.raises(PermissionError):
            r.review_link(db, a, b, db.get(User, actor_id), "repeat", "Reason")
    with pytest.raises(r.ReviewError):
        review(db, a, b, reason=" ")
    r.review_link(db, a, b, db.get(User, 2), "rejected", "Reviewed inspections concern unrelated sources.")
    review(db, a, c)
    with pytest.raises(r.ReviewConflict, match="different registered"):
        review(db, c, d)
    with pytest.raises(r.ReviewConflict, match="unrelated"):
        review(db, c, b)
    review(db, a, e, "same")
    with pytest.raises(r.ReviewConflict, match="distinct occurrence"):
        review(db, e, c, "same")
    assert count(db, Investigation) == 0


def test_shared_intake_and_transitive_duplicates_do_not_inflate_counts(empty_db):
    db = empty_db
    a = case(db, 0)
    same_source = case(db, 0, source=a.id)
    with pytest.raises(r.ReviewConflict):
        review(db, a, same_source)
    b, c, d, e = case(db, 1), case(db, 2), case(db, 3), case(db, 4)
    review(db, a, b, "same")
    review(db, b, c, "same")
    review(db, c, d)
    assert count(db, Investigation) == 0
    link = review(db, d, e)
    again = review(db, e, d)
    assert again.id == link.id
    with pytest.raises(r.ReviewConflict):
        review(db, d, e, decision="same")
    inv = db.scalar(select(Investigation))
    assert inv.owner_id == 2 and inv.created_by_id == 4
    assert inv.trigger_snapshot["rule"]["distinct_occurrences"] == 3
    assert inv.trigger_snapshot["qualifying_windows"] == [[a.id, d.id, e.id]]
    assert inv.trigger_snapshot["confirmed_links"][-1]["id"] == link.id
    assert [row.user_id for row in db.scalars(select(Notification).order_by(Notification.user_id))] == [2, 4]
    assert r.case_evidence(db, a)["distinct_occurrences"] == [[a.id, same_source.id, b.id, c.id], [d.id], [e.id]]
    assert r.confirmed_groups(db, [a, b, c, d, e], START + 25 * DAY) == []
    assert r.confirmed_groups(db, [a, c, e], START + 26 * DAY) == [[[a.id, c.id], [e.id]]]


def test_window_uses_observation_time_and_is_configurable(empty_db, tmp_path, monkeypatch):
    db = empty_db
    cfg = tmp_path / "rule.json"
    cfg.write_text(
        '{"distinct_occurrences":2,"window_days":7,"investigation_due_days":4,"return_after_verification":false}'
    )
    monkeypatch.setattr(r, "CONFIG", cfg)
    a, b, c = case(db, 1), case(db, 2), case(db, 3)
    a.observed_at = "2025-01-01T09:00:00+04:00"
    b.observed_at = "2025-03-01T09:00:00+04:00"
    c.observed_at = "2025-03-08T09:00:00"
    review(db, a, b)
    assert count(db, Investigation) == 0
    review(db, b, c)
    inv = db.scalar(select(Investigation))
    assert inv.trigger_snapshot["qualifying_windows"] == [[b.id, c.id]]
    assert inv.due_at - inv.created_at == 4 * DAY
    assert inv.trigger_snapshot["occurrences"][-1]["at"] == "2025-03-08T05:00:00"


def test_return_must_follow_independent_closure_including_reopened_history(empty_db):
    db = empty_db
    a, b = case(db, 0), case(db, 2)
    verify(db, a, 5)  # The second observation predates verification.
    services.reopen(db, a, db.get(User, 4), "Check new evidence", at=START + 7 * DAY)
    assert not a.verified_at
    review(db, a, b)
    assert count(db, Investigation) == 0
    c = case(db, 70)
    review(db, b, c, day=71)
    inv = db.scalar(select(Investigation))
    assert inv.trigger_snapshot["reasons"] == ["return_after_independent_verification"]
    assert inv.trigger_snapshot["returns_after_closure"] == [
        {
            "verified_case_id": a.id,
            "verified_at": (START + 5 * DAY + HOUR).isoformat(),
            "verifier_id": 4,
            "return_case_id": c.id,
        }
    ]


def test_self_verified_or_unverified_legacy_closure_never_triggers_a_return(empty_db):
    db = empty_db
    a, b = case(db, 0), case(db, 65)
    a.status = Status.CLOSED
    a.closure_action = "Historical closure"
    a.closed_by_id = a.verified_by_id = 2
    a.verified_at = START + DAY
    db.add(HazardEvent(hazard_id=a.id, actor_id=2, kind="verified", at=a.verified_at, note="No independent sign-off"))
    db.flush()
    review(db, a, b, day=66)
    assert count(db, Investigation) == 0


def test_investigation_changes_require_evidence_and_revision_keep_as_of_history(empty_db):
    db = empty_db
    a, b, c = (case(db, day) for day in (0, 1, 2))
    review(db, a, b)
    review(db, b, c)
    inv = db.scalar(select(Investigation))
    owner = db.get(User, 2)

    def record(status, facts, day, revision=None, actor=None):
        return r.update_investigation(
            db,
            inv,
            actor or owner,
            revision=inv.revision if revision is None else revision,
            status=status,
            owner_id=owner.id,
            due_at=inv.due_at,
            findings=facts,
            at=START + day * DAY,
        )

    with pytest.raises(PermissionError):
        record("open", {}, 26, actor=db.get(User, 1))
    with pytest.raises(r.ReviewError, match="supporting"):
        record("open", {"established_cause": "Attribution without inspection"}, 26)
    facts = {
        "suspected_cause": "Flange",
        "established_cause": "Failed gasket",
        "evidence": "Inspection A",
        "corrective_action": "Site-authorized repair",
        "preventive_action": "Planned inspection",
        "effectiveness_plan": "Next shift",
    }
    record("monitoring", facts, 26)
    with pytest.raises(r.ReviewConflict):
        record("closed", facts, 27, revision=1)
    with pytest.raises(r.ReviewError, match="observed effectiveness"):
        record("closed", facts, 27)
    assert r.effectiveness_at(db, [a.id, c.id], START + 26 * DAY) == set()
    assert r.effectiveness_at(db, [a.id, c.id], START + 27 * DAY) == {a.id, c.id}
    record("closed", dict(facts, effectiveness="Independent shift check found no fresh liquid"), 28)
    assert r.effectiveness_at(db, [a.id, c.id], START + 27 * DAY) == {a.id, c.id}
    assert r.effectiveness_at(db, [a.id, c.id], START + 29 * DAY) == set()
    history = r.case_evidence(db, b)["investigations"][0]["history"]
    assert [rev["record"]["status"] for rev in history] == ["open", "monitoring", "closed"]
    d = case(db, 3)
    review(db, c, d, day=30)
    assert count(db, Investigation) == 1  # Another old event does not reopen the completed investigation.
    e = case(db, 29)
    review(db, d, e, day=30)
    assert count(db, Investigation) == 2


def test_independently_open_groups_join_with_one_active_investigation_and_historical_snapshots(empty_db):
    db = empty_db
    cases = [case(db, i) for i in range(6)]
    for a, b in ((0, 1), (1, 2), (3, 4), (4, 5)):
        review(db, cases[a], cases[b])
    assert count(db, Investigation) == 2
    assert count(db, Notification) == 4
    review(db, cases[2], cases[3])
    merged, retained = db.scalars(select(Investigation).order_by(Investigation.id.desc())).all()
    assert merged.status == "merged" and merged.merged_into_id == retained.id and retained.status == "open"
    assert len(merged.trigger_snapshot["group_case_ids"]) == 3
    assert count(db, Notification) == 4


def test_concurrent_different_pair_decisions_create_one_group_investigation(settings, tmp_path):
    engine = dbmod.init_engine(f"sqlite:///{tmp_path / 'concurrent.db'}")
    dbmod.create_all()
    with Session(engine) as db:
        db.add_all(
            [
                User(name=str(i), role=role)
                for i, role in enumerate((Role.REPORTER, Role.AREA_OWNER, Role.AREA_OWNER, Role.SUPERVISOR))
            ]
        )
        db.flush()
        db.add(Area(code="DIG", name="Digestion", owner_id=2))
        db.flush()
        a, b, c, d = (case(db, i) for i in range(4))
        review(db, a, b)
        db.commit()
        pairs = [(b.id, c.id), (a.id, d.id)]
    start = Barrier(2)

    def decide(pair):
        with Session(engine) as db:
            left, right = (db.get(Hazard, i) for i in pair)
            start.wait(timeout=5)
            review(db, left, right)
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(decide, pairs))
    with Session(engine) as db:
        assert count(db, Investigation) == 1
        assert count(db, OccurrenceLink) == 3
        assert count(db, Notification) == 2


def test_browser_permissions_csrf_reason_and_persisted_decision(client, db):
    from fastapi.testclient import TestClient

    from tests.conftest import login

    area = db.scalar(select(Area).where(Area.code == "HYD"))
    a, b, c = (case(db, i, area_id=area.id, asset="HYD-PU210") for i in range(3))
    db.commit()
    url = f"/hazards/{c.id}/recurrence"
    assert "login" in str(client.get(url).url)
    login(client, 1)
    view = client.get(url)
    assert view.status_code == 200 and "Candidate reports" in view.text
    assert "Record decision</button>" not in view.text
    payload = {"decision": "repeat", "reason": "Synthetic shift comparison"}
    assert client.post(f"{url}/{a.id}", data=payload).status_code == 403
    login(client, 8)
    plain = TestClient(client.app)
    plain.cookies.update(client.cookies)
    assert plain.post(f"{url}/{a.id}", data=payload).status_code == 403
    assert client.post(f"{url}/{a.id}", data={**payload, "reason": " "}).status_code == 422
    first = client.post(f"{url}/{a.id}", data=payload)
    assert first.status_code == 200 and payload["reason"] in first.text
    next_case = client.post(f"{url}/{b.id}", data=payload)
    assert next_case.status_code == 200
    inv = db.scalar(select(Investigation).where(Investigation.hazard_id == c.id))
    assert f"/investigations/{inv.id}" in next_case.text
    assert "Investigation history" in client.get(f"/investigations/{inv.id}").text
    assert "Independent closure history" in client.get("/equipment/HYD-PU210/recurrence").text
    login(client, 9)
    manager = client.get(f"/investigations/{inv.id}")
    assert manager.status_code == 200 and "Save investigation</button>" not in manager.text
    assert (
        client.post(
            f"/investigations/{inv.id}",
            data=dict(revision=inv.revision, status="open", owner_id=area.owner_id, due_at=inv.due_at.isoformat()),
        ).status_code
        == 403
    )


def test_prior_period_returns_use_first_receipt_reviewed_chronology_and_selected_scope(empty_db):
    db = empty_db
    old, new, duplicate_old, unrelated, backdated = (case(db, d) for d in (0, 30, 31, 32, 33))
    backdated.observed_at = (START - DAY).isoformat() + "+00:00"
    review(db, old, new, day=34)
    review(db, duplicate_old, old, "same", day=34)
    review(db, new, backdated, day=36)
    cohort = [new, duplicate_old, unrelated, backdated]
    assert r.prior_period_returns(db, cohort, START + 30 * DAY, START + 34 * DAY) == set()
    assert r.prior_period_returns(db, cohort, START + 30 * DAY, START + 38 * DAY) == {new.id}
    assert r.prior_period_returns(db, [duplicate_old, unrelated], START + 30 * DAY, START + 38 * DAY) == set()
