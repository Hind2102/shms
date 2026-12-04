# Site Hazard Management System (SHMS)

Hind Alhmoudi

## Abstract

The Site Hazard Management System links a photo observation to equipment, an accountable owner and an independently verified closure. Workers assess risk and can correct local detector suggestions. Synthetic refinery records support reproducible testing. On 1,620 SH17 images, the released PPE checks achieved precision of 0.959–0.965 against object-derived labels. External hard-hat precision fell to 0.281 on 5,000 images. The system therefore retains manual reporting and human review.

## 1. Motivation and objectives

Removing a reported obstruction requires an accountable owner, evidence of the repair and an independent verifier. Managers need to trace figures to cases. Investigators can consult verified actions when assessing a new case.

The proposal called for photo assistance, risk scoring and a dashboard. SHMS evaluates three PPE checks and accepts physical conditions manually. Workers assess likelihood because report counts lack an exposure denominator. Verification, reopening and equipment history extend the proposal.

## 2. Architecture and implementation

FastAPI serves HTML and a token-authenticated API. SQLite commits case state, verification fields, revision and audit event together. Stale reviewers must reload. A fingerprint of the original photo and fields identifies retries after equipment corrections. Alembic versions the schema. SHMS reads capture time and GPS before resizing. Reporters can correct observations, leave missing metadata unknown and continue manually if inference fails.

Photo feedback records the original output, initial suggestion, current eligibility and operator’s selection. Historical displays can be unknown. A different supervisor approves, corrects or rejects each label. A private export groups approved labels, metadata-stripped photos and provenance. Conflicting approvals quarantine that photo and question for human adjudication. Label review collects future training examples and preserves case status.

All four roles can report against 130 mapped assets or scan an equipment label. Owners plan actions, supervisors verify closures and managers review trends. Cases retain controls, evidence and residual risk. Reopening removes a case from the verified library. The dashboard separates receipts, period-end backlog and verification events.

## 3. Testing, evaluation and results

The Python suite covers migrations, competing decisions, retries after equipment corrections, permissions and export quarantine. Separate sessions exercise stale approvals after a case reopens. HTTP and Chromium checks follow a report through rejection, verification, reopening and feedback export. Independent case reconciliation checked date boundaries, carry-in and linked records. Synthetic operational records exercise the software; model evaluation uses separate image datasets.

SH17 contains annotated PPE items and body parts. The image-level reference labels are derived using geometric rules; they are not independent human judgments about safe work. The table reports historical YOLOv9e results at the fixed 0.35 operating threshold. The earlier measured detector p95 was 0.15 seconds per image. That timing excludes the reporting and confirmation workflow.

| Image-level check | Precision | Recall | Specificity |
|---|---:|---:|---:|
| Hard hat, SH17 | 0.964 | 0.968 | 0.887 |
| Eyes/face, SH17 | 0.959 | 0.957 | 0.934 |
| Gloves, SH17 | 0.965 | 0.957 | 0.885 |
| Hard hat, independent set | 0.281 | 0.977 | 0.445 |

External hard-hat precision missed the 0.80 target. False alarms were common on the independent, lower-resolution images. Eyes and gloves lack external validation. The selected model and release decisions used held-out comparisons; the specificity criterion followed initial results. The vision-language prompt was revised after seeing the first prompt fail on test photos. Reusing the test split for these decisions limits estimates of generalisation. No detected file or near-duplicate overlap spanned the SH17 splits, but 1,487 of 1,620 test images shared a photographer with training. Pretraining overlap remains unknown.

The proposal’s target of 80% actual reporters accepting a suggestion remains unmeasured. The 97.2% simulation and shared-prefill reviews cannot measure it. The author’s earlier 100-photo audit found agreement of 81% for hard hats, 61% for eyes/face and 86% for gloves. The experimental spill model missed all five water-positive images in an external challenge with no dry controls. It remains disabled by default. Reviewing a floor-liquid label establishes neither chemical identity nor improved detector accuracy.

Hind Alhmoudi, the project author, states that she (R1) and two safety supervisors at her company (R2 and R3) each personally assessed the photographs, made their own manual judgements and confirmed every final response. She explains that the electronic forms were prefilled to save time. All three reviewers confirmed 60 photographs and 180 final responses each: 540 human-confirmed responses in total. R1 filled 26 blanks and corrected 2/154 ChatGPT suggestions. R2 and R3 changed 5/180 and 2/180 of R1’s prefilled answers. All three agreed on 175/180 questions (hard hat 59/60, eyes 56/60, gloves 60/60). Five answers differed across four photos. None selected “uncertain”. “Not assessable” counts were 20, 17 and 18 for R1–R3. Shared prefills limit agreement estimates. Blinded independence and detector accuracy remain unestablished by this study.

## 4. Deliverables, setup and use

Repository: https://github.com/Hind2102/shms

The source ZIP includes the application, migrations, tests, sample photos, evaluation scripts and results. AI Monitoring opens Photo feedback. Normal-mode supervisors review and export examples there. The persona walkthrough and management view provide read access. The accompanying verification record identifies the source commit, archive checksum and commands used. Model weights and full image datasets are obtained separately under the terms documented in the README. The repository includes the assisted-review tables and pseudonymous evidence. The original blinded protocol and its blank form are preserved separately.

Use Python 3.11 or newer. In a virtual environment install the project with the dev and yolo extras plus matplotlib. Run `python scripts/download_models.py --all` for the documented weights. Start `python scripts/start_review.py` from the project root and open http://127.0.0.1:8766/welcome. The loopback walkthrough supplies a role selector and its own persistent synthetic history of 644 cases. Normal operation uses signed sessions for pages and bearer tokens for the API. On a fresh database the normal seed has 254 cases. Existing databases require a backup before `alembic upgrade head`.

The walkthrough selects local YOLOv9e when its weights exist and labels mock suggestions otherwise. Paid services are unnecessary. The optional Ollama backend requires a local service and model download. Use authenticated normal mode at a reachable address for phone labels; a loopback label demonstrates the flow on one device. The equipment coordinates and GPS fixture are illustrative. Actual refinery positioning and physical phone scanning remain unverified.

## 5. Conclusion

SHMS demonstrates a reproducible path from an equipment observation to a verified control and a visible history if the problem returns. Its management views distinguish confirmed reports, period-end backlog and verification events. Drill-down links preserve the selected cohort. Its largest empirical limitation is the gap between in-dataset PPE performance and external hard-hat precision. Refinery validation, human review of the synthetic scenarios and the independent annotations remain necessary before drawing broader conclusions.

Sources: H. M. Ahmad and A. Rahimi, SH17 (2024); ADPHC, Process of Risk Management, v4.0 (2024). Dataset terms, source links, operating thresholds and historical evaluation outputs are documented in the submitted repository.
