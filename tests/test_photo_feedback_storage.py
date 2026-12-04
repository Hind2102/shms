"""The operational label is a proposal until an independent supervisor reviews the stored photo."""

import hashlib

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text

from shms import db as dbmod
from shms import services
from shms.models import Area, Hazard, Role, User
from shms.settings import override_settings
from tests.conftest import jpeg_bytes
from tests.test_migrations import _old_db


def draft(db, settings, photo_name="capture.jpg", actor_id=1):
    if photo_name == "capture.jpg":
        settings.upload_dir.mkdir(exist_ok=True)
        (settings.upload_dir / photo_name).write_bytes(jpeg_bytes())
    actor = db.get(User, actor_id)
    return services.create_draft(db, actor, db.get(Area, 1), photo_name, None)


def confirm(db, hazard, category="floor_liquid", actor_id=1):
    services.confirm(db, hazard, db.get(User, actor_id), services.Confirmation(category, 2, likelihood=1))
    db.commit()


def test_confirmation_records_only_selected_question_without_approval(empty_db, settings):
    from shms.models import PhotoFeedback

    db = empty_db
    hazard = draft(db, settings)
    assert db.scalar(select(func.count(PhotoFeedback.id))) == 0
    confirm(db, hazard)
    (sample,) = list(db.scalars(select(PhotoFeedback)))
    assert (sample.hazard_id, sample.category, sample.proposed_label) == (hazard.id, "floor_liquid", "yes")
    assert sample.proposer_id == 1 and sample.proposed_at == hazard.confirmed_at
    assert sample.proposal_source == "case_confirmation"
    assert (sample.status, sample.revision, sample.decisions) == ("pending", 0, [])
    assert sample.photo_path == hazard.photo_path
    assert sample.image_sha256 == hashlib.sha256(jpeg_bytes()).hexdigest()
    assert (sample.provenance, sample.source_context) == ("unknown", "operational")


def test_competing_confirmations_do_not_create_contradictory_proposals(empty_db, settings):
    h = draft(empty_db, settings)
    empty_db.commit()
    with dbmod.new_session() as other:
        stale = other.get(Hazard, h.id)
        assert stale.status.value == "draft"
        confirm(empty_db, h, "floor_liquid")
        with pytest.raises(services.WorkflowError, match="already been confirmed"):
            confirm(other, stale, "walkway_obstruction")
        other.rollback()
        assert stale.category_code == "floor_liquid"
        assert [s.category for s in stale.photo_feedback] == ["floor_liquid"]


@pytest.mark.parametrize("name", [None, "missing.jpg", "../capture.jpg", "outside.jpg", "invalid.jpg"])
def test_missing_invalid_or_outside_photo_keeps_workflow_and_creates_no_sample(empty_db, settings, name):
    from shms.models import PhotoFeedback

    db = empty_db
    settings.upload_dir.mkdir(exist_ok=True)
    outside = settings.upload_dir.parent / "capture.jpg"
    outside.write_bytes(jpeg_bytes())
    (settings.upload_dir / "outside.jpg").symlink_to(outside)
    (settings.upload_dir / "invalid.jpg").write_bytes(b"invalid JPEG")
    hazard = draft(db, settings, name)
    confirm(db, hazard)
    assert hazard.status.value == "open"
    assert db.scalar(select(func.count(PhotoFeedback.id))) == 0


def test_explicit_proposal_is_an_immutable_answer_to_one_question(empty_db, settings):
    from shms.photo_feedback import FeedbackConflict, FeedbackError, propose_label

    db = empty_db
    h = draft(db, settings)
    operator = db.get(User, 1)
    with pytest.raises(FeedbackError):
        propose_label(db, h, operator, "no_gloves", "no")
    confirm(db, h, "open_panel")
    assert h.photo_feedback == []
    with pytest.raises(PermissionError):
        propose_label(db, h, db.get(User, 2), "no_gloves", "no")
    with pytest.raises(FeedbackError):
        propose_label(db, h, operator, "open_panel", "no")
    sample = propose_label(db, h, operator, "no_gloves", "no")
    db.commit()
    with pytest.raises(FeedbackConflict):
        propose_label(db, h, operator, "no_gloves", "yes")
    assert list(h.photo_feedback) == [sample]
    assert (sample.category, sample.proposed_label, sample.revision) == ("no_gloves", "no", 0)
    assert sample.proposal_source == "photo_label"


def test_audit_revisions_keep_proposal_and_superseded_decisions(empty_db, settings):
    from shms.photo_feedback import FeedbackConflict, FeedbackError, review_label

    db = empty_db
    h = draft(db, settings)
    confirm(db, h)
    (sample,) = h.photo_feedback
    sup = db.get(User, 4)
    with pytest.raises(PermissionError):
        review_label(db, sample, db.get(User, 2), revision=0, status="approved", label="yes")
    with pytest.raises(FeedbackError):
        review_label(db, sample, sup, revision=0, status="approved", label="bad")
    with pytest.raises(FeedbackError):
        review_label(db, sample, sup, revision=0, status="rejected", label="no")
    review_label(db, sample, sup, revision=0, status="approved", label="no", notes="Dry surface", provenance="real")
    db.commit()
    with pytest.raises(FeedbackConflict):
        review_label(db, sample, sup, revision=0, status="approved", label="yes")
    review_label(db, sample, sup, revision=1, status="rejected", notes="Wrong image")
    db.commit()
    assert (sample.proposed_label, sample.status, sample.revision) == ("yes", "rejected", 2)
    assert [(d.revision, d.status, d.label, d.provenance, d.auditor_id, d.notes) for d in sample.decisions] == [
        (1, "approved", "no", "real", 4, "Dry surface"),
        (2, "rejected", None, "real", 4, "Wrong image"),
    ]
    assert sample.decisions[1].reviewed_at >= sample.decisions[0].reviewed_at
    assert h.category_code == "floor_liquid"
    review_label(db, sample, sup, revision=2, status="approved", label="uncertain")
    db.commit()
    assert sample.decisions[-1].label == "uncertain"


