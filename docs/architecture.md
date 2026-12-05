# Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (phone or laptop)"]
        UI["Server-rendered pages<br/>report · confirm · close · dashboard · heat map"]
    end

    subgraph App["SHMS web application (FastAPI, one Python process)"]
        Pages["web/pages.py<br/>HTML routes"]
        API["web/api.py<br/>JSON API (/docs)"]
        Svc["services.py<br/>workflow state machine · routing<br/>alerts · dashboard queries"]
        Risk["risk.py<br/>ADOSH-SF v4.0 5×5 matrix · likelihood<br/>assessed by reporter · alert reason"]
        Work["work_controls.py<br/>temporary reviews and assigned actions"]
        Occ["recurrence.py<br/>reviewed occurrences and investigations"]
        Timer["shms.escalate<br/>scheduled due/expiry checks"]
        Audit["audit_package.py<br/>authorized evidence/PDF/JSON"]
        Tax["taxonomy.py and observation_taxonomy.py<br/>legacy codes and current reporting vocabulary"]
        Text["description_model.py<br/>text-only Ollama API and quotation validation"]
        Cards["observation_batch.py<br/>operator decisions and shared submission"]
        Det["detection/<br/>HazardDetector interface"]
        Rules["rules.py<br/>boxes → PPE hazards"]
        DB[("SQLite<br/>users · areas · hazards<br/>events · notifications")]
        Checks["check_execution.py<br/>frozen per-category outcome"]
        Labels["photo_feedback.py<br/>proposal and versioned decisions"]
        Export["feedback_export.py<br/>approved manifest and JPEGs"]
        Files[("uploads/<br/>photos")]
    end

    subgraph AI["AI back-ends (local, no paid API)"]
        YOLO["YOLOv8s / YOLOv9e<br/>SH17 weights"]
        VLM["Ollama VLM<br/>qwen2.5vl:7b"]
        Mock["Mock detector<br/>(tests / CI)"]
    end

    subgraph Eval["evaluation/ (offline)"]
        Prep["prepare_sh17.py<br/>held-out manifest"]
        Ev["evaluate.py<br/>P/R/F1 · CIs · latency · mAP"]
        Cmp["compare.py<br/>tables · figures"]
        Aud["label_audit.py<br/>expert label check · κ"]
    end

    UI <--> Pages
    UI -. scripts/tests .-> API
    Pages --> Svc
    API --> Svc
    Pages --> Work
    Svc --> Work
    Work --> DB
    Pages --> Occ
    Occ --> DB
    Timer --> DB
    Pages --> Audit
    DB --> Audit
    Files --> Audit
    Svc --> Risk
    Svc --> Tax
    Svc --> DB
    Pages --> Files
    Pages --> Text
    Tax --> Text
    Text --> Cards
    Pages --> Cards
    Cards --> Svc
    Cards --> DB
    Pages --> Det
    Det --> Checks --> DB
    Svc --> Labels --> DB
    UI --> Labels
    DB --> Export
    Files --> Export
    API --> Det
    Det --> YOLO --> Rules
    Det --> VLM
    Det --> Mock
    Ev --> Det
    Prep --> Ev --> Cmp
    SH17[("SH17 dataset<br/>Kaggle")] --> Prep
    SH17 --> Aud
