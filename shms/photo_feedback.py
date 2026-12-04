"""Operational photo labels, independent of corrective-action verification and blinded studies."""

from __future__ import annotations

import hashlib
import io
import os
import stat
from datetime import datetime
from pathlib import Path

from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Hazard, PhotoFeedback, PhotoFeedbackDecision, Role, Status, User, utcnow
from .settings import get_settings
from .web.deps import MAX_RECORD_ID, MAX_SIDE, MAX_UPLOAD_BYTES, PHOTO_NAME

CATEGORIES = ("no_hard_hat", "no_eye_protection", "no_gloves", "floor_liquid", "walkway_obstruction")
LABELS = ("yes", "no", "uncertain", "not_assessable")
PROVENANCES = ("unknown", "real", "synthetic")


class FeedbackError(ValueError):
    """The sample, source image or requested decision cannot be used."""


class FeedbackConflict(FeedbackError):
    """A proposal already exists or another reviewer saved a decision first."""


def conflicting_labels():
    """Exact photo/question pairs with opposing current approved binary decisions."""
    d = PhotoFeedbackDecision
    return (
        select(PhotoFeedback.image_sha256, PhotoFeedback.category)
        .join(d, (d.feedback_id == PhotoFeedback.id) & (d.revision == PhotoFeedback.revision))
        .where(PhotoFeedback.status == "approved", d.status == "approved", d.label.in_(("yes", "no")))
        .group_by(PhotoFeedback.image_sha256, PhotoFeedback.category)
        .having(func.count(func.distinct(d.label)) > 1)
    )


def read_feedback_photo(photo_path: str | None, *, upload_dir: Path | None = None) -> bytes:
    """Read a bounded, verified stored JPEG. Never follow a link supplied as an image reference."""
    if not photo_path or not PHOTO_NAME.fullmatch(photo_path):
        raise FeedbackError("The report has no valid stored photo reference.")
    path = (upload_dir if upload_dir is not None else get_settings().upload_dir) / photo_path
    try:
        entry = path.lstat()
        if not stat.S_ISREG(entry.st_mode):
            raise FeedbackError("The stored report photo must be a regular file.")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as image_file:
            if not os.path.samestat(entry, os.fstat(image_file.fileno())):
                raise FeedbackError("The stored report photo changed during the read.")
            data = image_file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise FeedbackError("The stored report photo exceeds the upload size limit.")
        with Image.open(io.BytesIO(data), formats=("JPEG",)) as image:
            if max(image.size) > MAX_SIDE:
                raise FeedbackError("The stored report photo exceeds the stored image dimensions.")
            image.load()
    except FeedbackError:
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise FeedbackError("The stored report photo is missing or unreadable.") from exc
    return data


def verified_photo(sample: PhotoFeedback) -> bytes:
    """Return the exact stored report photo the operator proposed a label for."""
    if sample.hazard.photo_path != sample.photo_path:
        raise FeedbackError("The report's photo reference changed after the proposal.")
    data = read_feedback_photo(sample.photo_path)
    if hashlib.sha256(data).hexdigest() != sample.image_sha256:
        raise FeedbackError("The stored report photo changed after the proposal.")
    return data


def _source_context(hazard: Hazard) -> str:
    if hazard.risk_basis == "synthetic_assessed":
        return "synthetic_seed"
    settings = get_settings()
    if settings.review_mode:
        return "walkthrough"
    return "public_demo" if settings.demo_mode else "operational"


def _require_private_workspace() -> None:
    settings = get_settings()
    if settings.review_mode or settings.demo_mode:
        raise PermissionError("Photo label submissions and reviews require the private workspace.")


