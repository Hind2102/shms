"""Build a blinded three-rater study and score completed independent CSV exports.

This is a new human-label audit of previously evaluated SH17 images, NOT a fresh
model-selection test. Predictions are frozen before annotation and never embedded
in the reviewer file. No evaluation result is produced until all three CSVs exist.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import random
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps

from .metrics import binary_metrics, bootstrap_ci, wilson_ci
from .sh17 import find_layout

HERE = Path(__file__).resolve().parent
HAZARDS = ("no_hard_hat", "no_eye_protection", "no_gloves")
LABELS = ("yes", "no", "uncertain", "not_assessable")
RATERS = {"R1", "R2", "R3"}
QUESTIONS = {
    "no_hard_hat": "Is at least one clearly visible head without a hard hat?",
    "no_eye_protection": "Are at least one person's clearly visible eyes without glasses or a face shield?",
    "no_gloves": "Is at least one clearly visible hand without a glove?",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _unexposed_pool(images: Path, pool: list[str], audit_names: set[str], prior_file: Path) -> tuple[list[str], dict]:
    """Exclude known exposures and byte-identical copies before the random draw."""
    prior = json.loads(prior_file.read_text())
    prior_items = prior["items"]
    available = set(pool) | audit_names
    if not prior_items or any(item["source_image"] not in available for item in prior_items):
        raise ValueError("Prior study items must identify images in the held-out manifest")
    seen = {digest(images / name) for name in audit_names}
    for item in prior_items:
        if digest(images / item["source_image"]) != item["source_sha256"]:
            raise ValueError("A prior study image does not match its frozen hash")
        seen.add(item["source_sha256"])
    eligible = []
    for name in pool:
        fingerprint = digest(images / name)
        if fingerprint not in seen:
            eligible.append(name)
            seen.add(fingerprint)
    return eligible, {
        "excluded_study_id": prior["study_id"],
        "excluded_study_manifest_sha256": digest(prior_file),
        "excluded_study_images": len(prior_items),
        "excluded_author_audit_images": len(audit_names),
    }


def build(root: Path, out: Path, count: int = 60, seed: int = 20261203, exclude_study: Path | None = None) -> Path:
    if count < 2:
        raise ValueError("Use at least two images")
    if (out / "coordinator_manifest.json").exists():
        raise ValueError("A frozen study already exists here; use a new output directory")
    manifest = HERE / "data/sh17_test_manifest.csv"
    audit = HERE / "data/label_audit_results.csv"
    prediction_file = HERE / "results/yolo_sh17_yolo9e/predictions.jsonl"
    predictions = {p["image"]: p for p in map(json.loads, prediction_file.read_text().splitlines())}
    previously_seen = {r["image"] for r in read_csv(audit)}
    pool = sorted(
        r["image"] for r in read_csv(manifest) if r["image"] not in previously_seen and r.get("near_dup_train") != "1"
    )
    layout = find_layout(root)
    sampling = "Uniform random without replacement; excludes previous author audit and flagged train near-duplicates"
    exclusions = {}
    if exclude_study is not None:
        pool, exclusions = _unexposed_pool(layout.images, pool, previously_seen, exclude_study)
        sampling += "; excludes prior study images and byte-identical copies before sampling"
    selected = random.Random(seed).sample(pool, count)
    public, private = [], []
    for index, name in enumerate(selected, 1):
        path = layout.images / name
        image_id = f"photo_{index:03d}"
        with Image.open(path) as original:
            picture = ImageOps.exif_transpose(original).convert("RGB")
            # Keep enough detail for eye/hand review; zoom uses this same image.
            picture.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            picture.save(buf, format="JPEG", quality=92)
        public.append({"id": image_id, "src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
        prediction = predictions[name]
        private.append(
            {
                "id": image_id,
                "source_image": name,
                "source_sha256": digest(path),
                "review_jpeg_sha256": hashlib.sha256(buf.getvalue()).hexdigest(),
                "prediction": {h: h in prediction["codes"] for h in HAZARDS},
                "prediction_error": prediction.get("error"),
            }
        )
    identity = hashlib.sha256(json.dumps(private, sort_keys=True).encode()).hexdigest()[:12]
    study_id = f"shms-3rater-{seed}-{identity}"
    study = {"study_id": study_id, "questions": QUESTIONS, "items": public}
    source = (HERE / "templates/blind_review.html").read_text()
    if source.count("__STUDY__") != 1:
        raise ValueError("Reviewer template must have one study placeholder")
    html = source.replace("__STUDY__", json.dumps(study).replace("<", "\\u003c"))
    attribution = (
        "Photos: SH17 dataset, Ahmad &amp; Rahimi (2024), CC BY-NC-SA 4.0. "
        "Resized and metadata removed for academic review. "
        '<a href="https://github.com/ahmadmughees/SH17dataset">Dataset and original source credits</a>. '
        "Image-to-source mapping is retained by the coordinator to keep this review blinded."
    )
    html = html.replace("Offline study form ·", attribution + "<br>Offline study form ·")
    if exclude_study is not None:
        html = html.replace(">Independent image review<", ">Proposed independent image review<")
    out.mkdir(parents=True, exist_ok=True)
    reviewer_file = out / "SHMS_Independent_Review.html"
    reviewer_file.write_text(html, encoding="utf-8")
    write_json(
        out / "coordinator_manifest.json",
        {
            "study_id": study_id,
            "seed": seed,
            "sample_size": count,
            "eligible_pool": len(pool),
            "sampling": sampling,
            **exclusions,
            "manifest_sha256": digest(manifest),
            "predictions_sha256": digest(prediction_file),
            "review_file_sha256": digest(reviewer_file),
            "questions": QUESTIONS,
            "limitations": "Previously evaluated SH17 images; independent human-label audit, not untouched external validation. Visual absence is not a legal PPE-compliance determination.",
            "items": private,
        },
    )
    instructions = (
        "SHMS INDEPENDENT PHOTO REVIEW\n\n"
        "1. Send ONLY SHMS_Independent_Review.html and this instruction file to reviewers.\n"
        "2. Assign Hind R1, the second reviewer R2, and the third R3. Use separate devices or browser profiles.\n"
        "3. Open the HTML file in Chrome, Edge or Safari on a laptop. No login or upload is needed.\n"
        "4. Read the definitions. Review all photos independently, without model outputs or discussion.\n"
        "5. Choose Yes, No, Uncertain or Not assessable for each of the three visible observations.\n"
        "6. Enlarge photos when necessary. Do not infer the required PPE or the chemical/process hazard.\n"
        "7. Confirm the independence declaration, then download final CSV and send it to Hind.\n"
        "8. Keep a backup. Returning in the same browser normally restores your answers.\n\n"
        "Allow approximately 15–25 minutes. Do not open coordinator_manifest.json before reviewing.\n"
        "There are no correct answers supplied by this form. Uncertainty is a valid answer.\n"
    )
    if exclude_study is not None:
        instructions = (
            f"PROPOSED SUPPLEMENTARY PROTOCOL\nStudy {study_id}\n\n"
            "Wait for Hind and the professor to agree to this protocol and confirm reviewer eligibility. "
            "Before viewing any photos, tell the coordinator if you have seen this sample, "
            "its source labels, model outputs or another reviewer's responses. If you recognise a photo "
            "during review, pause and contact the coordinator before submitting.\n\n"
            "After approval the coordinator assigns R1, R2 and R3 to three distinct eligible people. "
            "Use a separate browser profile or blank PDF copy. Complete ONE format per person. "
            "Each photo asks separately about a visible head without a hard hat, eyes without glasses "
            "or a face shield, and a hand without a glove. Zoom when needed. Use Yes, No, Uncertain or "
            "Not assessable in the HTML, or Y, N, U or X respectively in the PDF. Work alone with no AI, "
            "prefilled answers or discussion. Answer only what is visible.\n\n"
            "If you personally completed the review independently, confirm the declaration, then download "
            "your CSV or save the PDF. Reopen the file to confirm your entries and return it privately "
            "to the coordinator. Do not send a second submission from the other format.\n\n"
            "Preparation of these blank forms supplies no ratings, agreement, accuracy or reporter acceptance results.\n"
            "Photos: SH17, Ahmad and Rahimi (2024), CC BY-NC-SA 4.0. Copies resized and metadata removed.\n"
            "Source and credits: https://github.com/ahmadmughees/SH17dataset\n"
        )
    (out / "REVIEWER_INSTRUCTIONS.txt").write_text(instructions, encoding="utf-8")
    return reviewer_file


def fleiss_kappa(ratings: list[list[str]]) -> dict:
    """Three-rater agreement on all four labels; undefined when chance agreement is 1."""
    if not ratings or any(len(r) != 3 or any(x not in LABELS for x in r) for r in ratings):
        raise ValueError("Each image requires three valid ratings")
    n = len(ratings)
    counts = [Counter(r) for r in ratings]
    observed = sum(sum(c * (c - 1) for c in row.values()) / 6 for row in counts) / n
    chance = sum((sum(row.get(label, 0) for row in counts) / (3 * n)) ** 2 for label in LABELS)
    unanimous = sum(len(row) == 1 for row in counts)
    return {
        "fleiss_kappa": (observed - chance) / (1 - chance) if chance < 1 else None,
        "pairwise_agreement": observed,
        "chance_agreement": chance,
        "unanimous_images": unanimous,
        "unanimous_fraction": unanimous / n,
        "unanimous_ci95": wilson_ci(unanimous, n),
    }


def load_reviews(manifest: dict, files: list[Path]) -> dict[str, dict[tuple[str, str], str]]:
    if len(files) != 3:
        raise ValueError("Provide exactly three independent reviewer CSVs")
    expected = {(item["id"], h) for item in manifest["items"] for h in HAZARDS}
    raters = {}
    for path in files:
        rows = read_csv(path)
        identities = {r.get("rater_id") for r in rows}
        if len(identities) != 1 or not identities <= RATERS:
            raise ValueError("Each CSV must contain one reviewer ID: R1, R2 or R3")
        rater = identities.pop()
        if rater in raters:
            raise ValueError("Three distinct reviewers are required")
        answers = {}
        for row in rows:
            if row.get("study_id") != manifest["study_id"]:
                raise ValueError("CSV belongs to a different study")
            if row.get("independent_review", "").lower() not in {"true", "1", "yes"}:
                raise ValueError("The reviewer must declare independent review")
            key = (row.get("image_id"), row.get("hazard"))
            if key in answers or key not in expected or row.get("label") not in LABELS:
                raise ValueError("Duplicate, unexpected or invalid annotation")
            answers[key] = row["label"]
        if set(answers) != expected:
            raise ValueError("Every image and question must be answered, including uncertain ones")
        raters[rater] = answers
    return raters


def score(manifest: dict, files: list[Path]) -> dict:
    raters = load_reviews(manifest, files)
    results = {}
    for hazard in HAZARDS:
        ratings = [[raters[r][(item["id"], hazard)] for r in sorted(raters)] for item in manifest["items"]]
        truth, predicted, ambiguous, failures = [], [], [], []
        consensus = []
        for item, labels in zip(manifest["items"], ratings, strict=True):
            counts = Counter(labels)
            answer = "yes" if counts["yes"] >= 2 else "no" if counts["no"] >= 2 else None
            consensus.append({"image_id": item["id"], "label": answer, "ratings": labels})
            if answer is None:
                ambiguous.append(item["id"])
            elif item.get("prediction_error"):
                failures.append(item["id"])
            else:
                truth.append(answer == "yes")
                predicted.append(item["prediction"][hazard])
        metrics = binary_metrics(truth, predicted)
        for key in ("precision", "recall", "specificity", "f1"):
            metrics[key + "_ci95"] = bootstrap_ci(truth, predicted, key)
        results[hazard] = {
            "agreement": fleiss_kappa(ratings),
            "model_vs_majority": metrics,
            "excluded_ambiguous": ambiguous,
            "excluded_inference_errors": failures,
            "binary_coverage": len(truth) / len(ratings),
            "consensus": consensus,
        }
    return {
        "study_id": manifest["study_id"],
        "images": len(manifest["items"]),
        "reviewers": sorted(raters),
        "review_file_hashes": {path.name: digest(path) for path in files},
        "limitations": manifest.get("limitations"),
        "method": "Four-label Fleiss kappa across all images. Binary reference requires >=2 yes or >=2 no; ambiguous images and inference errors are reported separately. Bootstrap intervals resample scored images; no thresholds tuned on these labels.",
        "hazards": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build")
    make.add_argument("--root", type=Path, required=True)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--count", type=int, default=60)
    make.add_argument("--seed", type=int, default=20261203)
    make.add_argument("--exclude-study", type=Path, help="Prior coordinator manifest whose photos must be excluded")
    evaluate = sub.add_parser("score")
    evaluate.add_argument("--manifest", type=Path, required=True)
    evaluate.add_argument("--reviews", type=Path, nargs=3, required=True)
    evaluate.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "build":
        print(build(args.root, args.out, args.count, args.seed, args.exclude_study))
    else:
        result = score(json.loads(args.manifest.read_text()), args.reviews)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.out, result)
        print(f"Scored {result['images']} images and 3 independent reviewers: {args.out}")


if __name__ == "__main__":
    main()
