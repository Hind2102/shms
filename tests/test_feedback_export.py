import hashlib
import io
import json
import zipfile

import pytest
from PIL import Image
from sqlalchemy import select

from shms import services
from shms.models import Area, User
from tests.conftest import jpeg_bytes


def make_sample(db, settings, filename, *, color="gray", category="floor_liquid"):
    from shms.models import PhotoFeedback

    photo = Image.open(io.BytesIO(jpeg_bytes(color=color)))
    metadata = Image.Exif()
    metadata[315] = "private-test-operator"
    settings.upload_dir.mkdir(exist_ok=True)
    photo.save(settings.upload_dir / filename, format="JPEG", exif=metadata)
    reporter = db.get(User, 1)
    case = services.create_draft(db, reporter, db.get(Area, 1), filename, None)
    services.confirm(db, case, reporter, services.Confirmation(category, 2, likelihood=2))
    db.commit()
    return db.scalar(select(PhotoFeedback).where(PhotoFeedback.hazard_id == case.id))


def review(db, sample, label, *, status="approved"):
    from shms.photo_feedback import review_label

    review_label(
        db,
        sample,
        db.get(User, 4),
        revision=sample.revision,
        status=status,
        label=label,
        notes="Label checked on test fixture",
    )
    db.commit()


def test_export_groups_duplicate_photos_and_only_exports_current_binary_labels(empty_db, settings):
    from shms.feedback_export import approved_archive
    from shms.photo_feedback import propose_label

    db = empty_db
    a = make_sample(db, settings, "private-name.jpg")
    b = make_sample(db, settings, "same-content.jpg", category="walkway_obstruction")
    other = propose_label(db, a.hazard, db.get(User, 1), "no_hard_hat", "not_assessable")
    db.commit()
    for sample, label in [(a, "yes"), (b, "no"), (other, "not_assessable")]:
        review(db, sample, label)
    c = make_sample(db, settings, "uncertain.jpg", color="red")
    review(db, c, "uncertain")
    rejected = make_sample(db, settings, "rejected.jpg")
    review(db, rejected, None, status="rejected")
    make_sample(db, settings, "pending.jpg")
    with approved_archive(db, db.get(User, 4)) as archive, zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["excluded"] == {"pending": 1, "rejected": 1, "uncertain": 1, "not_assessable": 1}
        assert manifest["included_labels"] == 2
        (photo,) = manifest["photos"]
        labels = photo["labels"]
        assert {(label["report_id"], label["category"], label["approved_label"]) for label in labels} == {
            (a.hazard_id, "floor_liquid", "yes"),
            (b.hazard_id, "walkway_obstruction", "no"),
        }
        assert all(
            label["reviewer_id"] == "user-4"
            and label["reviewed_at"]
            and label["protocol"] == "assisted_operational_review"
            for label in labels
        )
        assert set(z.namelist()) == {"manifest.json", photo["image"]}
        assert photo["source_sha256"] == a.image_sha256 == b.image_sha256
        data = z.read(photo["image"])
        assert hashlib.sha256(data).hexdigest() == photo["image_sha256"]
        assert not Image.open(io.BytesIO(data)).getexif()
        assert "private-name" not in str(manifest) and "private-test-operator" not in str(manifest)


def test_approved_archive_never_silently_exports_a_changed_image(empty_db, settings):
    from shms.feedback_export import approved_archive
    from shms.photo_feedback import FeedbackError

    a = make_sample(empty_db, settings, "a.jpg")
    review(empty_db, a, "yes")
    (settings.upload_dir / "a.jpg").write_bytes(jpeg_bytes("green"))
    with pytest.raises(FeedbackError, match="changed"):
        approved_archive(empty_db, empty_db.get(User, 4))


def test_empty_archive_and_export_permission(empty_db):
    from shms.feedback_export import approved_archive

    with pytest.raises(PermissionError):
        approved_archive(empty_db, empty_db.get(User, 1))
    with approved_archive(empty_db, empty_db.get(User, 4)) as stream, zipfile.ZipFile(stream) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["photos"] == [] and manifest["included_labels"] == 0


@pytest.mark.parametrize(
    ("status", "prediction", "expected"),
    [
        ("ran", "no", 1),
        ("ran", None, 0),
        ("ran", "yes", 0),
        ("mock", "no", 0),
        ("disabled", None, 0),
        ("failed", None, 0),
        ("unknown", None, 0),
    ],
)
def test_only_approved_comparable_real_checks_count_as_misses(
    empty_db, settings, monkeypatch, status, prediction, expected
):
    from shms import check_execution

    a = make_sample(empty_db, settings, "case.jpg")
    monkeypatch.setattr(check_execution, "for_category", lambda h, c: {"status": status, "prediction": prediction})
    assert services.ai_monitoring(empty_db)["missed"] == 0
    review(empty_db, a, "yes")
    assert services.ai_monitoring(empty_db)["missed"] == expected
    review(empty_db, a, "no")
    assert services.ai_monitoring(empty_db)["missed"] == 0
