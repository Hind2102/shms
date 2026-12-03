# December implementation and verification

Author: Hind Alhmoudi. Working branch: `feature/dec3-grade-review`, based on `7a8c85ba89aab01d3d8cda8e618a3058d16231e5`. AI coding assistance was used; human review and submission remain Hind's responsibility.

## Current map-first revision

The later approved redesign expands the register to 130 principal selectable assets and introduces the shared-period map/dashboard and role workspaces. See [MAP_FIRST_OPERATIONS.md](MAP_FIRST_OPERATIONS.md) for the current architecture, measures and limits. All 616 Python tests passed; Ruff checks passed for 158 Python files. Map and operations Node harnesses passed. The new export contains 537 read-only review pages and 21 shared assets. The earlier 601-test / 72-asset figures below document the preceding revision.

## Delivered behaviour

| Area | Change and reason |
|---|---|
| Workspace | Shared navy/teal navigation, responsive form/card styling, role actions, clearer upload and review stages. Existing role restrictions remain server-enforced. |
| Equipment map | Detailed refinery illustration with 16 areas and 130 selectable assets, numbered tank labels, pump/tank filtering, area zoom, active-case badges and a weather-style heat overlay. Original 36 equipment associations and demo history are preserved; additions start with no cases. |
| Capture context | Read available EXIF before stripping metadata from stored JPEGs; preview metadata before submitting; edit observed time, area, equipment and report GPS while preserving original capture metadata. Missing capture time stays unknown. |
| GPS matching | Suggest nearby equipment from photo GPS only when real equipment coordinates are explicitly configured. All supplied synthetic assets have null GPS. Multiple candidates require a choice. |
| Risk | New reports require independently selected consequence and likelihood. The 25-cell ADOSH-SF matrix is unchanged. Report counts add hotspot density and historical context, not automatic likelihood. |
| Closure | Assess residual consequence and likelihood separately. Record immediate containment, source investigation and source correction/follow-up. Require closing photo or alternative evidence; recurring equipment reports require source notes. New human-assessed reports need a nonblank independent verification note. |
| Provenance | Migration 0013 labels old scores `legacy_history` and leaves new context fields null. Seed data is explicitly `synthetic_assessed`; historical real/user data is not relabelled as human-assessed. |
| AI boundary | Experimental PPE suggestions require matching detector, weights SHA-256, threshold and rule-file hash. Missing/malformed/mismatched evidence disables suggestions without disabling manual reporting. Mock results are artificial and labelled. The external hard-hat failure survives release regeneration. |
| Metrics | Count-based F1 is zero for complete misses and undefined only when TP=FP=FN=0. Saved SH17 and synthetic-condition metrics were regenerated from cached predictions. Original inference timing/environment is retained. No new full inference benchmark is claimed. |
| Independent study | Offline blinded 60-photo form, three reviewer IDs, four answer choices, validation and scoring for Fleiss' kappa and model-vs-majority precision/recall. Real review results are pending. |
| Product claims | Removed entry-route guidance and suggestion percentages that could be mistaken for calibrated hazard probabilities. Kept the experimental liquid model off by default and its 0/5 real-image failure visible. |

## Why existing tests changed

These are explicit requirement changes, not relaxed assertions to conceal defects:

- Scoring/alert fixtures now supply likelihood rather than expecting report counts to choose it. Matrix and alert expectations remain checked.
- Closure fixtures provide the newly required residual likelihood and evidence. New tests exercise rejection when evidence or source correction is missing.
- Missing photo timestamps are asserted as unknown rather than upload time. Original metadata remains available after corrections.
- Route-guidance expectations were replaced with assertions that legacy query parameters cannot render a route. Hazard and PPE information remain checked.
- Every experimental PPE suggestion now carries an evidence caveat, not only helmets.
- The old F1 expectation of null for a complete miss was mathematically wrong; a count-based regression covers it.
- Arbitrary demo band percentages were not empirical realism evidence. The seed test now checks all four bands and explicit synthetic provenance; domain mixes, scoring integrity and closure controls remain tested.
- Layout/copy tests accommodate the introductory hero, new attributes and wording. A literal substring check incorrectly rejected “investigation” as “vest”; it now checks the actual word/category.

