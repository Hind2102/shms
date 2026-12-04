# Independent three-reviewer study

Status: **prepared; no independent returns**. Hind Alhmoudi states that she and two safety supervisors at her company personally assessed the earlier 60-photo sample and confirmed their final judgements. Its files record 540 human-confirmed responses and the starting labels shown to each reviewer. [Author clarification](../evaluation/assisted_review_clarification_20261204.json). Shared prefills make those returns ineligible for this protocol. Its scorer and study materials remain available separately. [Assisted results](../evaluation/results/assisted_review_20261204/summary.md).

## For Hind and the reviewers

Share only `SHMS_Independent_Review.html` and `REVIEWER_INSTRUCTIONS.txt` from the reviewer pack. Hind uses **R1**; assign the other two people **R2** and **R3**. Each person opens the same HTML file on a laptop, reads the definitions, labels all 60 photos independently, confirms the declaration and downloads their CSV. Allow approximately 15–25 minutes. Do not discuss individual photos or inspect model outputs before submitting. Use separate devices or browser profiles.

Each photo has three visual questions: a visible head without a hard hat, visible eyes without glasses/face shield, and a visible hand without gloves. Answers are **yes**, **no**, **uncertain**, or **not assessable**. These describe appearance; they do not establish the task's legal PPE requirements, item suitability or a refinery hazard. Enlarge the photo before judging small details. Uncertainty is a valid response.

## Frozen sampling and prediction protocol

The generator uniformly samples 60 images without replacement from the committed SH17 test manifest using seed `20261203`. It excludes the previous 100-image author audit and flagged near-duplicates of training images. It does not select images by model success, confidence or class. The coordinator manifest records source image hashes, reviewer-image hashes, model prediction-file hash and reviewer HTML hash. Display copies are JPEGs with the longest dimension limited to 1600 pixels; resizing can affect small details and is a study limitation.

The model is the already evaluated YOLOv9e pipeline at its fixed operating threshold. Its predictions are frozen before review. The review HTML contains no original filenames, dataset labels, model outputs or boxes. The coordinator manifest must not be sent to annotators before they finish.

These SH17 images were **previously used in model evaluation**. This is a new blinded human-label audit, not a fresh untouched model-selection test or external refinery validation. The new results must be reported alongside the existing external helmet failure, not used to tune thresholds and then claimed as an independent test. Rater IDs and declarations support the protocol but software cannot establish that three different humans actually participated; the author records that fact and reviewer background separately with consent.

## Reproduce and score

Install the project and dev dependencies as in the README; no AI inference or paid API is required for this study. Obtain SH17 through the README's data instructions.

```bash
python -m evaluation.independent_review build \
  --root /path/to/sh17 --out review/new_study --count 60 --seed 20261203
python -m evaluation.independent_review score \
  --manifest review/three_rater_20261203/coordinator_manifest.json \
  --reviews /path/to/R1.csv /path/to/R2.csv /path/to/R3.csv \
  --out evaluation/results/independent_review_20261203.json
pytest tests/test_independent_review.py
# Optional developer check (Node.js required):
node tests/frontend/blind_review.cjs
```

Use the frozen manifest corresponding to the exact review file distributed. A new generator run must use an empty output directory, and must not replace an ongoing study. The HTML is deliberately excluded from Git because it embeds about 29 MB of images; the generator, template and small coordinator manifest are versioned. The dataset authors identify SH17 as CC BY-NC-SA 4.0; preserve its attribution and source licensing when sharing study images. Source: <https://github.com/ahmadmughees/SH17dataset>.

## Evaluation method

The scorer requires three complete, distinct reviewer IDs for the same study. It rejects duplicate records, missing observations, invalid labels and missing independence declarations. It calculates per-hazard **Fleiss' kappa across all four labels**, pairwise agreement, unanimous agreement and its Wilson interval. Kappa is undefined when every label falls into one category; it is reported as null, not perfect reliability.

