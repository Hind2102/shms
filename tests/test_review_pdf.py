import pytest

from evaluation.import_review_pdf import rows_from_fields
from evaluation.independent_review import HAZARDS


def test_pdf_labels_are_transcribed_without_inference():
    manifest = {"study_id": "unit-test", "items": [{"id": "photo_001"}]}
    fields = {"reviewer_id": " r2 ", "independent_review": "YES"}
    fields.update({f"photo_001_{hazard}": value for hazard, value in zip(HAZARDS, ["Y", "u", "X"], strict=True)})
    rows = rows_from_fields(fields, manifest)
    assert [r["label"] for r in rows] == ["yes", "uncertain", "not_assessable"]
    assert all(r["rater_id"] == "R2" and r["study_id"] == "unit-test" for r in rows)
    for key, value in [("reviewer_id", "R4"), ("independent_review", ""), ("photo_001_no_gloves", "")]:
        with pytest.raises(ValueError):
            rows_from_fields({**fields, key: value}, manifest)
