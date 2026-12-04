# Site Hazard Management System (SHMS)

Hind Alhmoudi

## Abstract

The Site Hazard Management System links a refinery observation to a piece of equipment, a responsible owner and an independently verified decision. A local photo detector can suggest a protection gap; the reporter supplies the assessment. A synthetic refinery makes this workflow reproducible without using company records. On 1,620 SH17 images, the released YOLOv9e checks achieved precision of 0.959–0.965 against labels derived from annotated objects. On 5,000 independent images, hard-hat precision fell to 0.281. The software therefore retains manual reporting and human confirmation. The strongest deliverable is the traceable reporting workflow; the image results support a much narrower claim.

## 1. Motivation and objectives

A photograph records an obstruction, but leaves responsibility for removing it unresolved. Employees report observations, area owners record controls and assign permanent work, and a second authorised person verifies the evidence. Managers can trace a period total back to its cases. Someone investigating a repeat can consult earlier verified closures and judge whether an action is relevant to the new circumstances.

The proposal combined photo assistance, risk scoring and a dashboard. The implemented detector covers three evaluated PPE checks. Employees report physical conditions by hand. Report frequency was replaced by human assessment of likelihood because a count has no exposure denominator. Independent closure verification, reopening and equipment-specific history were added to preserve accountability after the initial report.

## 2. Architecture and implementation

FastAPI serves HTML and a token-authenticated JSON API. Shared workflow services check actor, case state and evidence before committing SQLAlchemy records to SQLite. An event history supports retrospective status queries. Alembic versions the schema. Upload validation and image re-encoding protect the photo store; SHMS reads original capture time and GPS before resizing. The reporter can correct the observation and leave missing metadata unknown. Manual reporting continues if inference fails.

Employees track their reports, owners plan actions, supervisors verify closures and managers review trends. All four workspaces share an illustrated map of 130 assets in 16 areas. Overview signs disappear on close zoom. Selecting an asset or scanning its QR label opens its report form. Each case records immediate controls, permanent action, ownership, evidence and residual risk. A verifier can accept or reject completion. Reopening removes the case from the examples library. Management can trace reports received, unresolved cases at period end and verified closures to their records, including older unresolved cases.

## 3. Testing, evaluation and results

The Python suite covers database upgrades, state transitions, photo handling, authentication, role and object permissions, equipment selection and historical queries. JavaScript harnesses exercise filters, map geometry and reviewer-form behaviour. A separate HTTP walkthrough starts a temporary server and exercises real upload, correction, assignment, rejection, independent closure and reopening. It checks GPS precedence and follows the case into the equipment history, dashboard and examples library. A fresh extracted source tree checks packaging independently of the development checkout.

SH17 contains annotated PPE items and body parts. The image-level reference labels are derived using geometric rules; they are not independent human judgments about safe work. The table reports historical YOLOv9e results at the fixed 0.35 operating threshold. The earlier measured detector p95 was 0.15 seconds per image. That timing excludes the reporting and confirmation workflow.

| Image-level check | Precision | Recall | Specificity |
|---|---:|---:|---:|
| Hard hat, SH17 | 0.964 | 0.968 | 0.887 |
| Eyes/face, SH17 | 0.959 | 0.957 | 0.934 |
| Gloves, SH17 | 0.965 | 0.957 | 0.885 |
| Hard hat, independent set | 0.281 | 0.977 | 0.445 |

External hard-hat precision missed the 0.80 target. False alarms were common on the independent, lower-resolution images. Eyes and gloves lack external validation. The selected model and release decisions used held-out comparisons; the specificity criterion followed initial results. The vision-language prompt was revised after seeing the first prompt fail on test photos. Reusing the test split for these decisions limits estimates of generalisation. No measured file or near-duplicate overlap was found across SH17 splits; pretraining overlap is unknown.

The simulated suggestion-acceptance rate of 97.2% is a rule-based calculation, not a user study. The author’s earlier 100-photo audit found agreement of 81% for hard hats, 61% for eyes/face and 86% for gloves. The experimental spill model missed all five water-positive images in an external challenge with no dry controls. It remains disabled by default.

In a supplementary assisted study, each reviewer confirmed 60 photos and answered 180 PPE questions. R1 filled 26 blanks in the ChatGPT visual prefills and corrected 2 of 154 supplied labels. R2 and R3 then separately reviewed R1’s completed answers, changing 5/180 and 2/180 respectively. All three matched on 175/180 questions, including 59/60 hard-hat, 56/60 eye-protection and 60/60 glove judgments. Five answers differed across four photos. None selected “uncertain”. R1, R2 and R3 selected “not assessable” 20, 17 and 18 times respectively. Shared prefills may inflate assisted agreement. Independent inter-annotator reliability remains unestablished, and these answers cannot measure detector accuracy.

## 4. Deliverables, setup and use

Repository: https://github.com/Hind2102/shms

The source ZIP includes the application, migrations, tests, sample photos, evaluation scripts, committed results and reproducible setup instructions. The accompanying verification record identifies the source commit, archive checksum and commands used. Model weights and full image datasets are obtained separately under the terms documented in the README. The repository includes the assisted-review tables and pseudonymous evidence. The original blinded protocol and its blank form are preserved separately.

Use Python 3.11 or newer. In a virtual environment install the project with the dev and yolo extras plus matplotlib. Run python scripts/download_models.py --all for the documented weights. Start python scripts/start_review.py from the project root and open http://127.0.0.1:8766/welcome. The loopback walkthrough supplies a role selector and its own persistent synthetic history of 644 cases. Normal operation uses signed sessions for pages and bearer tokens for the API. On a fresh database the normal seed has 254 cases. Existing databases require a backup before alembic upgrade head.

The walkthrough selects local YOLOv9e when its weights exist and labels mock suggestions otherwise. Paid services are unnecessary. The optional Ollama backend requires a local service and model download. Use authenticated normal mode at a reachable address for phone labels; a loopback label demonstrates the flow on one device. The equipment coordinates and GPS fixture are illustrative. Actual refinery positioning and physical phone scanning remain unverified.

## 5. Conclusion

SHMS demonstrates a reproducible path from an equipment observation to a verified control and a visible history if the problem returns. Its management views retain the time and population behind each count. Its largest empirical limitation is the gap between in-dataset PPE performance and external hard-hat precision. Refinery validation, human review of the synthetic scenarios and the independent annotations remain necessary before drawing broader conclusions.

Sources: H. M. Ahmad and A. Rahimi, SH17 (2024); ADPHC, Process of Risk Management, v4.0 (2024). Dataset terms, source links, operating thresholds and historical evaluation outputs are documented in the submitted repository.