For comparison with the frozen model, a binary reference requires at least two **yes** or two **no** votes. Other combinations remain unresolved; exclusions and coverage are reported. Precision, recall, specificity, F1, confusion counts and image-bootstrap 95% intervals are computed on the assessable consensus subset. Inference errors are reported separately. This avoids turning uncertainty into a negative label. Report class support and wide intervals explicitly: 60 photos may contain few negative examples, so high precision/recall alone is insufficient.

Do not fill in results or describe the reviewers' agreement until the real CSVs have been received and scored.

## Fillable PDF option (same frozen study)

Hind requested a PDF for herself and two safety supervisors. `scripts/export_independent_review_pdf.py` exports the exact existing review JPEGs in the same order, checking their hashes against the frozen coordinator manifest. It produces 61 pages (instructions + 60 photos) with 184 fields: reviewer ID, role, date, independence declaration and 180 answers. No model outputs or source filenames are included. Use R1/R2/R3; enter Y/N/U/X for the existing four labels, save the PDF, reopen to check the fields, and return independently.

```bash
python scripts/export_independent_review_pdf.py --out SHMS_Independent_Photo_Review.pdf
# Optional PDF-reader dependency; not required to run SHMS:
python -m pip install 'pypdf>=5,<7'
python -m evaluation.import_review_pdf SHMS_R1.pdf \
  --manifest review/three_rater_20261203/coordinator_manifest.json --out R1.csv
# Repeat for R2 and R3, then use the existing score command above.
```

The importer rejects missing answers and missing independence declarations, checks the study identifier, and refuses to overwrite an existing CSV. Handwritten/flattened annotations need faithful transcription and reviewer confirmation; never infer an answer from a photo. Retain the returned PDFs as the source records. This is the same human-label audit of previously evaluated SH17 images, not new independent refinery validation.

## Proposed supplementary sample, 4 December 2026

The coordinator prepared a separate set of **blank** forms for 60 photos. The proposed study ID is `shms-3rater-20261204-5374b060130c`. Seed `20261204` was fixed before drawing. The sampling pool excludes the original 60-photo study, the earlier 100-photo author audit, identical source files, and images flagged as near-duplicates of training images. Selection uses neither predictions nor human answers. The photos still come from the previously evaluated SH17 test split. These exclusions address documented sample exposure. Other prior exposure and near-duplicate scenes remain possible.

**Hind and the professor must agree on use of this proposed protocol and confirm reviewer eligibility before distribution.** The coordinator assigns R1/R2/R3 to three distinct people who can review this new sample independently. Record eligibility and relevant background privately with consent. If someone recognises a photo or has seen these items' answers or outputs, pause to resolve eligibility before proceeding. Give each eligible reviewer only the blank reviewer form and instructions. Keep the coordinator manifest, predictions and other reviewers’ returns private. Each reviewer completes one format, HTML or PDF. The coordinator retains the original returned files, verifies the study ID and independently completed declarations, and uses the existing scorer only after three complete eligible returns. This proposal has no returns or measured outcomes. Reporter acceptance requires a separate observation of real reporting decisions.

To reproduce the proposed pack in a fresh private directory, run:

```bash
python -m evaluation.independent_review build --root /path/to/sh17 \
  --out /path/to/private/new-blind-coordinator --count 60 --seed 20261204 \
  --exclude-study review/three_rater_20261203/coordinator_manifest.json
python scripts/export_independent_review_pdf.py --pack /path/to/private/new-blind-coordinator \
  --out /path/to/proposed-blank/Proposed_Independent_Photo_Review.pdf
```

The build verifies the prior source-image hashes, freezes the new selection and records its source and display hashes and cached prediction-file hash. The PDF exporter checks every embedded image against that manifest. SHA-256 hashes and the study ID identify the exact blank form distributed. This build uses the cached predictions from the existing model evaluation.
