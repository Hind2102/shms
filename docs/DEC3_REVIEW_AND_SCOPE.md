# SHMS: review and proposed final scope

Reviewed 3 December 2026 for Hind Alhmoudi. This records the initial audit. Implementation status and fresh checks are in [DEC3_IMPLEMENTATION.md](DEC3_IMPLEMENTATION.md); no grade is guaranteed.

## Decision in one paragraph

Improve the existing SHMS rather than rebuilding it. Make the main demonstration a refinery hazard that recurs at the same equipment: report a visible spill, record what is known and unknown, assess risk, find related cases, assign action, document the source correction, independently verify closure and update the map. Retain AI as a bounded photo assistant. Evaluate what the model actually detects against published labels; keep inferred PPE violations clearly separate from independently validated hazards. Keep the unsuccessful external experiments visible in the evaluation. Correctness, reproducibility and a report matching the delivered version take priority over additional features.

## What was actually reviewed

- Cursor's open workspace is `shms`; its local source is `/Users/hind/Desktop/Final SEP/shms`.
- Repository: https://github.com/Hind2102/shms
- Reviewed commit: `7a8c85ba89aab01d3d8cda8e618a3058d16231e5` (v1.7.1 changes).
- Review copy: `shms-review`, branch `feature/dec3-grade-review`. The original application was not edited.
- Also read the neighbouring Version 2 README, the previous November audit, and the current `SHMS_Final_Report_v1.6.docx`.
- Reviewed requirements, architecture, course mapping, workflow and risk code, data models, AI rules, runtime release controls, evaluation code, stored results and representative tests.

### Fresh checks

| Check | Result and limit |
|---|---|
| Existing test suite | **560 passed**, 21 warnings, 92.37 seconds in the review copy, using the original project's installed Python 3.12 environment. This was not a fresh dependency installation. |
| Ruff lint | Passed. |
| Ruff formatting | 135 files already formatted. |
| F1 edge case | Reproduced: one false positive and one false negative, with no correct predictions, returns `None`; count-based F1 should be zero. |
| Runtime release controls | Reproduced: changing the detector to Ollama, or pointing to a nonexistent release file, leaves all three current PPE checks enabled. |
| Interactive browser test | Not completed: this execution environment denied binding a local web-server port. Existing automated workflow tests passed; no new visual/usability result is claimed. |
| Full model benchmarks | Not rerun in this review. Numbers below are from the committed evaluation evidence. |

## What is already strong

The app already has a coherent FastAPI/SQLAlchemy modular monolith, database migrations and constraints, role checks, CSRF protection, a state machine, owner routing, escalation, an audit trail, independent closure verification, a map and dashboards. It also has model comparisons, external evaluation, CI, Docker instructions and a substantial test suite. The separate Version 2 is an older, incomplete spill-focused experiment; it is not the recommended base.

The prior November review found in the private notes estimated about 81/100 for an older version. That is a different review from the approximately 50% assessment mentioned in the conversation. Neither estimate is an actual course mark, and this review does not infer a new mark from test counts.

## Priority findings

| Priority | Finding | Proposed correction | Evidence |
|---|---|---|---|
| 1 | Likelihood comes from the count of same-area, same-category reports. Zero prior reports can therefore produce a low likelihood without an assessment of exposure or controls. | Require a human-selected likelihood and a short rationale. Present history as context and recurrence evidence. Record the assessment basis; preserve the basis of historical records during migration. | `services.confirm`, `risk.likelihood_from_history` |
| 1 | Closure can change residual consequence but always reuses the original likelihood. | Capture residual consequence and residual likelihood separately, with rationale and verification. | `services._record_controls`, `models.Hazard` |
| 1 | The headline AI metrics evaluate agreement with labels inferred from object boxes, rather than independently labelled operational PPE violations. | Make the task definition explicit. Report direct object-detection results against published boxes separately from exploratory missing-PPE rules. Do not call either refinery-wide hazard accuracy. | `evaluation.sh17.gt_hazards`, `detection.rules`, report §3 and Appendix E |
| 1 | External evidence is weak: helmet precision 0.281 on 5,000 Hard Hat Workers images; real-floor-liquid detection 0/5 on a small positive-only challenge. | Preserve and prominently explain these outcomes. Keep spill inference off by default. Treat helmet findings as review prompts; avoid presenting any failed check as validated for refinery use. The five-photo result is a warning, not a precise general estimate. | `evaluation/results/external_hardhat_yolo_sh17_yolo9e/metrics.json`, `external_floor_liquid_v4/summary.json` |
| 1 | The runtime release list is not bound to the active detector/weights/settings, and a missing release file enables all AI categories. Re-running the release generator drops a manually added external-failure warning. | Bind the evaluation record to model identity and relevant settings, preserve caveats through generated configuration, and disable unverified suggestions when evidence is missing or mismatched. Manual reporting must remain usable. | `taxonomy.enabled_codes`, `evaluation.release_gate`, `config/ai_release.json` |
| 1 | F1 is undefined in some cases where it should be zero; a current test encodes that behaviour. | Calculate F1 from counts using `2TP / (2TP + FP + FN)`, with an explicit zero-denominator convention. Update the incorrect expectation with an explanation, add meaningful edge cases, and regenerate affected results through scripts. | `evaluation.metrics.prf`, `evaluation.evaluate.score`, `tests/test_evaluation.py` |
| 1 | The latest report names v1.6.0 and 446 tests; the current source is later and now passes 560. It also describes retired vest functionality and older map details. | Rewrite the four-page main report from the final implementation and measured evidence; include the exact final commit. Check the exported PDF, not only the source document. | `SHMS_Final_Report_v1.6.docx`, current source and test run |
| 2 | Recurrence is grouped by area/category; there is no structured equipment link or relationship to a previous case. | Add optional equipment identification, related-case links and a recurrence panel. Match explicitly by asset/category; do not pretend this establishes root cause. | `models.Hazard`, `services.repeat_hotspots` |
| 2 | Closure stores a general action. It does not clearly distinguish immediate cleanup from correcting a recurring source. | Separate immediate containment, cause investigation and corrective action. Allow “cause not yet confirmed”; require a correction or a documented follow-up before declaring the selected recurring issue resolved. | `models.Hazard`, `services.close`, closure forms |
| 2 | The proposed photo-evidence workflow is not uniformly enforced: the service accepts closure without a photo and verification can use a default note. | Require a closure photo or a recorded evidence exception, plus a meaningful verifier note; preserve separate-person verification. Adapt the rule to the hazard rather than assuming every fix is photographable. | `services.close`, `services.verify` |
| 2 | Percentages in the suggestion UI come from object-detection scores, not calibrated probabilities of a hazard. The report also calls conceptual-map routes “safer routes.” | Label model scores accurately or omit the percentage. Remove safe-route recommendations from the assessed scope; retain the hazard map and area information. | `templates/confirm.html`, `detection.rules`, `site_layout.py`, report |
| 2 | Dependency declarations use lower bounds only, and package metadata still says 1.3.0. | Add a tested, reproducible installation constraint/lock strategy and align release metadata. Validate setup in a clean environment when execution access permits. | `pyproject.toml`, README |

