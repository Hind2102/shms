# Site Hazard Management System (SHMS)

Hind Alhmoudi

**Working draft — not ready for submission.** Insert the final verification results, submitted commit and returned three-reviewer results before PDF export. The final PDF must use the course formatting and remain within four main pages.

## Abstract

SHMS is an AI-assisted web application for reporting and resolving hazards at a synthetic alumina refinery. It combines photo reporting, human-confirmed classification and risk assessment, equipment-linked action tracking, independent closure verification and period-based analysis. A modular Python implementation separates workflow rules, persistence, image processing and evaluation. Its current map represents 130 individually selectable equipment items; management views show hazard types, locations, recurrence and closure performance. The evaluated YOLOv9e pipeline achieved precision 0.959–0.965 and recall 0.957–0.968 against rule-derived labels on 1,620 held-out SH17 photos. Independent hard-hat evaluation achieved precision 0.281, demonstrating poor transfer. The system therefore presents AI output as experimental assistance and retains manual reporting. A three-reviewer human-label audit is prepared; results are pending and are not claimed here.

## 1. Motivation and objectives

Refinery observations can become disconnected records: reporting a spill is useful only if the responsible team controls the exposure, investigates the source, documents corrective action and checks effectiveness. Repeated observations at one pump can otherwise remain hidden across individual cases. SHMS provides a consistent reporting and action workflow for employees, accountable area owners, safety supervisors and management.

The objectives are to support photo and equipment-based reporting, preserve traceability from observation to verification, make outstanding and repeated issues visible, and evaluate rather than assume the usefulness of image-based assistance. The project uses an illustrative alumina-refinery layout and synthetic operating records to avoid disclosing company data. It does not determine regulatory compliance, identify a liquid's chemistry from appearance, or certify an area for entry.

## 2. Architecture and implementation

A FastAPI modular monolith serves Jinja2 pages and a separate token-authenticated API. SQLAlchemy persists users, areas, hazards, action fields and audit events in SQLite; Alembic supports schema upgrades. Workflow services enforce transitions and permissions. Password sessions, CSRF protection, upload validation, safe image re-encoding and idempotency keys protect the reporting flow. Detector interfaces separate local YOLO, the experimental vision-language comparison and explicitly artificial mock predictions.

**Architecture figure for PDF:** browser → HTML/API routes → workflow services → relational database and evidence files. Photo handling supplies original capture metadata to the draft, and the detector supplies suggestions for human review. The period read model derives map and dashboard data from stored cases/events. Offline evaluation consumes frozen dataset manifests and prediction files independently of the demonstration database.

The workflow is draft → confirmed/open → planned → pending verification → verified closed. Reject and reopen transitions retain reasons and audit history. The reporter confirms the observation, consequence and likelihood; a photo can supply capture time and GPS when present. Device location is optional and cannot override photo GPS. Equipment selection connects recurrence and reporting. Missing metadata remains unknown, and multiple nearby assets require a human choice.

The area owner records immediate controls separately from permanent actions, assigns responsibility and a deadline, and supplies completion evidence and residual risk. A different authorised person verifies closure. Recurring equipment cases require a source investigation and follow-up action. PPE observations are framed as protection gaps, with investigation of availability, suitability, fit and task design rather than individual blame. Three additional manual task-concern categories cover restricted access, equipment use/isolation and manual handling.

The Home page combines a native SVG equipment map, required-PPE guidance and linked analysis. Risk bands and smoothed report concentration are separate layers. Dates select current or historical states using audit transitions; unresolved older cases remain visible in an end-of-period view. Descriptive charts include types by area, repeated equipment/type pairs, aging, overdue actions, closure medians and control choices. No exposure denominator is available, so these are counts rather than incident rates.

Changes from the proposal include human-assessed likelihood instead of a report-count heuristic, a narrower AI scope, explicit domain-transfer limitations, independent verification and native equipment interactions. An isolated local walkthrough permits role selection without password prompts; normal application authentication remains intact. It adds 390 clearly synthetic scenarios to the original 254-row demonstration history without altering AI datasets or existing equipment identifiers.

## 3. Testing, evaluation and results

