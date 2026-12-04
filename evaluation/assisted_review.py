"""Validate the three assisted returns and publish descriptive, pseudonymous tables."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from .independent_review import HAZARDS, LABELS

MANIFEST = Path(__file__).resolve().parents[1] / "review/three_rater_20261203/coordinator_manifest.json"
RATERS = ("R1", "R2", "R3")
NAMES = dict(zip(HAZARDS, ("Hard hat", "Eye protection", "Gloves"), strict=True))


def load_json(raw: bytes) -> dict:
    def unique(pairs: list[tuple]) -> dict:
        obj = {}
        for key, val in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key {key}")
            obj[key] = val
        return obj

    doc = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(doc, dict):
        raise ValueError("expected a JSON object")
    return doc


def read_export(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    return load_json(raw), hashlib.sha256(raw).hexdigest()


def canonical_hash(rows: dict) -> str:
    raw = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def expect(mapping: dict, key: str, value: object, where: str) -> None:
    actual = mapping.get(key)
    if type(actual) is not type(value) or actual != value:
        raise ValueError(f"{where}: invalid {key}")


def require_keys(mapping: object, keys: set, where: str) -> None:
    if not isinstance(mapping, dict):
        raise ValueError(f"{where}: expected an object")
    actual = set(mapping)
    if actual != keys:
        raise ValueError(f"{where}: missing {sorted(keys - actual)}, unexpected {sorted(actual - keys)}")


def validate_grid(grid: dict, ids: set[str], where: str, *, allow_blank: bool = False) -> None:
    require_keys(grid, ids, where)
    for photo, row in grid.items():
        require_keys(row, set(HAZARDS), f"{where}/{photo}")
        for category, label in row.items():
            if label not in LABELS and not (allow_blank and label is None):
                raise ValueError(f"{where}/{photo}/{category}: invalid label")


def validate_peer_source(doc: dict, r1: dict, rater: str) -> None:
    provenance = doc.get("prefill_provenance")
    if not isinstance(provenance, dict):
        raise ValueError(f"{rater}: missing prefill provenance")
    for key, value in {
        "type": "copied_from_R1_human_confirmed_ai_assisted_review",
        "source_study_id": r1["study_id"],
        "source_independent_review": False,
        "source_ai_suggestions": r1["ai_suggestions"],
        "prefill_answers_sha256": canonical_hash(r1["human_answers"]),
    }.items():
        expect(provenance, key, value, rater)
    for photo, row in r1["human_answers"].items():
        for category in HAZARDS:
            if doc["prefilled_answers"][photo][category] != row[category]:
                raise ValueError(f"{rater}/{photo}/{category}: prefill differs from R1 human_answers")


def validate_return(doc: dict, rater: str, manifest: dict, manifest_hash: str, ids: set[str]) -> dict:
    first = rater == "R1"
    expected = {
        "version": 1,
        "study_id": manifest["study_id"],
        "manifest_sha256": manifest_hash,
        "source_html_sha256": manifest["review_file_sha256"],
        "workflow": "ai_assisted_annotation_not_blinded" if first else "reviewer_assisted_confirmation_not_blinded",
        "export_type": "complete_ai_assisted_review" if first else "complete_reviewer_assisted_review",
        "independent_review": False,
        "eligible_for_blind_independent_agreement": False,
        "confirmed_photos": len(ids),
        "total_photos": len(ids),
    }
    if first and not str(doc.get("annotation_aid", "")).startswith("ChatGPT visual inspection;"):
        raise ValueError(f"{rater}: missing or unexpected AI prefill source")
    if not first or "rater_id" in doc:
        expected["rater_id"] = rater
    for key, value in expected.items():
        expect(doc, key, value, rater)
    human = doc.get("human_answers")
    validate_grid(human, ids, f"{rater}/human_answers")
    prefill_key = "ai_suggestions" if first else "prefilled_answers"
    prefill = doc.get(prefill_key)
    validate_grid(prefill, ids, f"{rater}/{prefill_key}", allow_blank=first)
    confirmations = doc.get("confirmations")
    require_keys(confirmations, ids, f"{rater}/confirmations")
    overrides = doc.get("human_overrides")
    if not isinstance(overrides, dict) or set(overrides) - ids:
        raise ValueError(f"{rater}: invalid override photo IDs")
    for photo, row in human.items():
        try:
            instant = datetime.fromisoformat(confirmations[photo])
            if instant.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{rater}/{photo}: missing or invalid confirmation timestamp") from exc
        edits = overrides.get(photo, {})
        if not isinstance(edits, dict) or set(edits) - set(HAZARDS):
            raise ValueError(f"{rater}/{photo}: invalid override fields")
        for category, answer in row.items():
            if edits.get(category, prefill[photo][category]) != answer:
                raise ValueError(f"{rater}/{photo}/{category}: override and confirmed answer disagree")
    return prefill


def analyse(exports: list[tuple[dict, str]], manifest_path: Path) -> dict:
    manifest, digest = read_export(manifest_path)
    ids = [item["id"] for item in manifest["items"]]
    if len(ids) != 60 or len(set(ids)) != 60 or manifest["sample_size"] != 60:
        raise ValueError("expected 60 distinct frozen photos")
    reviewers = []
    answers = []
    r1 = exports[0][0]
    for rater, (doc, source_hash) in zip(RATERS, exports, strict=True):
        prefill = validate_return(doc, rater, manifest, digest, set(ids))
        if rater != "R1":
            validate_peer_source(doc, r1, rater)
        answers.append(doc["human_answers"])
        reviewers.append(
            {
                "id": rater,
                "export_sha256": source_hash,
                "confirmed_photos": len(doc["confirmations"]),
                "confirmed_answers": sum(len(row) for row in doc["human_answers"].values()),
                "changed_photos": sum(prefill[p] != doc["human_answers"][p] for p in ids),
            }
        )
    # Anonymous frequencies preserve the denominators without publishing complete individual returns.
    counts = Counter()
    disagreements = []
    for photo in ids:
        for category in HAZARDS:
            labels = tuple(a[photo][category] for a in answers)
            counts[(category, r1["ai_suggestions"][photo][category] or "blank", *labels)] += 1
            if len(set(labels)) > 1:
                disagreements.append({"photo": photo, "category": category, **dict(zip(RATERS, labels, strict=True))})
    return {
        "study_id": manifest["study_id"],
        "manifest_sha256": digest,
        "source_html_sha256": manifest["review_file_sha256"],
        "independent_review": False,
        "r1_id_basis": "coordinator assignment" if "rater_id" not in r1 else "export rater_id",
        "reviewers": reviewers,
        "patterns": [
            dict(category=c, ai_prefill=ai, R1=a, R2=b, R3=d, count=n) for (c, ai, a, b, d), n in sorted(counts.items())
        ],
        "disagreements": disagreements,
    }


def report(evidence: dict) -> str:
    clarification = json.loads(Path(__file__).with_name("assisted_review_clarification_20261204.json").read_text())
    source_hashes = {r["id"]: r["export_sha256"] for r in evidence["reviewers"]}
    cited_hashes = {rater: original["sha256"] for rater, original in clarification["original_exports"].items()}
    lines = [
        "# Assisted review and confirmation study",
        "",
        f"Frozen study `{evidence['study_id']}`.",
        "",
    ]
    if evidence["study_id"] == clarification["study_id"] and source_hashes == cited_hashes:
        lines.extend(
            [f"**Project author’s clarification ({clarification['recorded_on']}).** {clarification['statement']}", ""]
        )
    lines.extend(
        [
            "The exports record ChatGPT visual prefills for R1, including blanks. R2 and R3 received copies of R1’s completed answers. ChatGPT’s starting labels were separate from the SH17 detector predictions.",
            "All three reviewers confirmed 60 photographs and 180 final responses each: "
            f"{sum(r['confirmed_answers'] for r in evidence['reviewers'])} human-confirmed responses in total.",
            "Counts use only the recorded, confirmed human answers. Shared prefills may influence every assisted agreement below. Independent inter-annotator reliability and model accuracy cannot be estimated from these returns. Confirmation timestamps establish presence only; active review time was not measured.",
            "",
            "## Confirmations",
            "",
            "| Reviewer | Confirmed photos | Confirmed answers | Photos with a fill or change |",
            "|---|---:|---:|---:|",
        ]
    )
    for row in evidence["reviewers"]:
        lines.append(
            f"| {row['id']} | {row['confirmed_photos']}/60 | {row['confirmed_answers']}/180 | {row['changed_photos']}/60 |"
        )
    patterns = evidence["patterns"]
    lines.extend(
        [
            "",
            "## Changes from prefills",
            "",
            "| Reviewer | Prefill source | Blank filled | Existing label corrected | Unchanged | Total questions |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for rater in RATERS:
        source = "ai_prefill" if rater == "R1" else "R1"
        blank = sum(p["count"] for p in patterns if p[source] == "blank")
        changed = sum(p["count"] for p in patterns if p[source] != "blank" and p[source] != p[rater])
        same = sum(p["count"] for p in patterns if p[source] == p[rater])
        lines.append(
            f"| {rater} | {'AI' if rater == 'R1' else 'R1'} | {blank} | {changed} | {same} | {blank + changed + same} |"
        )
    lines.extend(
        [
            "",
            "## Assisted agreement by question",
            "",
            "Each fraction counts exact matches across all four allowed labels. The three pair columns count answers on which that pair agreed. Each question belongs to one photo and one PPE category.",
            "",
            "| Category | All three agree | Any disagreement | R1–R2 | R1–R3 | R2–R3 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for category in (None, *HAZARDS):
        rows = [p for p in patterns if category is None or p["category"] == category]
        total = sum(p["count"] for p in rows)
        all_three = sum(p["count"] for p in rows if p["R1"] == p["R2"] == p["R3"])
        pairs = [sum(p["count"] for p in rows if p[a] == p[b]) for a, b in (("R1", "R2"), ("R1", "R3"), ("R2", "R3"))]
        cols = " | ".join(f"{n}/{total}" for n in (all_three, total - all_three, *pairs))
        lines.append(f"| {NAMES.get(category, 'All questions')} | {cols} |")
    lines.extend(
        [
            "",
            "## Confirmed labels",
            "",
            "| Reviewer | Category | Yes | No | Uncertain | Not assessable | Total |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for rater in RATERS:
        for category in (None, *HAZARDS):
            labels = Counter()
            for p in patterns:
                if category is None or category == p["category"]:
                    labels[p[rater]] += p["count"]
            cols = " | ".join(str(labels[label]) for label in LABELS)
            lines.append(f"| {rater} | {NAMES.get(category, 'All questions')} | {cols} | {labels.total()} |")
    diff = evidence["disagreements"]
    photos = len({d["photo"] for d in diff})
    lines.extend(
        [
            "",
            "## Photos with disagreement",
            "",
            f"At least one answer differed on {photos}/60 photos. All three reviewers matched on all three questions for {60 - photos}/60 photos.",
            "",
            "| Frozen photo ID | Question | R1 | R2 | R3 |",
            "|---|---|---|---|---|",
        ]
    )
    for row in diff:
        lines.append(f"| {row['photo']} | {NAMES[row['category']]} | {row['R1']} | {row['R2']} | {row['R3']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("import", help="Validate private exports and write public evidence to a new directory")
    for rater in RATERS:
        ingest.add_argument(f"--{rater.lower()}", type=Path, required=True)
    ingest.add_argument("--out", type=Path, required=True)
    render = commands.add_parser("summary", help="Render tables from the published pseudonymous evidence")
    render.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "summary":
            sys.stdout.write(report(read_export(args.evidence)[0]))
            return
        exports = [read_export(path) for path in (args.r1, args.r2, args.r3)]
        evidence = analyse(exports, MANIFEST)
        text = report(evidence)
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        (args.out / "summary.md").write_text(text, encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
