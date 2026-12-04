import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from evaluation.assisted_review import HAZARDS, MANIFEST, analyse, canonical_hash, load_json, read_export, report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def study():
    raw = MANIFEST.read_bytes()
    manifest = json.loads(raw)
    ids = [item["id"] for item in manifest["items"]]
    human = {photo: dict.fromkeys(HAZARDS, "no") for photo in ids}
    ai = deepcopy(human)
    ai[ids[0]][HAZARDS[0]] = None
    ai[ids[1]][HAZARDS[1]] = "yes"
    shared = dict(
        version=1,
        study_id=manifest["study_id"],
        source_html_sha256=manifest["review_file_sha256"],
        manifest_sha256=hashlib.sha256(raw).hexdigest(),
        independent_review=False,
        eligible_for_blind_independent_agreement=False,
        confirmed_photos=60,
        total_photos=60,
        confirmations=dict.fromkeys(ids, "2026-12-04T08:00:00Z"),
        human_answers=human,
    )
    r1 = dict(
        shared,
        workflow="ai_assisted_annotation_not_blinded",
        ai_suggestions=ai,
        annotation_aid="ChatGPT visual inspection; unvalidated suggestions",
        human_overrides={ids[0]: {HAZARDS[0]: "no"}, ids[1]: {HAZARDS[1]: "no"}},
        export_type="complete_ai_assisted_review",
    )
    peer = dict(
        shared,
        workflow="reviewer_assisted_confirmation_not_blinded",
        export_type="complete_reviewer_assisted_review",
        prefilled_answers=deepcopy(human),
        human_overrides={},
        prefill_provenance=dict(
            type="copied_from_R1_human_confirmed_ai_assisted_review",
            source_study_id=manifest["study_id"],
            source_independent_review=False,
            source_ai_suggestions=ai,
            prefill_answers_sha256=canonical_hash(human),
        ),
    )
    r2 = deepcopy(dict(peer, rater_id="R2"))
    r3 = deepcopy(dict(peer, rater_id="R3"))
    r2["human_answers"][ids[0]][HAZARDS[0]] = "uncertain"
    r2["human_overrides"] = {ids[0]: {HAZARDS[0]: "uncertain"}}
    r3["human_answers"][ids[0]][HAZARDS[0]] = "not_assessable"
    r3["human_overrides"] = {ids[0]: {HAZARDS[0]: "not_assessable"}}
    return [r1, r2, r3]


def analyse_files(study, tmp_path):
    exports = []
    for i, data in enumerate(study, 1):
        path = tmp_path / f"private-name-{i}.json"
        path.write_text(json.dumps(data))
        exports.append(read_export(path))
    return analyse(exports, MANIFEST)


def test_counts_use_confirmed_human_labels_and_keep_blank_distinct(study, tmp_path):
    result = analyse_files(study, tmp_path)
    text = report(result)
    assert [r["confirmed_photos"] for r in result["reviewers"]] == [60, 60, 60]
    assert "| R1 | AI | 1 | 1 | 178 | 180 |" in text
    assert "| All questions | 179/180 | 1/180 | 179/180 | 179/180 | 179/180 |" in text
    assert result["disagreements"] == [
        dict(photo="photo_001", category=HAZARDS[0], R1="no", R2="uncertain", R3="not_assessable")
    ]
    assert "private-name" not in str(result) and "2026-12-04T" not in str(result)


@pytest.mark.parametrize(
    ("reviewer", "field", "value"),
    [
        (0, "confirmed_photos", 59),
        (1, "rater_id", "R3"),
        (2, "study_id", "other"),
        (2, "manifest_sha256", "wrong"),
        (0, "independent_review", True),
        (1, "eligible_for_blind_independent_agreement", True),
        (0, "workflow", "blind"),
        (0, "annotation_aid", "unknown"),
        (1, "source_html_sha256", "wrong"),
        (2, "export_type", "partial"),
        (2, "human_answers", {}),
        (1, "confirmations", {}),
    ],
)
def test_invalid_exports_fail(study, tmp_path, reviewer, field, value):
    study[reviewer][field] = value
    with pytest.raises(ValueError, match=f"R{reviewer + 1}"):
        analyse_files(study, tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        "bad label",
        "wrong photo",
        "missing question",
        "missing confirmation",
        "different prefill",
        "false provenance",
        "wrong digest",
        "wrong override",
        "wrong original AI",
    ],
)
def test_damaged_or_unconfirmed_rows_fail(study, tmp_path, change):
    peer = study[1]
    photo = "photo_001"
    category = HAZARDS[0]
    if change == "bad label":
        peer["human_answers"][photo][category] = "maybe"
    if change == "missing question":
        del peer["human_answers"][photo][category]
    if change == "wrong photo":
        peer["human_answers"]["other"] = peer["human_answers"].pop(photo)
    if change == "missing confirmation":
        peer["confirmations"][photo] = ""
    if change == "different prefill":
        peer["prefilled_answers"][photo][category] = "yes"
    if change == "false provenance":
        peer["prefill_provenance"]["source_independent_review"] = True
    if change == "wrong digest":
        peer["prefill_provenance"]["prefill_answers_sha256"] = "0" * 64
    if change == "wrong override":
        peer["human_overrides"][photo][category] = "no"
    if change == "wrong original AI":
        peer["prefill_provenance"]["source_ai_suggestions"][photo][category] = "yes"
    with pytest.raises(ValueError, match="R2"):
        analyse_files(study, tmp_path)


def test_duplicate_json_keys_fail():
    with pytest.raises(ValueError, match="duplicate"):
        load_json(b'{"photo_001": {}, "photo_001": {}}')


def test_public_evidence_reproduces_checked_in_tables():
    folder = ROOT / "evaluation/results/assisted_review_20261204"
    assert report(json.loads((folder / "evidence.json").read_text())) == (folder / "summary.md").read_text()


def test_author_clarification_applies_only_to_cited_original_returns():
    source = ROOT / "evaluation/results/assisted_review_20261204/evidence.json"
    evidence = json.loads(source.read_text())
    clarification = json.loads((ROOT / "evaluation/assisted_review_clarification_20261204.json").read_text())
    assert clarification["statement"] in report(evidence)
    assert "540 human-confirmed responses in total" in report(evidence)
    different_export = deepcopy(evidence)
    different_export["reviewers"][1]["export_sha256"] = "0" * 64
    assert clarification["statement"] not in report(different_export)
    other_study = dict(evidence, study_id="different-photo-set")
    assert clarification["statement"] not in report(other_study)
