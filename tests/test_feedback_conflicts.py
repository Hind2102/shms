import io
import json
import zipfile

from sqlalchemy import select

from shms.feedback_export import approved_archive
from shms.models import PhotoFeedbackDecision, User
from shms.photo_feedback import propose_label
from tests.conftest import login
from tests.test_feedback_export import make_sample, review


def exported(db):
    with approved_archive(db, db.get(User, 4)) as stream, zipfile.ZipFile(stream) as archive:
        return json.loads(archive.read("manifest.json")), archive.namelist()


def test_conflicts_quarantine_only_the_affected_photo_question(empty_db, settings):
    db = empty_db
    first = make_sample(db, settings, "first.jpg")
    second = make_sample(db, settings, "second.jpg")
    review(db, first, "yes")
    review(db, second, "no")

    manifest, files = exported(db)
    (group,) = manifest["photos"]
    assert group["labels"] == [] and group["image"] is None and files == ["manifest.json"]
    assert manifest["conflicts"] == [{"source_sha256": first.image_sha256, "category": "floor_liquid"}]
    assert manifest["excluded_conflicting_labels"] == 2 and manifest["conflict_group_count"] == 1

    other = propose_label(db, first.hazard, db.get(User, 1), "no_gloves", "yes")
    review(db, other, "yes")
    manifest, files = exported(db)
    (group,) = manifest["photos"]
    assert group["image"] in files
    assert [label["category"] for label in group["labels"]] == ["no_gloves"]
    assert manifest["included_labels"] == 1

    review(db, second, "yes")
    reconciled, _ = exported(db)
    assert reconciled["included_labels"] == 3 and reconciled["conflicts"] == []
    assert reconciled["excluded_conflicting_labels"] == 0
    decisions = db.scalars(
        select(PhotoFeedbackDecision.label)
        .where(PhotoFeedbackDecision.feedback_id == second.id)
        .order_by(PhotoFeedbackDecision.revision)
    ).all()
    assert decisions == ["no", "yes"]


def test_conflict_queue_lists_related_reports_and_clears_after_rejection(client, db, settings):
    first = make_sample(db, settings, "first.jpg")
    second = make_sample(db, settings, "second.jpg")
    login(client, 8)

    def decision(sample, status, label, revision):
        response = client.post(
            f"/monitoring/photo-feedback/{sample.id}/review",
            data={"revision": revision, "status": status, "label": label, "notes": "Synthetic peer review"},
            follow_redirects=False,
        )
        assert response.status_code == 303

    decision(first, "approved", "yes", 0)
    decision(second, "approved", "no", 0)
    url = "/monitoring/photo-feedback?conflicts=true"
    response = client.get(url)
    assert response.status_code == 200 and response.text.count("Conflicting approvals.") == 2
    assert all(f'href="/hazards/{s.hazard_id}"' in response.text for s in (first, second))
    decision(second, "rejected", "", 1)
    assert "Conflicting approvals." not in client.get(url).text
    response = client.get("/monitoring/photo-feedback/export")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert json.loads(archive.read("manifest.json"))["included_labels"] == 1