## Proposed final scope

| Keep | Adjust | Add | Remove from the assessed product promise |
|---|---|---|---|
| Photo reporting and manual categories | Human-assessed initial and residual risk | Equipment and related-case links | Automatic identification of a liquid as caustic from a photograph |
| Owner routing, status tracking and alerts | AI output wording and model-specific evidence controls | Separate cleanup, source investigation and corrective action | Reliable general spill detection with the current experimental model |
| Independent verification and audit history | Closure evidence and verifier rationale | One convincing recurrence-to-resolution demo | Safe navigation based on the illustrative map |
| Existing map, dashboard and role views | Evaluation, dependency setup and final report | Focused regression and workflow tests | New microservices, distributed training, large model-training projects or a full UI rebuild |

### AI and the lecturer's feedback

The named public dataset, labels, split, model, settings and precision/recall must be reproducible. Existing SH17 labels describe objects and body parts. A missing annotation is not proof that PPE is absent, worn incorrectly or required for the depicted task. Direct detection and inferred violation results must therefore be presented as distinct tasks.

Some model and threshold choices were made after seeing results. Those data cannot now be described as an untouched final test for those choices. Preserve that disclosure, stop tuning against the evaluation set, and report the independent external failure. No new performance target should be declared achieved until it has actually been measured.

Using the published labels for the same published object-detection task avoids creating a new bespoke hazard dataset. It does not establish inter-annotator agreement for a newly derived violation task. The current one-author, non-blind 100-image check is a label-quality audit, not the lecturer's three-annotator study. If new hazard labels are created, the planned study needs at least three independent annotators and an agreement measure appropriate to that study; otherwise explicitly state that it was not performed. Do not claim the lecturer has approved that limitation.

### Demonstration scenario

1. A reporter uploads a synthetic/demo spill photo and selects an area and pump.
2. The interface distinguishes visible evidence from user-provided context; the substance may be unknown. AI output is optional and can fail without blocking the report.
3. The reporter confirms the category, assesses consequence and likelihood, and supplies a rationale.
4. SHMS shows earlier reports linked to that pump and assigns the case to the Area Owner.
5. The owner documents immediate containment, investigation and corrective action, with completion evidence and residual assessment.
6. A different authorised person verifies or rejects closure. The case history, queue and map update.

Demo records demonstrate software behaviour. They are not a model evaluation dataset or evidence that a real refinery hazard has been eliminated.

## Delivery order and acceptance evidence

| Order | Work | Evidence required before considering it complete |
|---|---|---|
| First | Risk logic, residual likelihood, AI gate and metric defects | Regression tests for wrong/missing model evidence, zero-F1 cases, risk input validation, migrations and saved assessment provenance |
| Next | Equipment recurrence and closure documentation | An end-to-end case with two linked reports, owner action, rejected/verified closure and correct dashboard state; role and state-transition tests |
| Then | AI evaluation and reproducibility | Re-generated metrics from preserved predictions where possible; clearly identified full inference reruns; per-class denominators and errors; honest split/model-selection limitations; setup check |
| Last | Interface polish, demo and submission | Final screenshots and a short demo; README commands verified; final report at most four main pages; GitHub URL and exact submitted commit match |

Target: complete the essential software work on Thursday 3 December and reserve Friday 4 December for evaluation, setup, report and demo checks. This is a proposed work allocation, not a guarantee; new datasets, human annotation and unrestricted runtime access are dependencies. The official submission deadline supplied by the user is Sunday 6 December 2026 at 3:59 PM Dubai time.

The user authorised implementation and arranged two additional reviewers. See DEC3_IMPLEMENTATION.md for delivered changes and outstanding evaluation/visual checks.
