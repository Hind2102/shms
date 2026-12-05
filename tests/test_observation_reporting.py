from datetime import datetime

from sqlalchemy import select

from shms import heatmap, operations, reporting
from shms.models import Hazard, HazardEvent, Status, utcnow
from tests.test_operations import NOW, case, selection


def test_linked_cases_tags_and_legacy_projection_share_one_filter(empty_db):
    from shms.observation_models import CaseClassification, ObservationSubmission

    db = empty_db
    first = case(db, datetime(2026, 12, 1))
    day = datetime(2026, 12, 2)
    second = Hazard(
        area_id=first.area_id,
        reporter_id=first.reporter_id,
        status=Status.OPEN,
        category_code="no_gloves",
        source_case_id=first.id,
        created_at=day,
        confirmed_at=day,
    )
    second.events.append(
        HazardEvent(actor_id=first.reporter_id, kind="confirmed", at=day, from_status="draft", to_status="open")
    )
    db.add(second)
    db.flush()
    db.add(
        ObservationSubmission(
            draft_id=first.id,
            actor_id=1,
            confirmed_at=NOW,
            fingerprint="a" * 64,
            description="Synthetic mixed observations",
            decisions=[],
            case_ids=[first.id, second.id],
        )
    )
    db.flush()
    db.add(
        CaseClassification(
            hazard_id=second.id,
            submission_id=first.id,
            title="Gloves",
            sources=[],
            taxonomy_version="shms-observations-v2.0",
            group_code="act",
            category="ppe",
            subtype="gloves",
            tags=["access_housekeeping"],
        )
    )
    old = case(db, datetime(2026, 12, 2))
    old.category_code = "unsafe_equipment_use"
    db.commit()
    result = operations.compute(db, selection(), NOW)
    counts = result["classification_counts"]
    assert (counts["submissions"], counts["cases"], counts["assignments"], counts["unmapped_cases"]) == (2, 3, 3, 1)
    assert {r["category"]: r["n"] for r in counts["categories"]} == {
        "liquid_leak": 1,
        "ppe": 1,
        "access_housekeeping": 1,
    }
    db.expire_all()
    for key, expected in [
        ("category/ppe", {second.id}),
        ("category/liquid_leak", {first.id}),
        ("category/access_housekeeping", {second.id}),
        ("no_gloves", {second.id}),
        ("unsafe_equipment_use", {old.id}),
        ("category/equipment_use", set()),
    ]:
        rows = db.scalars(reporting.confirmed_query("", key, "")).all()
        assert {h.id for h in rows} == expected
        selected = operations.compute(db, selection(category=key), NOW)
        assert {r["hazard"].id for r in selected["cohort"]} == expected
        mapped = heatmap.compute(db, heatmap.Filters.parse(category=key, status="all"), NOW)
        assert {h.id for h in mapped.hazards} == expected
    assert db.scalar(select(Hazard.category_code).where(Hazard.id == old.id)) == "unsafe_equipment_use"


def test_export_preserves_recorded_code_and_marks_ambiguous_history(client, db):
    import csv
    import io

    from tests.conftest import login

    old = case(db, datetime(2026, 12, 2))
    old.category_code = "open_panel"
    db.commit()
    login(client, 1)
    response = client.get("/hazards.csv?category=open_panel")
    assert response.status_code == 200
    records = list(csv.DictReader(io.StringIO(response.text)))
    row = next(item for item in records if item["id"] == str(old.id))
    assert row["original_category_code"] == "open_panel"
    assert row["taxonomy_review_needed"] == "yes"
    assert row["primary_category"] == row["source_taxonomy_version"] == ""
    assert row["submission_id"] == str(old.id)
    detail = client.get(f"/hazards/{old.id}")
    assert detail.status_code == 200 and "Historical category needs review" in detail.text


def test_unknown_code_remains_readable_in_dashboard_and_case_api(client, db):
    from tests.conftest import login

    old = case(db, utcnow())
    old.category_code = "unmapped_legacy_note"
    db.commit()
    from tests.test_api import h

    login(client, 1)
    raw = client.get(f"/api/hazards/{old.id}", headers=h(1)).json()
    assert raw["classification"]["original_code"] == "unmapped_legacy_note"
    assert raw["classification"]["needs_review"]
    overview = client.get("/api/dashboard", headers=h(1))
    assert overview.status_code == 200
    assert overview.json()["classification_counts"]["unmapped_cases"] >= 1