## Reproducible checks

Run from the repository root in a Python environment with the README dependencies:

```bash
ruff check .
ruff format --check .
pytest
python -m evaluation.evaluate --root /path/to/sh17 --detector yolo --weights models/sh17_yolo9e.pt --rescore
python -m evaluation.compare
python -m evaluation.compare --only-subset
python -m evaluation.release_gate
python scripts/export_preview.py --out preview
```

The committed old prediction files were not edited. Rescoring also covered YOLOv8s, both YOLO 300-image subsets, Ollama v1/v2 subsets and v2 development run; synthetic-condition prompts c1/c2 used the new `--rescore` guard. Tests cover the new study's agreement calculation and invalid-input rejection. The original baseline was 560 passing tests. Final test results are recorded below.

Completed 3 December checks:

- **589 passed**, 21 dependency/historical-code deprecation warnings, 79.02 seconds. Ruff lint and formatting passed (148 Python files at that check). No tests were skipped in the recorded run.
- Node syntax checks passed for upload/context JavaScript. `node tests/frontend/blind_review.cjs` passed export completeness/declaration checks, CSV contents, separate reviewer drafts, cancelled switches and storage-failure handling. This is a DOM test harness, not a browser rendering test.
- A fresh CPU inference on public SH17 image `pexels-photo-3823493.jpeg` loaded YOLOv9e, returned 8 objects and helmet/glove suggestions. The runtime model/threshold/rule fingerprint matched the shipped gate. This one-image smoke check is not an accuracy result.
- Actual server-rendered offline previews were generated for the main screens. Live browser visual validation remains blocked as described below.

## Practical limits and remaining work

- The tested environment is the existing macOS 26.6.2 arm64 / Python 3.12.14 installation. `constraints-macos-py312.txt` records installed versions; it is not evidence of a clean install or cross-platform compatibility.
- Server-side HTML/API workflows run through TestClient. Live port binding is restricted here, and the browser policy blocks `file:` pages. The offline preview is generated from real templates; visual browser checks and new phone screenshots are not claimed.
- The code is in a separate writable checkout. The Desktop/Cursor original and its database/uploads were not modified. Review this branch before adopting it, and back up/migrate any existing database.
- The new synthetic history has not been reviewed by a safety supervisor. It demonstrates software behaviour, not field incident frequencies.
- Obtain the three independent CSVs, score them, then update the final four-page report with actual results and the exact submission commit. The existing v1.6 report is stale and must not be submitted unchanged.
- No additional model training, production deployment, company compliance assessment or guaranteed grade is claimed. The software can demonstrate a strong engineering workflow while honestly reporting failed model generalisation.


## Samsara-inspired map revision, 3 December

Hind selected Samsara's operations interface and resupplied the detailed refinery illustration. The active image is restored to `al_taweelah_map.webp` unchanged; the page uses a large map with equipment search/selection, filter controls, layer toggles, opacity, bounded zoom and an expanded view. Shared navigation now uses consistent SVG icons, blue accents, restrained surfaces and clearer typography. No AI or risk-calculation change is part of this revision.

The 36 equipment points are aligned with the illustration. Printed DEMO labels are searchable aliases (Pump 210 ↔ DEMO-P13), exposed in report selects and equipment details. Migration 0014 only relocates equipment-linked pins that exactly match an old default; it preserves custom pins and every assessment. The existing zone polygons and real GPS limitations remain unchanged.

Validation commands:

```bash
pytest
ruff check .
ruff format --check .
node tests/frontend/map_workspace.cjs
node tests/frontend/blind_review.cjs
node --check shms/static/map-workspace.js
node --check shms/static/site-plan.js
PYTHONPATH=. python scripts/export_preview.py --out preview
```