def _add_proposal(
    db: Session, hazard: Hazard, actor: User, category: str, label: str, data: bytes, source: str, at: datetime
) -> PhotoFeedback:
    digest = hashlib.sha256(data).hexdigest()
    for existing in hazard.photo_feedback:
        if existing.category == category:
            raise FeedbackConflict("An operator already proposed a label for this report photo and question.")
        if existing.photo_path != hazard.photo_path or existing.image_sha256 != digest:
            raise FeedbackError("The report photo changed after a label was proposed.")
    context = _source_context(hazard)
    sample = PhotoFeedback(
        hazard=hazard,
        category=category,
        proposed_label=label,
        proposal_source=source,
        proposer_id=actor.id,
        proposed_at=at,
        photo_path=hazard.photo_path,
        image_sha256=digest,
        provenance="synthetic" if context == "synthetic_seed" else "unknown",
        source_context=context,
    )
    db.add(sample)
    try:
        db.flush()
    except IntegrityError as exc:
        # A concurrent insert can win after the local check. The request rolls back its transaction.
        raise FeedbackConflict("Another proposal was stored first. Reload this report.") from exc
    return sample


def capture_confirmation(db: Session, hazard: Hazard, actor: User) -> None:
    """Capture only the human-selected observation. Unavailable feedback evidence never blocks reporting."""
    if (
        not hazard.photo_path
        or hazard.category_code not in CATEGORIES
        or hazard.status == Status.DRAFT
        or hazard.confirmed_at is None
    ):
        return
    try:
        data = read_feedback_photo(hazard.photo_path)
    except FeedbackError:
        return
    _add_proposal(db, hazard, actor, hazard.category_code, "yes", data, "case_confirmation", hazard.confirmed_at)


def propose_label(db: Session, hazard: Hazard, actor: User, category: str, label: str) -> PhotoFeedback:
    """Record an explicit proposal for one category on a confirmed report, including older reports."""
    _require_private_workspace()
    if actor.id != hazard.reporter_id and actor.role != Role.SUPERVISOR:
        raise PermissionError("Only the reporter or a safety supervisor can propose a label for this report.")
    if hazard.status == Status.DRAFT:
        raise FeedbackError("Confirm the report before proposing a photo label.")
    if category not in CATEGORIES or label not in LABELS:
        raise FeedbackError("Choose a supported question and photo label.")
    data = read_feedback_photo(hazard.photo_path)
    return _add_proposal(db, hazard, actor, category, label, data, "photo_label", utcnow())


def review_label(
    db: Session,
    sample: PhotoFeedback,
    actor: User,
    *,
    revision: int,
    status: str,
    label: str | None = None,
    notes: str = "",
    provenance: str | None = None,
) -> PhotoFeedbackDecision:
    """Append a supervisor decision if the reviewed revision is still current."""
    _require_private_workspace()
    if actor.role != Role.SUPERVISOR or actor.id in (sample.proposer_id, sample.hazard.reporter_id):
        raise PermissionError("A safety supervisor other than the reporter and proposer must review the label.")
    if type(revision) is not int or not 0 <= revision < MAX_RECORD_ID:
        raise FeedbackError("A valid review revision is required.")
    if revision != sample.revision:
        raise FeedbackConflict("This feedback was updated. Reload the review before deciding.")
    if status == "approved":
        if label not in LABELS:
            raise FeedbackError("Choose the reviewed label to approve.")
        verified_photo(sample)
    elif status != "rejected" or label is not None:
        raise FeedbackError("Choose an approval with a label or a rejection without a label.")
    if provenance is not None and provenance not in PROVENANCES:
        raise FeedbackError("Choose a valid photo provenance.")
    if sample.provenance == "synthetic" and provenance not in (None, "synthetic"):
        raise FeedbackError("The system recorded this sample as synthetic. Its origin must remain synthetic.")
    result = db.execute(
        update(PhotoFeedback)
        .where(PhotoFeedback.id == sample.id, PhotoFeedback.revision == revision)
        .values(revision=revision + 1, status=status)
    )
    if result.rowcount != 1:
        raise FeedbackConflict("Another review was saved first. Reload the photo and its history before reviewing.")
    if provenance is None and revision:
        provenance = db.scalar(
            select(PhotoFeedbackDecision.provenance).where(
                PhotoFeedbackDecision.feedback_id == sample.id, PhotoFeedbackDecision.revision == revision
            )
        )
    decision = PhotoFeedbackDecision(
        feedback=sample,
        revision=revision + 1,
        status=status,
        label=label,
        auditor_id=actor.id,
        notes=notes.strip(),
        provenance=provenance or sample.provenance,
    )
    db.add(decision)
    db.flush()
    return decision