def test_current_case_uses_human_category_name_in_lists():
    from types import SimpleNamespace

    from shms import classification_reporting

    current = SimpleNamespace(
        category_code="hot_surface", classification=SimpleNamespace(category="exposure", subtype="heat")
    )
    historical = SimpleNamespace(category_code="hot_surface", classification=None)
    assert (
        classification_reporting.case_label(current)
        == "Heat, noise or weather exposure concern · Heat or hot-surface exposure"
    )
    assert classification_reporting.case_label(historical) == "Unguarded hot surface"


def test_period_csv_names_observation_and_case_populations(client, db):
    import csv
    import io

    from tests.conftest import login

    when = utcnow()
    new_case = case(db, when)
    login(client, 1)
    today = reporting.site_date(when).isoformat()
    response = client.get(f"/overview.csv?period=custom&start={today}&end={today}&area={new_case.area.code}")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    row = next(row for row in rows if row["area_code"] == new_case.area.code)
    assert int(row["submissions_represented_in_area"]) >= 1
    assert int(row["distinct_hazard_cases"]) == int(row["reported_in_period"])
    assert int(row["category_assignments_including_tags"]) >= 1


def test_api_register_parent_filter_uses_same_legacy_projection(client, db):
    from tests.test_api import h

    liquid = case(db, utcnow())
    glove = case(db, utcnow())
    glove.category_code = "no_gloves"
    db.commit()
    reply = client.get("/api/hazards?category=category%2Fppe", headers=h(1))
    ids = {row["id"] for row in reply.json()}
    assert reply.status_code == 200 and glove.id in ids and liquid.id not in ids


