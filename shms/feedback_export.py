"""Local supervisor export of reviewed photo labels, grouped by source-photo checksum."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from collections import Counter
from datetime import UTC
from typing import BinaryIO

from PIL import Image, ImageOps
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from . import check_execution
from .models import Hazard, PhotoFeedback, PhotoFeedbackDecision, Role, User
from .photo_feedback import FeedbackError, verified_photo
from .settings import get_settings


def _review_rows():
    return (
        select(PhotoFeedback, PhotoFeedbackDecision, Hazard)
        .join(Hazard, Hazard.id == PhotoFeedback.hazard_id)
        .outerjoin(
            PhotoFeedbackDecision,
            and_(
                PhotoFeedbackDecision.feedback_id == PhotoFeedback.id,
                PhotoFeedbackDecision.revision == PhotoFeedback.revision,
            ),
        )
        .order_by(PhotoFeedback.image_sha256, Hazard.id, PhotoFeedback.category)
        .execution_options(populate_existing=True)
    )


def _export_image(raw: bytes) -> bytes:
    """Strip all source metadata, including from older copies, before packing the pixels."""
    with Image.open(io.BytesIO(raw)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.info.clear()
    dest = io.BytesIO()
    image.save(dest, format="JPEG", quality=95)
    return dest.getvalue()


def _manifest(db: Session, archive: zipfile.ZipFile) -> dict:
    excluded = Counter(dict.fromkeys(("pending", "rejected", "uncertain", "not_assessable"), 0))
    photos = {}
    checked = set()
    included = 0
    for sample, decision, hazard in db.execute(_review_rows()):
        if sample.status in ("pending", "rejected"):
            excluded[sample.status] += 1
            continue
        if not decision or decision.status != "approved":
            raise FeedbackError(f"Review history is incomplete for feedback #{sample.id}.")
        if decision.label in ("uncertain", "not_assessable"):
            excluded[decision.label] += 1
            continue
        if decision.label not in ("yes", "no"):
            raise FeedbackError(f"Invalid approved label for feedback #{sample.id}.")
        checksum = sample.image_sha256
        source = (hazard.id, sample.photo_path, checksum)
        if source not in checked:
            try:
                raw = verified_photo(sample)
            except FeedbackError as exc:
                raise FeedbackError(
                    f"Case #{hazard.id}, {sample.category}: {exc} Review feedback #{sample.id} before exporting."
                ) from exc
            if checksum not in photos:
                data = _export_image(raw)
                digest = hashlib.sha256(data).hexdigest()
                name = f"images/{checksum}.jpg"
                archive.writestr(name, data)
                photos[checksum] = dict(
                    photo_id=f"sha256:{checksum}", source_sha256=checksum, image_sha256=digest, image=name, labels=[]
                )
            checked.add(source)
        photos[checksum]["labels"].append(
            {
                "feedback_id": sample.id,
                "report_id": hazard.id,
                "event_id": f"report-{hazard.id}",
                "category": sample.category,
                "operator_selected_category": hazard.category_code,
                "proposed_label": sample.proposed_label,
                "proposal_source": sample.proposal_source,
                "approved_label": decision.label,
                "reviewer_id": f"user-{decision.auditor_id}",
                "reviewed_at": decision.reviewed_at.replace(tzinfo=UTC).isoformat(),
                "revision": decision.revision,
                "protocol": "assisted_operational_review",
                "photo_origin": decision.provenance,
                "source_context": sample.source_context,
                "execution": check_execution.for_category(hazard, sample.category),
            }
        )
        included += 1
    return {
        "schema_version": 1,
        "purpose": "Approved labelled examples for future training",
        "protocol": "assisted_operational_review",
        "independent_review": False,
        "included_labels": included,
        "excluded": dict(excluded),
        "photos": list(photos.values()),
        "split_guidance": "Keep all labels of a photo together. Group duplicate and near-duplicate photos and all reports from the same event before splitting. Report IDs do not establish that different reports refer to different events.",
    }


def approved_archive(db: Session, user: User) -> BinaryIO:
    """Return a seekable ZIP only after every eligible label and image has been verified."""
    settings = get_settings()
    if user.role != Role.SUPERVISOR or settings.review_mode or settings.demo_mode:
        raise PermissionError("A signed-in safety supervisor in normal mode is required for export.")
    # Ownership passes to the response, which closes the stream after the download.
    stream = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")  # noqa: SIM115
    try:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            manifest = _manifest(db, archive)
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
