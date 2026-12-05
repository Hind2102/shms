"""Black-box browser contracts. All images, descriptions and people here are synthetic."""

import json

from sqlalchemy import select

from shms import auth
from shms.models import Area, Hazard, Status
from tests.conftest import jpeg_bytes, login
from tests.test_api import REPORTER

TEXT = "A puddle beside the pump and an exposed moving shaft."
JSON = {"Accept": "application/json"}


def draft(client, db):
    login(client, REPORTER)
    response = client.post(
        "/report",
        headers=JSON,
        data={
            "area_id": db.scalar(select(Area.id).where(Area.code == "DIG")),
            "time_unknown": "true",
            "idem_key": "test-multiple-observations",
        },
        files={"photo": ("fixture.jpg", jpeg_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200
    return response.json()["case_url"].removesuffix("/confirm") + "/observations"


def observation(category, title, consequence, subtype=None, tags=None):
    return {
        "group": "condition",
        "category": category,
        "title": title,
        "subtype": subtype,
        "tags": tags or [],
        "sources": [],
        "fields": {
            "consequence": consequence,
            "likelihood": 2,
            "assessment_note": "A person could contact the observed condition.",
            "action_path": "none",
            "no_safe_action_reason": "The area was inaccessible.",
        },
    }


def submission(revision, *cases, decisions=()):
    return {
        "workflow_revision": revision,
        "description": TEXT,
        "observations": json.dumps(cases),
        "decisions": json.dumps(decisions),
    }


def test_atomic_cases_and_receipt(client, db):
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    fields = submission(
        root.workflow_revision,
        observation("liquid_leak", "Puddle", 2, "unidentified_liquid", ["access_housekeeping"]),
        observation("restricted_entry", "Entry across the barrier", 4),
    )
    cases = json.loads(fields["observations"])
    cases[1]["group"] = "act"
    fields["observations"] = json.dumps(cases)
    invalid = json.loads(fields["observations"])
    invalid[1]["fields"]["likelihood"] = ""
    failed = client.post(path + "/confirm", data={**fields, "observations": json.dumps(invalid)}, headers=JSON)
    assert failed.status_code == 422
    db.refresh(root)
    assert root.status == Status.DRAFT
    assert not list(db.scalars(select(Hazard).where(Hazard.source_case_id == root.id)))
    res = client.post(path + "/confirm", data=fields, headers=JSON)
    assert res.status_code == 200, res.text
    case_ids = res.json()["case_ids"]
    assert len(case_ids) == len(set(case_ids)) == 2 and case_ids[0] == root.id
    db.expire_all()
    second = db.get(Hazard, case_ids[1])
    assert second.source_case_id == root.id and second.photo_path == root.photo_path
    assert (second.consequence, root.consequence) == (4, 2)
    assert root.classification.tags == ["access_housekeeping"]
    assert second.classification.group_code == "act"
    assert client.post(path + "/confirm", data=fields, headers=JSON).json()["case_ids"] == case_ids
    assert client.post(path + "/confirm", data={**fields, "description": "Changed."}, headers=JSON).status_code == 409


def test_suggestions_are_private_and_csrf_protected(client, db):
    path = draft(client, db)
    assert client.get(path).status_code == 200
    response = client.post(path + "/suggest", json={"description": TEXT})
    assert response.status_code == 403
    from tests.test_api import SUPERVISOR

    login(client, SUPERVISOR)
    assert client.get(path).status_code in (403, 404)


def test_model_decisions_binding_and_audit(client, db, monkeypatch):
    from shms import description_model

    path = draft(client, db)
    headers = {**JSON, "X-CSRF-Token": client.cookies.get(auth.CSRF_COOKIE)}
    suggestion = {
        "title": "Puddle",
        "group": "condition",
        "category": "liquid_leak",
        "subtype": "unidentified_liquid",
        "tags": [],
        "quote": "puddle beside the pump",
    }
    monkeypatch.setattr(
        description_model, "classify", lambda text: {"status": "suggestions", "observations": [suggestion]}
    )
    res = client.post(path + "/suggest", json={"description": TEXT}, headers=headers)
    assert res.status_code == 200, res.text
    rid = res.json()["run_id"]
    history = client.get(path).json()["history"]
    assert history[0]["observations"] == [suggestion] and history[0]["description"] == TEXT
    root = db.get(Hazard, int(path.split("/")[2]))
    item = observation("liquid_leak", "Puddle", 2, "unidentified_liquid")
    item["sources"] = [{"run_id": rid, "index": 0}]
    dec = {"run_id": rid, "index": 0, "decision": "confirmed"}
    fields = submission(root.workflow_revision, item, decisions=[dec])
    assert (
        client.post(path + "/confirm", data={**fields, "description": TEXT + " More detail."}, headers=JSON).status_code
        == 422
    )
    assert client.post(path + "/confirm", data={**fields, "decisions": "[]"}, headers=JSON).status_code == 422
    assert client.post(path + "/confirm", data=fields, headers=JSON).status_code == 200
    assert "puddle beside the pump" in client.get(f"/hazards/{root.id}").text


def test_migration_does_not_relabel_existing_rows(tmp_path):
    import sqlite3

    from shms.db import migrate_to_head

    path = tmp_path / "historical.db"
    url = "sqlite:///" + str(path)
    migrate_to_head(url, "0020_work_controls")
    with sqlite3.connect(path) as raw:
        for sql in (
            "INSERT INTO users(id,name,role) VALUES(900,'Test','REPORTER')",
            "INSERT INTO areas(id,code,name,owner_id,required_ppe,ai_checks,x,y,w,h) VALUES(900,'TST','Test',900,'','',0,0,1,1)",
            "INSERT INTO hazards(id,area_id,reporter_id,status,created_at,description,ai_suggestions,closed_on_spot,category_code) VALUES(900,900,900,'OPEN','2026-12-05','','[]',0,'historical_unknown')",
        ):
            raw.execute(sql)
        before = raw.execute("SELECT * FROM hazards WHERE id=900").fetchone()
    migrate_to_head(url)
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT * FROM hazards WHERE id=900").fetchone() == before
        assert raw.execute("SELECT count(*) FROM case_classifications").fetchone() == (0,)
        assert not raw.execute("PRAGMA foreign_key_check").fetchall()


def test_manual_liquid_selection_is_not_a_photo_label(client, db):
    from shms.models import PhotoFeedback

    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    item = observation("liquid_leak", "Dripping into an enclosed basin", 2, "unidentified_liquid")
    response = client.post(path + "/confirm", data=submission(root.workflow_revision, item), headers=JSON)
    assert response.status_code == 200
    assert db.scalar(select(PhotoFeedback.id).where(PhotoFeedback.hazard_id == root.id)) is None
    db.refresh(root)
    assert root.ai_accepted is None


def test_impossible_photo_confirmation_is_rejected(client, db):
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    item = observation("liquid_leak", "Puddle", 2, "unidentified_liquid")
    item["photo_confirmation"] = "no_gloves"
    response = client.post(path + "/confirm", data=submission(root.workflow_revision, item), headers=JSON)
    assert response.status_code == 422
    assert "photo suggestion" in response.text.lower()
    db.refresh(root)
    assert root.status == Status.DRAFT


def test_mixed_receipt_survives_competing_requests(settings, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from shms import db as dbmod
    from shms.main import create_app
    from tests.conftest import BrowserClient

    app = create_app(database_url="sqlite:///" + str(tmp_path / "concurrent.db"))
    one, two = BrowserClient(app), BrowserClient(app)
    with dbmod.new_session() as session:
        path = draft(one, session)
        root = session.get(Hazard, int(path.split("/")[2]))
        data = submission(
            root.workflow_revision,
            observation("liquid_leak", "Puddle", 2, "unidentified_liquid"),
            observation("electrical", "Exposed cable conductors", 4),
        )
    login(two, REPORTER)
    barrier = Barrier(2)

    def send(client):
        barrier.wait(timeout=5)
        response = client.post(path + "/confirm", data=data, headers=JSON)
        return response.status_code, response.json()

    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(send, [one, two]))
    assert [status for status, body in results] == [200, 200]
    assert results[0][1]["case_ids"] == results[1][1]["case_ids"]
    ids = results[0][1]["case_ids"]
    with dbmod.new_session() as session:
        assert len(list(session.scalars(select(Hazard).where(Hazard.source_case_id == ids[0])))) == 1


def test_duplicate_splits_and_dismissals_require_explicit_decisions(client, db, monkeypatch):
    from shms import description_model

    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    proposals = [
        {
            "title": "Puddle",
            "group": "condition",
            "category": "liquid_leak",
            "subtype": "unidentified_liquid",
            "tags": [],
            "quote": "puddle beside the pump",
        },
        {
            "title": "Shaft",
            "group": "condition",
            "category": "moving_parts",
            "subtype": None,
            "tags": [],
            "quote": "exposed moving shaft",
        },
    ]
    monkeypatch.setattr(
        description_model, "classify", lambda text: {"status": "suggestions", "observations": proposals}
    )
    run = client.post(
        path + "/suggest",
        headers={**JSON, "X-CSRF-Token": client.cookies.get(auth.CSRF_COOKIE)},
        json={"description": TEXT},
    ).json()["run_id"]
    case = observation("liquid_leak", "Puddle in service aisle", 2, "unidentified_liquid", ["moving_parts"])
    case["sources"] = [{"run_id": run, "index": 0}, {"run_id": run, "index": 1}]
    decisions = [
        {"run_id": run, "index": 0, "decision": "confirmed"},
        {"run_id": run, "index": 1, "decision": "dismissed"},
    ]
    assert (
        client.post(
            path + "/confirm", headers=JSON, data=submission(root.workflow_revision, case, decisions=decisions)
        ).status_code
        == 422
    )
    decisions = [dict(d, decision="combined") for d in decisions]
    result = client.post(
        path + "/confirm", headers=JSON, data=submission(root.workflow_revision, case, decisions=decisions)
    )
    assert result.status_code == 200 and result.json()["case_ids"] == [root.id]
    db.refresh(root)
    assert len(root.classification.sources) == 2 and len(root.classification.tags) == 1


def test_sibling_case_does_not_imply_equipment_recurrence(client, db):
    from shms import equipment

    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    used = set(db.scalars(select(Hazard.equipment_id)))
    asset = next(
        asset for asset in equipment.all_equipment().values() if asset.area_code == "DIG" and asset.id not in used
    )
    first = observation("liquid_leak", "Liquid near the pump", 2, "unidentified_liquid")
    second = observation("electrical", "Damaged connector", 4)
    second["fields"] = {
        "consequence": 4,
        "likelihood": 2,
        "assessment_note": "Exposed connector available to touch.",
        "action_path": "corrected",
        "closure_action": "Qualified technician replaced the connector.",
        "control_type": "engineering",
        "residual_consequence": 1,
        "residual_likelihood": 1,
        "residual_assessment_note": "Inspection and function test complete.",
        "closure_evidence_note": "Signed inspection record.",
    }
    response = client.post(
        path + "/confirm",
        headers=JSON,
        data={**submission(root.workflow_revision, first, second), "equipment_id": asset.id},
    )
    assert response.status_code == 200, response.text
    ids = response.json()["case_ids"]
    db.expire_all()
    assert [db.get(Hazard, i).status for i in ids] == [Status.OPEN, Status.PENDING_VERIFICATION]
    assert db.get(Hazard, ids[1]).verified_by_id is None


def test_bad_completion_evidence_has_specific_json_error(client, db):
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    case = observation("electrical", "Damaged connector", 4)
    case["fields"].update(action_path="corrected", closure_action="Changed part.")
    case["evidence_field"] = "after_1"
    result = client.post(
        path + "/confirm",
        headers=JSON,
        data=submission(root.workflow_revision, case),
        files={"after_1": ("unreadable.jpg", b"invalid fixture", "image/jpeg")},
    )
    assert result.status_code == 422
    assert result.headers["content-type"].startswith("application/json")
    assert "could not be read" in result.json()["detail"]
    db.refresh(root)
    assert root.status == Status.DRAFT


def test_compact_review_attestation_is_bound_to_submitted_description():
    from shms import observation_batch as batch
    from shms.observation_models import DescriptionRun

    original = {
        "title": "Puddle",
        "group": "condition",
        "category": "liquid_leak",
        "subtype": "unidentified_liquid",
        "quote": "puddle",
        "tags": [],
    }
    run = DescriptionRun(id=12, description="A puddle.", observations=[original])
    entry = observation("liquid_leak", "Puddle", 2, "unidentified_liquid")
    entry["sources"] = [{"run_id": 12, "index": 0}]
    decision = {"run_id": 12, "index": 0, "decision": "confirmed", "reviewed_current_text": True}
    model = batch.parse_batch("0", "A puddle. More exposure details.", json.dumps([entry]), json.dumps([decision]))
    batch.validate_decisions(model, [run])


def test_text_choices_do_not_count_as_photo_runs_or_corrected_photo_predictions(client, db, monkeypatch):
    from shms import services
    from shms.detection import DetectorResult, Suggestion
    from shms.web import pages

    monkeypatch.setattr(pages, "run_detector", lambda _path: DetectorResult("mock", [Suggestion("no_gloves", 0.8)], 5))
    before = services.ai_monitoring(db)
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    primary = observation("liquid_leak", "Wet surface", 2, "unidentified_liquid")
    other = observation("ppe", "Missing gloves", 2, "gloves")
    other.update(group="act", photo_confirmation="no_gloves")
    result = client.post(path + "/confirm", data=submission(root.workflow_revision, primary, other), headers=JSON)
    assert result.status_code == 200
    db.expire_all()
    after = services.ai_monitoring(db)
    assert after["reports"] == before["reports"] + 1
    assert after["acceptance"] == before["acceptance"]
    assert after["corrections"] == before["corrections"]
    assert after["explicit_photo_confirmations"] == before["explicit_photo_confirmations"] + 1


def test_each_original_positive_ppe_finding_can_be_reviewed_without_reclassifying_the_top(client, db, monkeypatch):
    from shms import services
    from shms.detection import DetectorResult, Suggestion
    from shms.models import PhotoFeedback
    from shms.web import pages

    result = DetectorResult(
        "yolo:fixture",
        [Suggestion("no_hard_hat", 0.9), Suggestion("no_gloves", 0.8)],
        5,
        visible_parts={"no_hard_hat": [], "no_gloves": []},
    )
    monkeypatch.setattr(pages, "run_detector", lambda _path: result)
    before = services.ai_monitoring(db)
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    original = root.initial_suggestion
    evidence = root.feedback_execution
    assert original == {"area": "DIG", "code": "no_hard_hat"}
    assert [item["original_code"] for item in client.get(path).json()["ppe_findings"]] == ["no_hard_hat", "no_gloves"]
    draft_html = client.get(f"/hazards/{root.id}/confirm").text
    assert 'data-confirm-photo="no_gloves"' in draft_html and 'data-correct-photo="no_gloves"' in draft_html

    glove = {**observation("ppe", "Bare hand", 3, "gloves"), "group": "act", "photo_confirmation": "no_gloves"}
    hat = {**observation("ppe", "Unprotected head", 2, "hard_hat"), "group": "act", "photo_confirmation": "no_hard_hat"}
    # One original finding can bind to only one distinct case in this submission.
    repeated = submission(root.workflow_revision, glove, {**glove, "title": "Same finding again"})
    assert client.post(path + "/confirm", data=repeated, headers=JSON).status_code == 422
    # Even a matching code cannot carry original-area evidence to another reporting area.
    elsewhere = db.scalar(select(Area).where(Area.code != "DIG"))
    wrong_area = {**submission(root.workflow_revision, glove), "area_id": elsewhere.id}
    assert client.post(path + "/confirm", data=wrong_area, headers=JSON).status_code == 422
    fields = submission(root.workflow_revision, glove, hat)
    res = client.post(path + "/confirm", data=fields, headers=JSON)
    assert res.status_code == 200, res.text
    db.expire_all()
    sibling = db.get(Hazard, res.json()["case_ids"][1])
    assert root.category_code == "no_gloves" and root.ai_accepted is None
    assert sibling.category_code == "no_hard_hat" and sibling.ai_accepted is True
    for case in [root, sibling]:
        assert (case.initial_suggestion, case.feedback_execution) == (original, evidence)
        assert sum(event.kind == "photo_check_confirmed" for event in case.events) == 1
        assert db.scalar(select(PhotoFeedback.category).where(PhotoFeedback.hazard_id == case.id)) == case.category_code
        submitted = client.get(f"/hazards/{case.id}/confirm")
        assert submitted.url.path == f"/hazards/{case.id}"
        assert "Photo finding confirmed by reporter" in submitted.text
        assert "Original PPE check · unverified" not in submitted.text and "data-confirm-photo" not in submitted.text
    assert client.post(path + "/confirm", data=fields, headers=JSON).json() == res.json()
    after = services.ai_monitoring(db)
    assert after["reports"] == before["reports"] + 1
    assert after["explicit_photo_confirmations"] == before["explicit_photo_confirmations"] + 2
    assert (after["acceptance"], after["corrections"]) == (before["acceptance"], before["corrections"])
    assert client.get(path).json()["ppe_findings"] == []
    # A classified historical record with only its original top-choice agreement still counts.
    db.delete(next(event for event in sibling.events if event.kind == "photo_check_confirmed"))
    db.flush()
    assert services.ai_monitoring(db)["explicit_photo_confirmations"] == after["explicit_photo_confirmations"]