Software verification covers risk calculations, state transitions, ownership restrictions, independent verification, API authentication, CSRF, upload validation, metadata precedence, idempotency, database migrations and historical aggregation. New regression tests exercise individual equipment geometry, role-preview isolation, deterministic scenario generation and repeated equipment/type analysis. JavaScript harnesses exercise map selection, bounds, filters, chart rendering and review-form exports. The current local suite passes 625 tests; all three JavaScript harnesses and Ruff checks also pass. **Insert the submitted revision's CI result after completion.** Browser visual/touch verification must be reported separately from these automated tests.

The primary vision evaluation uses the public SH17 held-out split (1,620 images). Labels indicate PPE objects and body parts; shared geometric rules derive image-level absence labels for both ground truth and predictions. These metrics measure agreement with a rule-derived proxy, not independent proof of unsafe behaviour or PPE suitability.

| Pipeline / evaluation | Precision | Recall | Specificity |
|---|---:|---:|---:|
| YOLOv9e, hard hat, SH17 | 0.964 | 0.968 | 0.887 |
| YOLOv9e, eye/face, SH17 | 0.959 | 0.957 | 0.934 |
| YOLOv9e, gloves, SH17 | 0.965 | 0.957 | 0.885 |
| Same hard-hat pipeline, external set (5,000 images) | 0.281 | 0.977 | 0.445 |

The target precision/recall of at least 0.80/0.75 was met against SH17-derived labels, but the independent hard-hat precision target failed. Its warning is retained in the interface. Eye and glove checks lack external validation. Previously recorded YOLOv9e p95 inference latency was 0.15 seconds on the original test hardware; this is not a new measurement of the redesigned UI. The always-positive baseline, specificity, stricter-label sensitivity analysis and confidence intervals are retained in the repository. These reveal why high precision/recall on this imbalanced dataset is insufficient alone.

The prepared human audit uses 60 frozen SH17 photos, three independent reviewers, four possible labels and no displayed model predictions. Agreement is assessed with Fleiss' kappa; precision/recall and bootstrap intervals use assessable majority labels with unresolved cases explicitly excluded. **Results pending returned annotations.** These images were already evaluated by the model; this is an independent human-label audit, not a new untouched external test. Synthetic operating history is used only to demonstrate software behaviour.

## 4. Deliverables, setup and use

Repository: https://github.com/Hind2102/shms

**Exact submitted source commit: pending final freeze.**

Deliverables include application code, versioned configuration, migrations, unit/integration tests, evaluation scripts and results, sample inputs, the README and implementation documentation. The README identifies Hind's responsibilities and AI coding assistance. Large models and datasets have access/version instructions rather than being committed. No paid API is required.

Install Python 3.11 or later, create a virtual environment and install the documented dependencies. Normal use starts with `uvicorn shms.asgi:app`; the local persona walkthrough uses `python scripts/start_review.py` and http://127.0.0.1:8766. Real inference requires the documented YOLO weights. Without them the walkthrough clearly identifies artificial mock predictions. Reporting remains possible when inference fails. Detailed setup, configuration, tests and evaluation commands are in the README.

Current local checks use macOS arm64/Python 3.12.14. A new-environment installation attempt could not download packages because of network restrictions; do not describe it as passed. Record the submitted revision's fresh-install CI result before submission. Real equipment GPS remains unconfigured. A labelled simulated EXIF image demonstrates timestamp extraction and nearest-candidate selection without claiming real refinery positioning accuracy.

## 5. Conclusion

SHMS implements an auditable equipment-based reporting and corrective-action workflow with descriptive management analysis. Software evidence and AI benchmark evidence are kept separate. The main finding is that strong in-dataset PPE metrics do not establish transfer to unfamiliar industrial images, so human confirmation, manual categories and explicit limitations remain essential. The remaining submission tasks are the independent annotations, final live-interface check and version/report freeze.

References for final PDF: Ahmad & Rahimi, SH17 (2024), https://github.com/ahmadmughees/SH17dataset; ADPHC, Process of Risk Management v4.0 (2024), source and checksum in docs/risk_matrix_source.md; HSE, Managing human failures, https://www.hse.gov.uk/humanfactors/topics/humanfail.htm. Evaluation commands and full result provenance are in the repository.
