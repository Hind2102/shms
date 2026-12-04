"""Agreement and score validation for the blinded three-rater study."""

import csv
import hashlib
import json

import pytest

from evaluation.independent_review import HAZARDS, _unexposed_pool, fleiss_kappa, load_reviews, score


def test_unexposed_pool_excludes_earlier_images_and_identical_files_before_sampling(tmp_path):
    for name, content in (
        ("audit", b"a"),
        ("audit_copy", b"a"),
        ("prior", b"b"),
        ("prior_copy", b"b"),
        ("new", b"c"),
        ("new_copy", b"c"),
    ):
        (tmp_path / name).write_bytes(content)
    prior = tmp_path / "prior.json"
    prior.write_text(
        json.dumps(
            {
                "study_id": "previous",
                "items": [{"source_image": "prior", "source_sha256": hashlib.sha256(b"b").hexdigest()}],
            }
        )
    )
    candidates = ["audit_copy", "new", "new_copy", "prior", "prior_copy"]
    eligible, provenance = _unexposed_pool(tmp_path, candidates, {"audit"}, prior)
    assert eligible == ["new"]
    assert provenance["excluded_study_manifest_sha256"] == hashlib.sha256(prior.read_bytes()).hexdigest()
    (tmp_path / "prior").write_bytes(b"changed")
    with pytest.raises(ValueError, match="frozen hash"):
        _unexposed_pool(tmp_path, candidates, {"audit"}, prior)


def test_fleiss_perfect_mixed_and_constant_agreement():
    result = fleiss_kappa([["yes"] * 3, ["no"] * 3])
    assert result["fleiss_kappa"] == 1
    assert result["unanimous_fraction"] == 1
    assert fleiss_kappa([["yes"] * 3])["fleiss_kappa"] is None


def test_fleiss_disagreement_uses_all_four_labels():
    result = fleiss_kappa([["yes", "no", "uncertain"], ["no", "uncertain", "not_assessable"]])
    assert result["pairwise_agreement"] == 0
    assert result["fleiss_kappa"] == pytest.approx(-5 / 13)


def fixture_reviews(tmp_path, labels=None):
    manifest = {
        "study_id": "fixture",
        "items": [
            {"id": "photo_001", "prediction": dict.fromkeys(HAZARDS, False)},
            {"id": "photo_002", "prediction": dict.fromkeys(HAZARDS, False)},
        ],
    }
    files = []
    for rater in ("R1", "R2", "R3"):
        path = tmp_path / f"{rater}.csv"
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["study_id", "rater_id", "image_id", "hazard", "label", "independent_review"]
            )
            writer.writeheader()
            for item in manifest["items"]:
                for hazard in HAZARDS:
                    answer = labels.get((rater, item["id"]), "yes") if labels else "yes"
                    writer.writerow(
                        {
                            "study_id": "fixture",
                            "rater_id": rater,
                            "image_id": item["id"],
                            "hazard": hazard,
                            "label": answer,
                            "independent_review": "true",
                        }
                    )
        files.append(path)
    return manifest, files


def test_model_complete_miss_is_zero_f1_not_undefined(tmp_path):
    manifest, files = fixture_reviews(tmp_path)
    result = score(manifest, files)["hazards"]["no_gloves"]["model_vs_majority"]
    assert result["fn"] == 2 and result["tp"] == 0
    assert result["f1"] == 0 and result["precision"] is None


def test_ambiguous_reference_is_excluded_and_disclosed(tmp_path):
    manifest, files = fixture_reviews(
        tmp_path, {("R1", "photo_002"): "yes", ("R2", "photo_002"): "no", ("R3", "photo_002"): "uncertain"}
    )
    result = score(manifest, files)["hazards"]["no_hard_hat"]
    assert result["excluded_ambiguous"] == ["photo_002"]
    assert result["binary_coverage"] == 0.5
    assert result["model_vs_majority"]["n"] == 1


@pytest.mark.parametrize(
    "problem", ["missing_rater", "duplicate_rater", "incomplete", "wrong_study", "undeclared", "duplicate_row"]
)
def test_review_validation_rejects_invalid_exports(tmp_path, problem):
    manifest, files = fixture_reviews(tmp_path)
    if problem == "missing_rater":
        files.pop()
    elif problem == "duplicate_rater":
        files[2] = files[0]
    else:
        text = files[0].read_text()
        if problem == "incomplete":
            text = "\n".join(text.splitlines()[:-1]) + "\n"
        elif problem == "wrong_study":
            text = text.replace("fixture", "another-study")
        elif problem == "undeclared":
            text = text.replace("true", "false")
        else:
            text += text.splitlines()[1] + "\n"
        files[0].write_text(text)
    with pytest.raises(ValueError):
        load_reviews(manifest, files)