def test_case_audit_includes_only_its_original_text_suggestion_and_human_decision(client, db):
    import io
    import json
    import zipfile

    from shms.observation_models import CaseClassification, DescriptionRun, ObservationSubmission
    from tests.conftest import login

    h = case(db, utcnow())
    sibling_quote = "Independent sibling concern elsewhere"
    run = DescriptionRun(
        draft_id=h.id,
        actor_id=h.reporter_id,
        created_at=NOW,
        model="synthetic-adapter",
        prompt_version="test-1",
        taxonomy_version="shms-observations-v2.0",
        description="synthetic original description",
        status="complete",
        observations=[
            {
                "group": "condition",
                "category": "liquid_leak",
                "subtype": "unidentified_liquid",
                "title": "Liquid",
                "quote": "Fluid is on the floor.",
                "tags": [],
            },
            {
                "group": "act",
                "category": "other_act",
                "subtype": None,
                "title": "Sibling concern",
                "quote": sibling_quote,
                "tags": [],
            },
        ],
    )
    db.add(run)
    db.flush()
    db.add(
        ObservationSubmission(
            draft_id=h.id,
            actor_id=h.reporter_id,
            confirmed_at=NOW,
            fingerprint="b" * 64,
            description="synthetic final",
            decisions=[
                {"run_id": run.id, "index": 0, "decision": "edited"},
                {"run_id": run.id, "index": 1, "decision": "dismissed"},
            ],
            case_ids=[h.id],
        )
    )
    db.flush()
    db.add(
        CaseClassification(
            hazard_id=h.id,
            submission_id=h.id,
            taxonomy_version="shms-observations-v2.0",
            group_code="condition",
            category="liquid_leak",
            subtype="reported_caustic",
            title="Reporter identified caustic",
            tags=[],
            sources=[{"run_id": run.id, "index": 0}],
        )
    )
    db.commit()
    login(client, 8)
    response = client.get(f"/hazards/{h.id}/audit.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as export:
        row = json.loads(export.read("records.json"))[0]
    evidence = row["description_review"]
    assert evidence["reviewer_id"] == h.reporter_id
    assert row["classification"]["subtype"] == "reported_caustic"
    assert [
        (e["proposal"]["quote"], e["decision"], e["model"], e["prompt"], e["taxonomy_version"])
        for e in evidence["evidence"]
    ] == [("Fluid is on the floor.", "edited", "synthetic-adapter", "test-1", "shms-observations-v2.0")]
    assert sibling_quote not in json.dumps(row)


def test_second_case_can_explicitly_confirm_the_intake_photo_suggestion(client, db, monkeypatch):
    from shms.detection import DetectorResult, Suggestion
    from shms.web import pages
    from tests.test_observation_submission import JSON, draft, observation, submission

    monkeypatch.setattr(pages, "run_detector", lambda _path: DetectorResult("mock", [Suggestion("no_gloves", 0.9)], 1))
    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    assert root.initial_suggestion == {"area": "DIG", "code": "no_gloves"}
    liquid = observation("liquid_leak", "Liquid on floor", 3, "unidentified_liquid")
    hands = observation("ppe", "Missing required gloves", 4, "gloves")
    hands.update(group="act", photo_confirmation="no_gloves")
    response = client.post(path + "/confirm", data=submission(root.workflow_revision, liquid, hands), headers=JSON)
    assert response.status_code == 200, response.text
    db.expire_all()
    first, second = [db.get(Hazard, i) for i in response.json()["case_ids"]]
    assert first.ai_accepted is None and second.ai_accepted
    assert first.initial_suggestion == second.initial_suggestion == {"area": "DIG", "code": "no_gloves"}


def test_later_shared_photo_receipt_has_its_own_submission_identity(client, db):
    from shms import classification_reporting
    from tests.test_api import h
    from tests.test_observation_submission import JSON, draft, observation, submission

    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    case1 = observation("liquid_leak", "Puddle", 3, "unidentified_liquid")
    response = client.post(path + "/confirm", data=submission(root.workflow_revision, case1), headers=JSON)
    assert response.status_code == 200
    additional = client.post(path, data={"idem_key": "later-same-photo-observation"}, follow_redirects=False)
    assert additional.status_code == 303
    second = db.get(Hazard, int(additional.headers["location"].split("/")[2]))
    path2 = f"/hazards/{second.id}/observations/confirm"
    later = client.post(
        path2, data=submission(second.workflow_revision, observation("moving_parts", "Moving shaft", 4)), headers=JSON
    )
    assert later.status_code == 200
    db.expire_all()
    actual = client.get(f"/api/hazards/{second.id}", headers=h(1)).json()
    assert actual["photo_event_id"] == root.id
    assert actual["submission_id"] == second.id
    counts = classification_reporting.counts([root, second])
    assert counts["submissions"] == counts["cases"] == 2


def test_legacy_manual_confirmation_exposes_unreviewed_saved_proposals(client, db, monkeypatch):
    import io
    import json
    import zipfile

    from shms import auth, description_model
    from tests.conftest import OPEN_RESPONSE, login
    from tests.test_observation_submission import JSON, TEXT, draft

    path = draft(client, db)
    root = db.get(Hazard, int(path.split("/")[2]))
    suggestion = {
        "title": "Liquid under pump",
        "group": "condition",
        "category": "liquid_leak",
        "subtype": "unidentified_liquid",
        "tags": [],
        "quote": "puddle beside the pump",
    }
    monkeypatch.setattr(
        description_model, "classify", lambda _: {"status": "suggestions", "observations": [suggestion]}
    )
    suggested = client.post(
        path + "/suggest",
        json={"description": TEXT},
        headers={**JSON, "X-CSRF-Token": client.cookies[auth.CSRF_COOKIE]},
    )
    assert suggested.status_code == 200
    form = {
        **OPEN_RESPONSE,
        "workflow_revision": root.workflow_revision,
        "category_code": "electrical_hazard",
        "consequence": 3,
        "likelihood": 2,
    }
    done = client.post(f"/hazards/{root.id}/confirm", data=form, follow_redirects=False)
    assert done.status_code == 303
    detail = client.get(f"/hazards/{root.id}")
    assert "Unreviewed · single-case submission" in detail.text and "puddle beside the pump" in detail.text
    login(client, 8)
    package = client.get(f"/hazards/{root.id}/audit.zip")
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        row = json.loads(archive.read("records.json"))[0]
    assert row["classification"]["original_code"] == "electrical_hazard"
    record = row["description_review"]
    assert record["reviewer_id"] is None and record["confirmed_by_id"] == root.reporter_id
    assert record["evidence"][0]["decision"] == "unreviewed"