```

## Component responsibilities

| Component | Responsibility | Interface |
|---|---|---|
| `web/pages.py`, `templates/` | HTML pages; no business rules | HTTP form posts → service calls |
| `web/api.py` | JSON API for scripts and tests | `POST /api/hazards`, `/confirm`, `/close`, `GET /api/dashboard`, `POST /api/detect` |
| `services.py` | Workflow (draft, open, planned, pending verification, closed; reject and reopen), permissions, routing to Area Owner, alerts, dashboard figures | Plain Python functions taking a DB session |
| `site_layout.py`, `equipment.py`, `report_context.py` | Synthetic zone geometry, original plus additive equipment catalogues and related cases; photo GPS matching only to configured coordinates; editable capture context with original evidence preserved | JSON configuration and SQLAlchemy; no route recommendation |
| `risk.py` | Consequence × likelihood scoring on the ADOSH-SF v4.0 matrix (Tables 1–3); human-assessed likelihood; separately displayed equipment recurrence; alert reason (High/Extreme band or consequence ≥ 4); hierarchy of controls | Pure functions; definitions in `config/risk_matrix.json`, source in [risk_matrix_source.md](risk_matrix_source.md) |
| `area_profiles.py` | Conditional known area hazards and controls, separate from database reports and heat weights | Read-only JSON profiles; no inference or risk calculation |
| `taxonomy.py` | Hazard categories; marks the AI-evaluated subset | `config/taxonomy.json` |
| `detection/` | `HazardDetector.detect(photo) → DetectorResult` (suggestions, boxes, latency, error) | YOLO, Ollama and mock implementations are interchangeable via `SHMS_DETECTOR` |
| `detection/rules.py` | Converts PPE/body-part boxes to hazards with explicit geometric rules | Same function scores model output and ground truth |
| `models.py`, `db.py` | SQLAlchemy data model and session handling | SQLite by default; any SQLAlchemy URL |
| `web/telemetry.py` | Request timing middleware and Prometheus `/metrics` | Text exposition format |
| `evaluation/` | Offline, reproducible measurement on SH17's held-out split, plus robustness and load tests | CLI scripts writing JSON/CSV/PNG to `evaluation/results/` |

### Evidence and equipment labels

The authenticated shared history at `/history` reuses the register’s confirmed-case population, risk and area filters, and case timeline. All roles have this read path. Pending verification, overdue case deadlines and verified closures are separate filters. The closure library queries the current closed state and independent verification fields. It applies the case visibility policy and serves stored photos through the existing protected photo route. Reopening a case removes it from the library while preserving its audit events.

The management briefing reads the same selected-period cohorts as Home. Its evidence links preserve the selected site-local dates, area, category and initial risk band. The matrix links to the exact receipt cohort in each cell. Both monthly confirmed-report charts use site-local confirmation time, falling back to creation only for older confirmed records with no timestamp. Management Overview includes the analytical breakdowns alongside the period briefing. Its receipt series uses confirmation time. Period receipts, end-of-period outstanding cases and period verification events have different denominators. Future end dates keep the requested label and expose the latest available day. The operational inbox and control-room board stay live. AI Monitoring filters by photo intake time and groups the corresponding decisions in site-local calendar intervals. Its process-lifetime request telemetry is separately labelled.

Printable labels encode a registered equipment ID in a local QR image. An ordinary signed-out scan retains that ID through login. The report handler validates the asset and area on submission. The configured public origin applies to normal authenticated operation. The persona walkthrough generates loopback links.

## Key design decisions

1. **AI behind an interface, failures are non-blocking.** A detector error is stored on the report and shown to
   the user; the reporter can always classify manually. This matters on site: a slow or offline model must never
   stop a hazard from being reported.
2. **Human confirms every AI suggestion.** The AI pre-fills the category; the reporter confirms or corrects it.
   Both values are stored, so the field acceptance rate can be monitored after deployment.
3. **Detect objects, derive hazards with rules.** SH17 labels PPE *items*, not *violations*. A transparent rule
   layer (`rules.py`) turns boxes into hazards. Because the same rules derive the ground truth, the evaluation
   measures agreement with a box-derived proxy. It does not independently validate operational violations. The separate assisted-review importer validates provenance and summarises confirmed responses. Shared prefills preclude independent ground truth. The blinded protocol has no qualifying returns.
4. **Local processing by default.** The photo detector runs locally. Text analysis defaults to private loopback Ollama and requires no paid API. A separately configured remote text service receives the description and taxonomy.
5. **Reporting and AI eligibility are separate.** Physical conditions can be confirmed in any area. The same area-level list validates form and API submissions. PPE suggestions are filtered by area and the release gate. Optional floor-liquid and obstruction observations never preselect a category. A new manual category needs a taxonomy entry rather than a database migration.
6. **Assess likelihood from exposure and controls.** New reports require a 1–5 likelihood. Recurrence remains visible in equipment history and the hotspot overlay but never substitutes for an assessment. Both consequence and likelihood are reassessed at closure. Legacy scores retain their original basis. Matrix bands follow the ADOSH-SF guideline; close-out dates are project choices, not permission to delay action.
7. **Modular monolith, not microservices.** One team, one database and one deployment; modules have clear
   interfaces (pages/API → services → risk/taxonomy/detection → models). Microservices would add network hops
   and distributed-transaction patterns (sagas) that this workflow does not need; the load test measures the
   real bottleneck, which is model inference, not the web tier. FastAPI + SQLite + server-rendered pages: no
   front-end build and no database server, so graders can run it with two commands, natively or in Docker.
8. **Idempotent reporting.** Site Wi-Fi is unreliable and people double-tap. Each report form carries an
   idempotency key. The unique reporter/key constraint and an immutable fingerprint of the original uploaded bytes and normalized request fields distinguish a retry from a different submission. Unverifiable legacy keys conflict. On a concurrent insert the losing request consults the winner and cleans up its unused upload.
9. **Integrity in the database, not only in code.** CHECK constraints (levels 1–5, a closed hazard must say how
   it was closed, a control type from the hierarchy of controls), foreign keys and indexes that match the likelihood
   and dashboard queries. Data changes go through Alembic: migration 0008 re-scored every hazard to the v4.0 matrix
   and wrote an audit event with old → new values; legacy closures keep control type and residual risk empty
   ("not recorded") rather than guessed values.
10. **Evaluate offline, monitor online.** Precision/recall come from the labelled SH17 test set. In use, the
    app tracks latency, errors and how often reporters accept or correct the AI against SLOs
    (`config/slo.json`), exported for Prometheus at `/metrics`. A falling acceptance rate triggers re-evaluation.
11. **Release gate between evaluation and the app.** `evaluation/release_gate.py` turns held-out results into
    `shms/config/ai_release.json`; the app enables only approved hazard types. Thresholds include specificity,
    because the test split is dominated by violations and precision/recall alone cannot expose a model that
    flags almost everything. The vest check failed (specificity 0.58) and is not released.

## December context and evidence flow

`photo → metadata extraction → editable area/equipment/time → detector and evidence gate → human category/C/L → owner workflow → residual C/L and closure evidence → separate-person verification → map/history`. Photo GPS takes precedence over explicitly shared upload-device coordinates. Capture time stays unknown if absent. Migration 0013 adds nullable context fields and labels old scoring as `legacy_history`; it invents no capture location or time. The runtime gate compares detector name, model SHA-256, threshold and PPE rule-file SHA-256.

Shared assessment wording shown in the application:

> Assess the likelihood of harm using the exposure, existing controls and relevant experience. Past reports inform the assessment; their count does not automatically set likelihood. Older records retain their labelled history-based score.


## Map-first management read model

`GET /` and `/dashboard` → `operations.Selection` (site-local period and shared filters) → `operations.compute` (audit-based status snapshot and documented cohort measures) → `operations.html`. The authenticated PNG and CSV endpoints consume the same selection contract. `operations_map` projects stable equipment defaults onto the approved image without rewriting stored pins; custom pins retain their location. It generates a continuous fixed-scale report-density layer. Zone risk, density and known area guidance remain separate. The browser renders accessible SVG trends and labelled bars without an external chart service. All mutations still use the existing service/state-machine layer. `/work` uses the existing role queues and displays immediate and planned actions separately.

[Measure definitions, limits, roles and tests](MAP_FIRST_OPERATIONS.md).

## Equipment-first review extension

Home and Site map share the projected equipment positions from `operations_map`. The shared SVG partial layers zoom-dependent area names over a label-free derivative of the refinery illustration. Equipment and case markers are separate interactive layers. Manually placed pins retain their recorded coordinates. The `management_insights` module derives descriptive type/location/repeat views from the existing period cohort. `review_mode` provides a loopback-only identity chooser. A CSRF-protected password step activates the chosen demo session, including after a switch. Protected deep links preserve their destination until sign-in. Normal-mode sessions use a separate signing context. The `review_seed` module adds idempotent synthetic scenarios only to the isolated review database. The normal authentication, API and service workflow retain their contracts. [Details and limits](EQUIPMENT_FIRST_REVIEW.md).

## Operational photo feedback

Migration 0015 adds a nullable execution snapshot on the report and two tables for proposals and decisions. Existing reports keep their evidence and start with unknown execution. Each new photo stores the area/release eligibility at upload, the recorded model result for each relevant question and any available model fingerprint. A successful call without the necessary visible body part or walkway can still have no comparable binary prediction. Disabled optional checks, inference errors and mock results remain distinguishable.

Confirmation in the shared HTML/API service proposes only the selected supported category on a verified photo. The operator can label additional questions explicitly. A proposal binds the report, question and original label to the stored image checksum. A different authenticated supervisor decides the label. Each revision records the reviewer, UTC time, decision, approved value, origin and notes. A stale decision conflicts instead of replacing newer work. Permissions and CSRF checks run on the server. Preview and public-demo sessions cannot authorise a review or export.

The export reads the current approved binary decisions, checks their image references and checksums, removes image metadata and groups labels by source checksum. The manifest distinguishes image provenance from model execution and identifies the assisted protocol. Unassessable, uncertain, unreviewed and rejected items remain in the audit database. Future training requires independent evaluation, event-level split controls and a release decision. The operational queue, the frozen assisted study and the independent-review protocol have separate evidence.

Case actions claim the observed status and workflow revision in the database transaction that writes the verification fields and the transition event. A stale decision returns 409 and a reload prompt. Migration 0016 leaves old histories intact. See [case integrity and legacy requests](closure_integrity.md). Migration 0017 records the original area and initially displayed suggestion separately from the current area eligibility, detector evidence and operator selection. Missing historical evidence remains unknown.

Photo export compares current approved binary decisions by normalized source-photo hash and observation category in a single database query. Opposite answers quarantine that pair until a supervisor revises a decision. Identical labels from distinct reports preserve each report’s provenance; other questions remain usable. A conflict-only group carries identifiers and no image payload. The queue, audit history and evaluation data are retained.

## Field decisions and evidence

The reporting form confirms location and time before calling the detector. Source capture metadata, the submitted context and the initial AI display are retained separately from explicit corrections. A reason and follow-up support the photography exception. Distinct hazards can share a photo through a common observation ID. The submission key still identifies a single request; neither a retry nor a shared photo establishes a repeat occurrence. Every submitted risk assessment records the actor, time, consequence, likelihood and rationale. Temporary and residual assessments are separate from the initial pair.

A confirmed unfinished case routes to the Area Owner. Temporary controls have a recorded measure, implementer, residual risk, review and expiry times. Supervisor decisions retain conditions and justification. Additional accountable action items track owners, due dates and evidence. Case transitions, work updates and audit events share a database transaction and revision checks. Closure requires independent verification. The equipment timeline includes prior verification and reopening events.

Occurrence review distinguishes duplicate reports, confirmed distinct occurrences and rejected relationships. Matching equipment/category supplies candidates; area/category provides weaker evidence when equipment is unknown. Investigation triggers retain the applicable rule, links, reasons and evidence. Investigators can document a suspected or established cause, an optional Five Whys analysis, corrective actions and an effectiveness review. These facts have separate identities from reports, and never contribute to the risk-score heat layer.

Period snapshots and the map share site-local inclusive dates, an exclusive upper instant and explicit populations. Assignment time uses the first recorded assignment after confirmation. Temporary-control queues and action deadlines use decision times. Exported case histories extend through export time, even when a past period selected the cases. Embedded photo metadata and device coordinates are excluded from audit packages; recipients remain responsible for sensitive free text and visible evidence. Accountability follows the case’s facility. The responsible Area Owner can verify another person’s repair if independent of the work for that repair cycle. Managers receive a case-linked in-app notice for each newly confirmed High or Extreme hazard. The local .eml outbox simulates mail. External delivery and general staff digests are deployment options that would require authenticated transport, a maintained recipient directory and delivery monitoring. The scheduled process and walkthrough commands are documented in [Field workflow](field_workflow.md).


### Field reporting in the browser

Photo and location creates or replays a fingerprinted draft. Hazard and risk and Action and submit share one confirmation form, so Back preserves entered choices and after-photo evidence in the current tab. Each POST negotiates a redirect for native forms or a small JSON receipt for enhanced forms. Errors keep in-memory fields available for correction. An expired case revision returns a conflict and a link to the durable case. The server enforces the same action, independent-verification, photo and risk requirements for either submission mode.

The risk step summarises the frozen execution of eligible PPE checks. A negative summary identifies only checks with an assessable negative output. A check without qualifying visual evidence, missing historical execution, an artificial result and a failed call have separate presentations. One operator-entered observation supplies the description and initial assessment rationale. An explicitly selected response determines which action evidence is recorded. Planning and independent decisions continue in the responsible person's case workspace.

### Description analysis and shared submissions

The reporting draft owns the original photo, metadata and PPE check. A separate text-only request sends the operator's description and the versioned reporting vocabulary to the configured Ollama service. The browser never receives service credentials. The server checks session ownership, the signed CSRF token, per-reporter and concurrent request limits, output structure, category membership and exact supporting quotations. Incomplete responses produce an explicit manual fallback. The text model neither verifies the scene nor assesses risk.

Migration 0021 adds description runs, submission receipts and per-case classifications. Each validated run retains the original text, proposals, model, prompt version and vocabulary version. A receipt binds the human decisions, all confirmed cards, their workflow inputs and completion-photo digests to the reporting draft. A transaction creates one case per distinct observation, reuses its source photo and commits all risk assessments, owner routing, audit events and notifications together. An identical retry returns the original case IDs. Reusing the draft with different content conflicts. Later verification and reopening apply to the individual case. Secondary tags support filtering without creating cases. The original PPE result remains visible separately. Each eligible displayed photo finding can be confirmed on its own. Each confirmed finding can propose its own visible-condition label. Selecting a lower-ranked finding leaves acceptance of the original top suggestion unknown. The server validates the specific recorded check and the area before saving the case.

Historical codes and labels remain in place. Read views project unambiguous legacy codes into the current vocabulary and flag ambiguous records. The filter and export contract counts shared submissions, unique cases and overlapping category assignments separately. [Reporting taxonomy](taxonomy.md) · [Text model and evaluation protocol](description_classification.md).

The photo monitoring rate retains the comparable single-case cohort. Description and manual decisions in multi-observation submissions do not create photo-model corrections. Explicit confirmations of the displayed photo check are reported separately. Sibling cases referencing the photo do not count as another inference run. When an older single-case client completes a draft that has stored text suggestions, its history identifies those suggestions as unreviewed.


## Staff, queues and report interpretation

Six demo Area Owners cover the 16 reporting areas. `roster.ZONE_OWNER` defines the assignment, while `Area.owner_id` is the source of truth for new cases. Employees have a staff ID and a principal area and may report elsewhere. Migration 0022 adds nullable profile fields. The demo bootstrap recognizes the previous seed roster and preserves existing reporter IDs, earlier assignments and recorded events. A named action assignee can perform a delegated task while the accountable Area Owner retains visibility into the case.

Home lists current confirmed, unclosed hazards by initial risk alongside the equipment map. The employee map defaults to their principal plant; an owner’s map follows current facility assignments. The selected facilities determine the case links and entry PPE. A separate case list follows the signed-in person’s assignments even while they explore another part of the map. Personal reports belong to the selected employee's workspace. Supervisor queues separate verification, temporary controls, overdue work and investigations. Management compares confirmations within the selected site-local period, maximum recorded initial risk and repeated category/location pairs. Counts of reports at one location describe a pattern. Confirming distinct occurrences remains a separate review.

The report and case detail render a numbered photo rectangle only for an eligible, successfully recorded positive PPE check with valid coordinates for its associated body part. The same coordinates scale with the photograph when enlarged. A reporter can record a different observation while retaining the original detector result. This presentation adds no model classes and changes no detector thresholds.