def test_stale_review_from_different_session_does_not_overwrite(empty_db, settings):
    from shms.models import PhotoFeedback
    from shms.photo_feedback import FeedbackConflict, review_label

    h = draft(empty_db, settings)
    confirm(empty_db, h)
    (sample,) = h.photo_feedback
    with dbmod.new_session() as other:
        old = other.get(PhotoFeedback, sample.id)
        assert old.revision == 0
        review_label(empty_db, sample, empty_db.get(User, 4), revision=0, status="approved", label="yes")
        empty_db.commit()
        with pytest.raises(FeedbackConflict):
            review_label(other, old, other.get(User, 4), revision=0, status="rejected")
        other.rollback()
        assert [d.label for d in old.decisions] == ["yes"]


def test_supervisor_cannot_review_own_report_or_proposal(empty_db, settings):
    from shms.photo_feedback import review_label

    db = empty_db
    sup = db.get(User, 4)
    second = User(name="Second supervisor", role=Role.SUPERVISOR)
    db.add(second)
    db.flush()
    h = draft(db, settings, actor_id=second.id)
    confirm(db, h, actor_id=sup.id)
    for user in (sup, second):
        with pytest.raises(PermissionError):
            review_label(db, h.photo_feedback[0], user, revision=0, status="approved", label="yes")


def test_approval_rechecks_frozen_image_identity(empty_db, settings):
    from shms.photo_feedback import FeedbackError, review_label

    db = empty_db
    h = draft(db, settings)
    confirm(db, h)
    (sample,) = h.photo_feedback
    (settings.upload_dir / sample.photo_path).write_bytes(jpeg_bytes("red"))
    with pytest.raises(FeedbackError):
        review_label(db, sample, db.get(User, 4), revision=0, status="approved", label="yes")
    db.commit()
    assert (sample.revision, sample.status, sample.decisions) == (0, "pending", [])


def test_walkthrough_and_demo_cannot_review_or_add_explicit_labels(empty_db, settings, monkeypatch):
    from shms import settings as config
    from shms.photo_feedback import propose_label, review_label

    monkeypatch.setattr(config, "_settings", settings)
    db = empty_db
    for mode, context in (("review_mode", "walkthrough"), ("demo_mode", "public_demo")):
        override_settings(review_mode=False, demo_mode=False)
        override_settings(**{mode: True})
        h = draft(db, settings)
        confirm(db, h)
        (sample,) = h.photo_feedback
        assert (sample.source_context, sample.provenance) == (context, "unknown")
        with pytest.raises(PermissionError):
            review_label(db, sample, db.get(User, 4), revision=0, status="approved", label="yes")
        with pytest.raises(PermissionError):
            propose_label(db, h, db.get(User, 1), "no_gloves", "no")


def test_synthetic_seed_cannot_be_attested_as_real(empty_db, settings):
    from shms.photo_feedback import FeedbackError, propose_label, review_label

    db = empty_db
    h = draft(db, settings)
    confirm(db, h, "open_panel")
    h.risk_basis = "synthetic_assessed"  # Same mark applied to historical system-created seed records.
    sample = propose_label(db, h, db.get(User, 1), "floor_liquid", "no")
    assert (sample.source_context, sample.provenance) == ("synthetic_seed", "synthetic")
    with pytest.raises(FeedbackError):
        review_label(db, sample, db.get(User, 4), revision=0, status="approved", label="no", provenance="real")
    decision = review_label(db, sample, db.get(User, 4), revision=0, status="approved", label="no")
    assert decision.provenance == "synthetic"


def test_original_operator_answer_and_review_history_are_immutable(empty_db, settings):
    from shms.photo_feedback import review_label

    db = empty_db
    h = draft(db, settings)
    confirm(db, h)
    (sample,) = h.photo_feedback
    decision = review_label(db, sample, db.get(User, 4), revision=0, status="approved", label="no")
    db.commit()
    for row, field, value in (
        (sample, "proposal_source", "photo_label"),
        (sample, "proposed_label", "uncertain"),
        (sample, "provenance", "real"),
        (decision, "label", "yes"),
    ):
        setattr(row, field, value)
        with pytest.raises(ValueError, match="immutable"):
            db.flush()
        db.rollback()
    db.delete(decision)
    with pytest.raises(ValueError, match="immutable"):
        db.flush()
    db.rollback()
    assert sample.proposed_label == "yes" and sample.decisions[0].label == "no"


def test_0015_round_trip_preserves_legacy_hazard_without_making_labels(tmp_path):
    from sqlalchemy import create_engine

    url = _old_db(tmp_path / "legacy.db")
    previous = "0014_illustrated_asset_pins"
    dbmod.migrate_to_head(url, previous)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("UPDATE hazards SET photo_path='legacy.jpg' WHERE id=1"))
    dbmod.migrate_to_head(url)
    assert "photo_feedback" in inspect(engine).get_table_names()
    with engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM photo_feedback")).scalar_one() == 0
        assert conn.execute(text("SELECT photo_path,feedback_execution FROM hazards WHERE id=1")).one() == (
            "legacy.jpg",
            None,
        )
        cfg = dbmod._alembic_config()
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, previous)
    assert "photo_feedback" not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT photo_path FROM hazards WHERE id=1")).scalar_one() == "legacy.jpg"
    engine.dispose()
