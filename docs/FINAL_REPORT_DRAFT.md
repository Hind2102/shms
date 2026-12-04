# Site Hazard Management System (SHMS)

Hind Alhmoudi

## Abstract

The Site Hazard Management System links a photo observation to equipment, an accountable owner and an independently verified closure. Workers assess risk and can correct local detector suggestions. Synthetic refinery records support reproducible testing. On 1,620 SH17 images, the released PPE checks achieved precision of 0.959–0.965 against object-derived labels. External hard-hat precision fell to 0.281 on 5,000 images. The system therefore retains manual reporting and human review.

## 1. Motivation and objectives

A photograph records an obstruction. Removing it requires an owner, evidence of corrective action and a second person to verify it. Managers need to trace a dashboard figure to the underlying cases. An investigator can consult previous verified actions and assess their suitability for a new case.

The proposal combined photo assistance, risk scoring and a dashboard. The implementation limits evaluated detection to three PPE checks and supports manual physical-condition reports. Human assessment replaced report frequency as the basis for likelihood because counts lack an exposure denominator. Independent closure verification, reopening and equipment history extend the original proposal.

## 2. Architecture and implementation

FastAPI serves HTML and a token-authenticated JSON API. Shared workflow services check actor, case state and evidence before committing SQLAlchemy records to SQLite. An event history supports retrospective status queries. Alembic versions the schema. Upload validation and image re-encoding protect the photo store; SHMS reads original capture time and GPS before resizing. The reporter can correct an observation, leave missing metadata unknown and continue manually if inference fails.

Photo feedback preserves the original model evidence and the operator’s label for one question on one photo. A different signed-in safety supervisor can correct, approve or reject it. Each decision has a revision and a verified image reference. A private export groups approved binary labels with metadata-stripped photos and provenance. This collects examples for future training. The model and hazard status remain under separate controls.

Employees track reports, owners plan actions, supervisors verify closures and managers review trends. All four workspaces share a map of 130 assets in 16 areas. An asset or its QR label opens the report form. Cases retain immediate and permanent controls, evidence and residual risk. Reopening removes a case from the examples library. The dashboard distinguishes reports received, outstanding cases at period end and verified closures.

## 3. Testing, evaluation and results

The Python suite covers migrations, case transitions, permissions, historical queries and photo labels. It checks that disabled, failed, mock and unknown executions cannot count as model misses. Export tests match reviewed labels to image checksums and exclude uncertain or unapproved answers. JavaScript tests exercise filters, maps and review forms. A separate HTTP walkthrough starts a temporary server and exercises real upload, correction, assignment, rejection, independent closure and reopening. It checks GPS precedence and follows the case into the equipment history, dashboard and examples library. A fresh extracted source tree checks packaging independently of the development checkout.

SH17 contains annotated PPE items and body parts. The image-level reference labels are derived using geometric rules; they are not independent human judgments about safe work. The table reports historical YOLOv9e results at the fixed 0.35 operating threshold. The earlier measured detector p95 was 0.15 seconds per image. That timing excludes the reporting and confirmation workflow.

| Image-level check | Precision | Recall | Specificity |
|---|---:|---:|---:|
| Hard hat, SH17 | 0.964 | 0.968 | 0.887 |
| Eyes/face, SH17 | 0.959 | 0.957 | 0.934 |
| Gloves, SH17 | 0.965 | 0.957 | 0.885 |
| Hard hat, independent set | 0.281 | 0.977 | 0.445 |

External hard-hat precision missed the 0.80 target. False alarms were common on the independent, lower-resolution images. Eyes and gloves lack external validation. The selected model and release decisions used held-out comparisons; the specificity criterion followed initial results. The vision-language prompt was revised after seeing the first prompt fail on test photos. Reusing the test split for these decisions limits estimates of generalisation. No measured file or near-duplicate overlap was found across SH17 splits; pretraining overlap is unknown.

The simulated suggestion-acceptance rate of 97.2% is a rule-based calculation, not a user study. The author’s earlier 100-photo audit found agreement of 81% for hard hats, 61% for eyes/face and 86% for gloves. The experimental spill model missed all five water-positive images in an external challenge with no dry controls. It remains disabled by default. Reviewing a floor-liquid label establishes neither chemical identity nor improved detector accuracy.

In a supplementary assisted study, each reviewer confirmed 60 photos and answered 180 PPE questions. R1 filled 26 blanks in the ChatGPT visual prefills and corrected 2 of 154 supplied labels. R2 and R3 then separately reviewed R1’s completed answers, changing 5/180 and 2/180 respectively. All three matched on 175/180 questions, including 59/60 hard-hat, 56/60 eye-protection and 60/60 glove judgments. Five answers differed across four photos. None selected “uncertain”. R1, R2 and R3 selected “not assessable” 20, 17 and 18 times respectively. Shared prefills may inflate assisted agreement. Independent inter-annotator reliability remains unestablished, and these answers cannot measure detector accuracy.

## 4. Deliverables, setup and use

Repository: https://github.com/Hind2102/shms

The source ZIP includes the application, migrations, tests, sample photos, evaluation scripts and results. AI Monitoring opens Photo feedback. Normal-mode supervisors review and export examples there. The persona walkthrough and management view provide read access. The accompanying verification record identifies the source commit, archive checksum and commands used. Model weights and full image datasets are obtained separately under the terms documented in the README. The repository includes the assisted-review tables and pseudonymous evidence. The original blinded protocol and its blank form are preserved separately.

Use Python 3.11 or newer. In a virtual environment install the project with the dev and yolo extras plus matplotlib. Run python scripts/download_models.py --all for the documented weights. Start python scripts/start_review.py from the project root and open http://127.0.0.1:8766/welcome. The loopback walkthrough supplies a role selector and its own persistent synthetic history of 644 cases. Normal operation uses signed sessions for pages and bearer tokens for the API. On a fresh database the normal seed has 254 cases. Existing databases require a backup before alembic upgrade head.

The walkthrough selects local YOLOv9e when its weights exist and labels mock suggestions otherwise. Paid services are unnecessary. The optional Ollama backend requires a local service and model download. Use authenticated normal mode at a reachable address for phone labels; a loopback label demonstrates the flow on one device. The equipment coordinates and GPS fixture are illustrative. Actual refinery positioning and physical phone scanning remain unverified.

## 5. Conclusion

SHMS demonstrates a reproducible path from an equipment observation to a verified control and a visible history if the problem returns. Its management views retain the time and population behind each count. Its largest empirical limitation is the gap between in-dataset PPE performance and external hard-hat precision. Refinery validation, human review of the synthetic scenarios and the independent annotations remain necessary before drawing broader conclusions.

Sources: H. M. Ahmad and A. Rahimi, SH17 (2024); ADPHC, Process of Risk Management, v4.0 (2024). Dataset terms, source links, operating thresholds and historical evaluation outputs are documented in the submitted repository.