The new Python regression tests cover illustration aliases/geometry, report and history links, and forward/backward migration with custom pins. The Node harness exercises deep links, search, selection, zoom/reset bounds, toggles, opacity and Escape from expanded view. It is a unit-level DOM/event harness, not a browser. The local server/browser restriction remains, so visual layout and full browser interaction still need human review in a running app. Exported previews include a prominent non-saving notice, and intercept direct filter form submissions as well as submit events.

Revision check result: all 592 Python tests passed, Ruff check and format passed (150 Python files), both Node harnesses passed, and the offline export succeeded. The map export has unique element IDs and balanced section/details containers. Live-browser appearance and interaction remain unverified here.


## Primary equipment selection and area controls, 3 December

The author requested clearer, selectable primary equipment and accepted the example area controls. The default map now uses a new vector equipment plan; the previous detailed illustration remains selectable as a reference. Both use the same 36 registered points, aliases and polygons. No equipment records, coordinates, historical pins, AI settings or risk rules changed in this revision.

Expanding an area zooms its equipment and narrows the list. Selecting equipment shows case counts and the existing prefilled reporting action. Global search, Whole site, keyboard zoom and the expanded view remain available. A separate Area hazards inspector and optional information badges show conditional process exposures and controls from the new `known_area_hazards.json`; they are not reports and do not affect heat intensity. Existing PPE assumptions are unchanged. The new configuration implements author-requested examples, with site verification explicitly pending.

New tests cover deterministic SVG generation and register alignment, guidance coverage, real report links and a spill-to-verified-closure lifecycle which leaves guidance intact and removes the closed report from the active heat layer. The DOM harness additionally exercises area selection, guidance, source switching and zoom limits. Browser rendering remains unverified because of the previously recorded environment restrictions.

Revision result: all **596 Python tests passed**; Ruff lint and format passed (152 Python files); both Node harnesses and JavaScript syntax checks passed. The new generator's description was then made dependent on the register size, regenerated, and all four equipment-plan tests passed again. Offline previews were re-exported from the final templates. The map export contains all 36 selectable assets, unique HTML IDs and balanced section/article/aside/details/SVG containers. These checks do not validate visual rendering in a browser.


## Restored detailed map and additive equipment catalogue, 3 December

The author preferred the original detailed illustration and requested more selectable equipment without disturbing the evaluated dataset. The drawing is restored as the default on the map, home and report screens. There are now 72 selectable records: 36 original assets plus 36 additions in a separate JSON file. Existing IDs, registered names, coordinates and illustration aliases are unchanged; friendly map labels provide Tank 1–5 in Digestion, with natural numeric ordering. Equipment type filters, compact area labels and non-overlapping hit targets make selection easier.

The demo seed now explicitly loads only the original register. This is a preservation change: it prevents the expanded catalogue from redistributing the synthetic history. A fixed-date before/after comparison found all 254 hazard rows identical across every column, with SHA-256 `215f1521aff479354748a2ea72f2b106425fbf9377cd369694927cbd56fb6da1`. All 47 protected file fingerprints matched, including the original register and image plus evaluation data/results. New equipment begins with no cases and no heat contribution. No AI evaluation results or training/test labels were edited.

Tests that asserted a total of 36 selectable assets now assert 72 total plus 36 original assets; the migration-position assertion applies to its frozen original set. These assertions changed because the author explicitly requested catalogue expansion, not to bypass a failing invariant. New tests independently check preservation, added-asset reporting through HTTP, correct preselection, zero seeded history, area-qualified labels, numeric order and non-overlapping click targets. Generated optional SVG coverage now includes the new catalogue as well. The detailed map preview includes a working navigation path to the prefilled Tank 3 example; exported forms still do not save.

Revision checks: **601 Python tests passed**, Ruff lint/format passed (153 Python files), both Node harnesses and map JavaScript syntax checks passed. The exported map includes all 72 targets with unique IDs and balanced containers; the Tank 3 preview opens its preselected report form. The exact original image and all protected data files are unchanged. Live-browser visual/accessibility checks remain outstanding under the existing environment restriction; the preview does not save reports.
