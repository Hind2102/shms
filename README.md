# SHMS – Site Hazard Management System

## Submission and quick start

**Hind Alhmoudi, sole team member.** Hind defined the refinery requirements, made design and release decisions, reviewed the implementation and took part in the photo study. AI coding assistants supported implementation, testing and documentation.

[Download the final report (PDF)](https://github.com/Hind2102/shms/releases/download/submission-0988d5d/SHMS_Final_Report.pdf) · [Submitted source `0988d5d32f86c7a27b0a263ceba5a2acd9deff4b`](https://github.com/Hind2102/shms/tree/0988d5d32f86c7a27b0a263ceba5a2acd9deff4b) · [Release and source ZIP](https://github.com/Hind2102/shms/releases/tag/submission-0988d5d). The release attachments and Section 4 of the PDF identify the tested source. The later README packaging change gives graders these links.

**Install and run.** Tested on macOS 26.6.2, Apple M5 Pro, 24 GB RAM, Python 3.12.14. A CPU is enough for reporting and YOLO. Allow about 2 GB for the Python and vision dependencies. Use Node.js 22 for the frontend tests. In a macOS or Linux terminal:

```sh
git clone https://github.com/Hind2102/shms.git
cd shms
git switch --detach 0988d5d32f86c7a27b0a263ceba5a2acd9deff4b
python3.12 -m venv .venv
source .venv/bin/activate
# On macOS arm64 with Python 3.12, install the recorded package versions:
python -m pip install -c constraints-macos-py312.txt -e ".[dev,yolo]" matplotlib
# On Linux use: python -m pip install -e ".[dev,yolo]" matplotlib
python scripts/download_models.py --all
python scripts/start_review.py --detector yolo
```

After starting the server, open **http://127.0.0.1:8766/welcome** on that computer. First launch initializes the SQLite schema and seeds the role accounts, equipment and synthetic history in `review-instance/`. No private site photograph, database, configuration file or paid service is required. To upgrade an existing walkthrough, first stop it and back up its database and uploads, then run `SHMS_DATABASE_URL=sqlite:///review-instance/shms_review.db alembic upgrade head`. [Configuration template](.env.example) · [Architecture](docs/architecture.md)

**Follow one case.** Choose a role and person, then enter the displayed local-demo password **123**. In **Employee**, report a hazard using a [sample photo](data/samples/). Check the equipment and capture details. Confirm or correct an eligible PPE finding, or enter the hazard manually. Choose consequence and likelihood and record the immediate action. For an unresolved case, note its case number and assigned Area Owner. Switch to that **Area Owner** to assign the repair and supply completion evidence. As an eligible **Safety Supervisor**, open **Verification queue**, inspect the evidence and verify or return the repair. In **Manager**, use **Management overview** to inspect reports by period. All four roles can read **Hazard history**. The walkthrough password applies only to the loopback demonstration.

**AI and manual operation.** YOLOv9e checks for visibly missing hard hats, eye protection and gloves. Its SHA-256 and the fallback YOLOv8s checksum are pinned in the [release-v1 downloader](scripts/download_models.py). The [reporting taxonomy](docs/taxonomy.md) provides 9 Unsafe Act and 13 Unsafe Condition categories. The optional text-only classifier can suggest several observations from one description. Install [Ollama](https://ollama.com/download), start its local service and run `ollama pull qwen2.5vl:7b`. The [text model instructions](docs/description_classification.md) give the evaluated digest, resource requirements and optional server-side credential settings. No paid API or token is needed for local use. The experimental floor-liquid/obstruction photo check is off by default. The vest check is excluded.

For a **manual-only walkthrough**, install `python -m pip install -e ".[dev]" matplotlib` in the activated environment, skip the weight download, then run `SHMS_DESCRIPTION_MODEL=off python scripts/start_review.py --detector yolo`. Without weights, the photo analysis shows that it is unavailable and manual entry continues. For explicitly artificial suggestions use `--detector mock` instead.

**Verify from the project root.** In a second terminal, activate the same environment. The workflow checks create temporary databases. The two evaluation commands below use saved predictions or metrics.

```sh
python -m pytest
ruff check . && ruff format --check .
for h in operations workspace_live map_workspace blind_review description_observations; do node "tests/frontend/$h.cjs"; done
python scripts/verify_submission.py workflow
python scripts/verify_submission.py fallback
python scripts/verify_submission.py real   # needs the downloaded YOLOv9e weights
python -m evaluation.release_gate --run yolo_sh17_yolo9e --dry-run
python -m evaluation.description_benchmark --rescore evaluation/results/description_cases_v2_ollama.json
```

The workflow smoke uses mock predictions. The real check uploads a bundled photo to the running YOLO backend. For a new benchmark, follow the [dataset access and evaluation commands](#evaluation). The [SH17 dataset, version 1](https://www.kaggle.com/datasets/mugheesahmad/sh17-dataset-for-ppe-detection/versions/1) and [committed test manifest](evaluation/data/sh17_test_manifest.csv) identify the reference data. See [data and model licences](#licences-of-data-and-models) before downloading or reusing external material. [Photo-review results](evaluation/results/assisted_review_20261204/summary.md) document human confirmation with shared prefills. These results do not measure field reporter acceptance.

AI-assisted web platform for reporting unsafe physical conditions and missing PPE from a photo, scoring it on a 5 × 5 consequence ×
likelihood risk matrix, routing it to the accountable Area Owner, documenting **how** each case was closed, and
showing site-wide risk on a live dashboard and heat map of a (synthesized) alumina refinery.

The AI checks a photo against the PPE that the area requires: **hard hat**, **eye / face protection** (caustic
splash) and **gloves**. These three passed a release gate on the held-out split of the public, peer-reviewed **SH17**
dataset. Coveralls are mandatory on site, so the app has no hi-vis vest check or vest hazard type. Every AI suggestion is confirmed by a
person, and every closure is verified by someone other than the person who closed it. **Read the evaluation with its
limits:** on an independent dataset the hard-hat check over-reported violations badly (precision 0.28), and the
stricter SH17 analysis shows similar weaknesses – see [External validation](#external-validation-and-stricter-checks-phase-2).
Two local AI back-ends are compared: **YOLO** detectors trained on SH17 and a **vision-language model served by Ollama**
(`qwen2.5vl:7b`). An **experimental**, off-by-default model checks for visible floor liquid and obstructed walkways. Workers can always report these and other physical conditions manually. The frozen model missed all five water-positive images in a separate real indoor photo challenge. No paid API is used.

| | |
|---|---|
| **Team** | Hind Alhmoudi (sole member) – domain requirements, project decisions, author review, original label audit and submission. AI coding assistants helped with implementation, tests, documentation and the December redesign; Hind reviews and owns the final work. |
| **Course** | Software Engineering and Programming – Master in Applied Artificial Intelligence |
| **Tested on** | Apple M5 Pro (24 GiB), macOS 26.6.2 arm64, Python 3.12.14. Use the macOS constraints for a reproducible installation. The submission verification records the fresh-install checks; GitHub Actions tests Ubuntu/macOS on Python 3.11/3.12. Historical hardware and Docker measurements are in `docs/verification.md`. |
| **Paid APIs** | None |
| **Licence** | GNU AGPL-3.0 (`LICENSE`), because the app uses Ultralytics YOLO (AGPL-3.0) |

---

## Equipment-first walkthrough (v1.9)

On first use, install the dependencies under [Installation](#installation). For an existing walkthrough, stop its server, back up `review-instance/shms_review.db` and its uploads, then run `SHMS_DATABASE_URL=sqlite:///review-instance/shms_review.db alembic upgrade head` in the project environment. Run **`python scripts/start_review.py`** from the project root and open **http://127.0.0.1:8766/welcome**. Choose a workspace and person, then enter the displayed demo password **(123)**. Switching people repeats this step. The walkthrough binds to loopback and stores its synthetic records in `review-instance/shms_review.db`. In normal mode, sign in with the account’s own credentials. The server checks the signed-in person’s role and case responsibilities on each action.

Home shows the refinery's confirmed, unclosed hazards beside the interactive equipment map. The list puts the highest assessed risk first and shows the accountable Area Owner and deadline status. Employees and Area Owners start with a map of their own plant and its associated facilities. Immediately below the map, **My area hazards** lists each current case in the signed-in employee’s or owner’s facilities. Exploring another plant changes the map and entry PPE while this list stays with the person. A known area hazard or additional PPE requirement comes from the area profile and adds no points to reported hazard intensity. Use **From** and **To** for any reporting period in the available three-year history, including dates in different years. If the end is in the future, the dashboard identifies the last day with available data. Action queues and the control-room board show current work. AI Monitoring uses the selected photo intake dates; service-call telemetry covers the running process. All four roles can report from any area. Choose a person in the local Employee or Area Owner selector to see that person's work.

| Workspace | Where to look |
|---|---|
| Employee | **My reports** shows that employee's own reports, including their drafts. Home shows current refinery hazards. |
| Area Owner | **Area actions** has separate selectable queue cards for work in the owner's facilities. Choose **Closures to verify**, open a repair and inspect the evidence. Record what you checked, then select **Verify and close**, or give a reason to return the repair. An owner who reported the hazard or participated in the repair must use another eligible reviewer. |
| Safety Supervisor | Each card in **Verification queue** opens cases that need that specific decision. Sara can open the case and its evidence. |
| Manager | Yusuf, the Refinery Operations Director, can follow separate lines for reports received and closures verified, inspect their date-by-date counts, and identify the highest assessed risks and repeated locations. Use **From** and **To** to choose an inclusive site-local period and follow the underlying cases in **Management overview**. |

In **Report a hazard → Hazard and risk**, each eligible photo finding has its own **Confirm suggestion** and **Record a correction** buttons. Confirm the observed finding, choose its consequence and likelihood, record why it could cause harm, then **Continue to action**. For a description-based report, review the suggested observations or add one manually. The submitted case shows the recorded decision separately from the original model evidence.

All four roles can open **Site tools → Hazard history** (`/history`) to search confirmed cases by equipment, recorded action or audit note. Filter for open, planned, awaiting verification, overdue or currently verified cases, then choose **View action history**. Overdue here means an open or planned case is past its case target. The **Closure library** gives the detailed evidence for current verified closures.

The sidebar and phone menu use blue for Employee, teal for Area Owner, amber for Safety Supervisor and violet for Manager. Home, Site map, management analysis, the control-room board and the report pin picker share the illustrated refinery. All 130 equipment records are selectable. Selecting an area or zooming to 1.35× hides the area signs; **Fit** restores the overview. The walkthrough includes synthetic equipment history and six employee profiles. Photo capture time and GPS remain separate from device location at upload.

The live Home refreshes once a minute while visible and idle. Exploring the map or opening a control pauses refresh so you keep your place. Custom dates stay fixed.

The entrance can show a local site photograph. Place a JPEG at `instance/refinery-aerial.jpg` or set `SHMS_SITE_PHOTO` to its path before startup. The image is visible before sign-in. The source archive includes an offline site illustration as the default when the photograph is absent.

See [implementation, launch and verification limits](docs/EQUIPMENT_FIRST_REVIEW.md) and [independent PDF review instructions](docs/independent_review.md). Three completed assisted returns are reported below. The separate independent protocol has no qualifying returns. The final report and exact source archive are available in the [submission release](https://github.com/Hind2102/shms/releases/tag/submission-0988d5d). Older revision descriptions below are historical where they conflict with this section.

See the [field changes and release verification procedure](docs/reporting-verification.md).

### Field reporting and reviewed recurrence

1. **Photo and location.** Take or upload the photo. Search equipment across the site, follow its QR link or choose a map pin. Selecting equipment fills its area. Use an area alone if the equipment is unknown. Check the capture time or explicitly choose the current time or unknown. Sharing device location is optional. Original photo GPS is preserved. If photography is unsafe or prohibited, give the reason and safe follow-up. Follow the site's emergency procedure for immediate danger.
2. **Hazard and risk.** Inspect the whole photo. Confirm the offered PPE category or choose the observation manually. Choose consequence and likelihood and describe the observation and its risk basis once. The score and band appear immediately. Expand the guidance to see the matrix or the photo details to inspect the recorded AI evidence. **Correct location or observation time** reopens the captured context when needed.
3. **Action and submit.** Answer **Has the hazard been corrected?** A corrected hazard needs the action, control type, residual assessment and after-photo or explicit alternative evidence for independent verification. For an unresolved hazard, record the temporary control and its review time, or explain why no immediate action was safe. The Area Owner receives the case and plans permanent work. Check the summary and submit once. The receipt links to the case. **Add another hazard from this photo** creates a distinct case with its own decisions and a shared observation reference.
4. Open **My workspace** for current work. Supervisors record temporary-control decisions, justification and conditions. In a case, open **Occurrence review** to compare equipment and category, including earlier verified cases. A human records whether reports concern one occurrence, distinct recurrences, or unrelated events. The configurable project rule opens an investigation for three confirmed distinct occurrences in 30 days or a confirmed return after verification. It preserves the reporter’s original risk. Reading an alert does not approve a control.
5. In **Management overview**, **Last six months** rolls with the site-local date. On 5 December it starts on 6 June, while **This half-year** starts on 1 July. Reports use confirmation dates, the backlog uses recorded state at the end of the period, and closures use verification events. Structured actions and checks have recorded dates; historical rows without those records cannot establish their existence. Use the equipment timeline, linked counts and closure library to inspect the supporting evidence.

In normal authenticated mode, managers and safety supervisors can **Download audit package** from a case or the filtered management view. The latter uses the selected map population. A ZIP contains a readable PDF, full available case history through export, JSON, sanitized evidence copies and a SHA-256 manifest. Images omit embedded metadata; notes and visible image content remain sensitive. Use the archive for authorized internal audit support. Keep it out of public repositories. Audit downloads are restricted to the normal authenticated application.

Run the [synthetic Pump 210 walkthrough and scheduled review process](docs/field_workflow.md). New databases require no historical backfill. For an existing database, stop the matching server, make an SQLite-consistent backup and preserve uploads before running `alembic upgrade head` with the same database URL. Migrations 0018–0020 retain existing cases, assessments and events; older narratives remain available and are never converted into inferred control decisions or occurrence confirmations. Model weights, evaluation outputs and original reviewer returns are independent of these migrations.

### Report several observations from one photo

After photo and location, describe what you observed. Choose **Suggest hazard categories** for optional text analysis, or **Add another hazard manually**. Each observation has a group, a searchable category and any applicable subtype. Check the quoted words, edit or dismiss the suggestion, and confirm each card. Split distinct events or combine overlapping descriptions using secondary tags. Choose consequence, likelihood and an action for each case before submitting once. A change to the description requires review of earlier suggestions. Each case can progress to verification independently.

The original photo detector checks released PPE items. The separate text model reads the description without access to the photo, GPS, reviewer identities or report ID. A broad text selection does not create a positive photo label. Management counts submissions, cases and overlapping category assignments separately.

The default local service is Ollama. Install Ollama, run `ollama pull qwen2.5vl:7b`, start the Ollama app or `ollama serve`, then start SHMS. Set `SHMS_DESCRIPTION_MODEL=off` for manual-only use. The loopback service requires no API key. Configure optional remote service credentials only in the server environment as described in the model instructions. For an existing database, back up the database and uploads before applying `alembic upgrade head`. Migration 0021 creates three tables and leaves historical codes unchanged. [Taxonomy and mapping](docs/taxonomy.md) · [Model configuration, exact evaluation commands and limitations](docs/description_classification.md).

### Retrying reports and updating cases

A submission key identifies its original photo bytes and normalized intake fields. The original request can be replayed after a reporter corrects the location. A different request or an unverifiable pre-migration key receives HTTP 409. On a legacy conflict, check the existing report before starting a new submission.

Case forms send the workflow revision shown to the user. API clients should send the `workflow_revision` from their latest case response with every decision. After a 409, reload the case and review the evidence before deciding again. Migration 0016 preserves historical events; migration 0017 leaves unavailable intake data unknown. [Historical integrity checks and adjudication](docs/closure_integrity.md).

### Photo feedback

In the **authenticated application**, sign in and open **AI Monitoring → Photo feedback**. To start it on this computer, back up an existing database and its uploads, activate the project environment and run:

```bash
alembic upgrade head
uvicorn shms.asgi:app --host 127.0.0.1 --port 8765
```

Open <http://127.0.0.1:8765/monitoring/photo-feedback>. Sign in again after upgrading from the previous revision. Normal, public-demo and local-preview sessions have separate signing contexts. Managers have read access. Only an authenticated safety supervisor in normal mode can decide or export labels. The loopback walkthrough on port 8766 offers a read-only preview of the queue.

1. **Propose.** Confirm a report with a photo and one of the supported observations. This proposes **Yes** for that observation alone. From the confirmed case, its reporter can propose another question and choose **Yes**, **No**, **Uncertain** or **Not assessable**. Each PPE question asks whether that item is visibly missing. Floor liquid means liquid is visible, regardless of chemical identity. Selecting one observation leaves other questions unanswered.
2. **Review.** The case distinguishes the initially displayed suggestion, current area eligibility and the reporter’s selection. An older report can have an unknown initial display. Filter by status, category or area. Enlarge the photo, inspect the original check and compare it with the operator's label. A supervisor other than the reporter and proposer may approve the original label, select a corrected label and approve it, or reject the sample. Record notes and identify the image's origin only when known. Revisions keep the earlier decisions. Label decisions leave case status and original detector evidence intact.
3. **Interpret execution.** Each new photo records the relevant check as ran, disabled, failed, mock or unknown. An area or release restriction can disable a category even when a backend ran. Historical execution stays unknown. A successful check can still lack assessable evidence. AI Monitoring counts a reviewed miss only for an eligible operational case with a comparable real negative and a current approved positive. These counts depend on which cases received human review.
4. **Export privately.** **Export approved samples (.zip)** downloads the full eligible set across filters. The JSON manifest links each approved Yes/No answer to its report and included JPEG. It gives source and exported-image SHA-256, proposed and reviewed labels, revision, pseudonymous reviewer, time, assisted protocol, image origin, workspace context and available original model evidence. Pending, rejected, uncertain and not-assessable counts appear under `excluded`. Source images are checked before export and exported copies omit original metadata. Keep the ZIP within the authorised project environment.

**Duplicate photos.** Select *Conflicting labels only* to review cases with opposite current approvals for one photo checksum and question. A supervisor can revise a decision with a reason. Export manifest v2 records each conflicting checksum/question and the number of excluded approvals. A group containing only conflicts has an empty label list and no image file. Other questions on the photo remain eligible. Consistent duplicate approvals retain their report provenance. Group by photo, near-duplicate and event before any future dataset split.

These are **approved labelled examples for future training**. Reviewers see suggestions and proposals. Images with unknown origins remain marked unknown, and mock execution is identified separately from the origin of the image. Before any future split, group exact and near-duplicate images and all records from the same event. The export groups exact image matches; a report ID alone cannot establish that two events are independent. Training, evaluation on independent data and a controlled release remain separate future work. The 60-photo assisted study below uses its own frozen records and protocol.

### Submission walkthrough

On Home, select **Pump 210** and open its report or equipment history. Equipment detail provides a printable QR label. Configure `SHMS_PUBLIC_BASE_URL` for a reachable authenticated application when using a phone. Loopback review labels work on the same device only. The corrective-actions library shows currently verified closures and their recorded evidence; assess the suitability of any previous action separately. The management briefing links its period totals, priorities and repeated equipment/type pairs to the supporting cases. Detailed charts follow the briefing.

For a reproducible software check, run these commands from the repository root in the active virtual environment:

```bash
python -m pytest
ruff check . && ruff format --check .
node tests/frontend/operations.cjs
node tests/frontend/map_workspace.cjs
node tests/frontend/blind_review.cjs
node tests/frontend/workspace_live.cjs
node tests/frontend/description_observations.cjs
python scripts/verify_submission.py workflow
python scripts/verify_submission.py fallback
python scripts/verify_submission.py real  # requires models/sh17_yolo9e.pt
```

For desktop and 390-pixel Chromium multi-hazard checks, run `uv run --no-project --with playwright==1.55.0 --with pillow python tests/frontend/description_reporting.py --app-python .venv/bin/python`. Add `--real-text` to use the installed Ollama model. The default test provides a fixture response. Both use synthetic photos and isolated records.

The workflow, fallback and real commands use disposable, loopback-only servers. The workflow timer includes upload, automatic test-client confirmation and dashboard retrieval; it excludes human decision time. The submission status file records the measured run, full test count and CI state for its exact commit.

To exercise photo labels with Chromium, install the browser once and run the smoke check. It uses a synthetic image, ordinary sign-in and a temporary database across two server starts. Pass `--app-python /path/to/venv/bin/python` when the application interpreter is outside `.venv`.

```bash
uv run --no-project --with playwright==1.55.0 playwright install chromium
uv run --no-project --with playwright==1.55.0 python scripts/verify_photo_feedback.py
uv run --no-project --with playwright==1.55.0 python tests/frontend/mobile_map_touch.py --app-python "$VIRTUAL_ENV/bin/python"
```

To generate the earlier, automatically typeset report layout, install `reportlab` in a reporting environment with Times New Roman available. Supply the full frozen revision, the passing count from that archive’s pytest run and timings printed by `python scripts/verify_submission.py workflow` and `python scripts/verify_submission.py real` (maximum of three warm upload-to-suggestion, confirmation-to-dashboard and confirmation-to-map intervals). On systems without the macOS font paths, pass `--regular-font` and `--bold-font` with the appropriate licensed TTF files.

```bash
python scripts/render_final_report.py --commit "$submitted_sha" --tests "$passed_tests" --seconds "$workflow_seconds" --suggestion-seconds "$real_suggestion_seconds" --map-seconds "$real_map_seconds" --dashboard-seconds "$real_dashboard_seconds" --output SHMS_Final_Report.pdf
```

For a physical label in normal mode, set `SHMS_PUBLIC_BASE_URL` to the authenticated deployment origin (scheme, hostname and optional port). No reachable phone endpoint was used for the submission checks.

## Historical December update (v1.8.0)

The application now has a shared blue/white operations workspace, the approved detailed refinery illustration with 130 selectable equipment records, asset-linked reporting and recurrence history, editable capture context, and independently assessed initial/residual likelihood. The AI remains an experimental PPE assistant. Report volume is not an incident probability; neither a photo nor a software workflow establishes regulatory compliance.

- Opening page: large interactive map, shared date/area/type filters, management trends and closure measures, followed by live role work. Default: current month, with older unresolved hazards carried forward. Weekly, monthly, quarterly, half-yearly and three-year views use available history only. Known area hazards stay a separate guidance layer. See [map-first operations](docs/MAP_FIRST_OPERATIONS.md).
- Map controls: expand an area to see its labelled pumps and tanks, select equipment, and open a preselected report. Search works across the whole site by equipment/area/DEMO label. The detailed illustration is the default. Filter tanks/pumps, use numbered labels within each area, and independently toggle heat, report pins, equipment markers/labels and known area hazards. A simplified plan remains optional. Known hazards have conditional controls and never add to report counts or heat weights. See [map implementation](docs/site_layout.md). Existing databases need migration 0014; custom report pins and assessments are preserved.
- Equipment expansion changes only the selectable catalogue: 36 original seed assets plus 94 additions (the earlier 72-asset register is preserved). New items have no seeded reports. Stable IDs, original coordinates, the 254 sample hazard records and AI evaluation files are preserved. Labels such as “Tank 1” are area-specific; stored IDs remain unique.
- Roles: everyone can report; area owners plan and evidence corrections; safety supervisors independently verify; managers review performance. `/work` separates immediate controls from permanent actions.
- Changes and evidence: [December implementation notes](docs/DEC3_IMPLEMENTATION.md).
- Three independent reviewers: [study instructions](docs/independent_review.md). Results are **pending human annotations**.
- Reference mapping: [17 categories](docs/hazard_category_mapping.md), with [reference review](docs/REFERENCE_REVIEW_DEC3.md).
- Existing databases: back up the database and uploads, then run `alembic upgrade head`. Old assessments retain their historical basis. The dedicated review launcher keeps its demonstration records separate from the configured database.
- Run without model downloads for software review: `SHMS_DETECTOR=mock uvicorn shms.asgi:app --reload`. Mock predictions are artificial and explicitly labelled.
- For real inference use the documented YOLOv9e setup. A missing/mismatched release file disables AI suggestions while manual reporting remains available.

## Running the demo

**There is no hosted demo.** A free Hugging Face Space was planned, but Hugging Face now requires a paid (PRO) plan
for Docker Spaces: creating one returned *402 Payment Required* on 2026-11-27. Run the demo on your own machine
instead. The commands below select the evaluated YOLOv9e configuration, and you can make it reachable from a phone for a short time (below).

**Demo mode** (`SHMS_DEMO_MODE=1`) is for showing the app to others:
- every page shows *"Public demo – do not upload confidential, personal or site photos; data resets on restart."*;
- the demo database, photos and outbox are **deleted and re-seeded on every start**;
- it refuses to start without `SHMS_SECRET_KEY`, with the mock detector, or when pointed at the project's own
  `shms.db`, `uploads/` or `outbox/`, so it can never wipe your normal data.

Leave demo mode off for normal local use and grading (see [Usage](#usage)).

**With Python** (after [Installation](#installation); the current YOLOv9e weights come from `python scripts/download_models.py --all`):

```bash
source .venv/bin/activate
mkdir -p demo                                   # demo-only data, git-ignored, wiped on every start
SHMS_DEMO_MODE=1 SHMS_DETECTOR=yolo SHMS_YOLO_WEIGHTS=models/sh17_yolo9e.pt SHMS_RATE_LIMIT_PER_MIN=30 \
SHMS_SECRET_KEY="$(openssl rand -base64 32)" \
SHMS_DATABASE_URL=sqlite:///demo/shms_demo.db SHMS_UPLOAD_DIR=demo/uploads SHMS_MAIL_OUTBOX=demo/outbox \
uvicorn shms.asgi:app --port 8765 --proxy-headers
```

**With Docker** (weights mounted read-only; the data lives only inside the container):

```bash
docker build -t shms .
SHMS_SECRET_KEY="$(openssl rand -base64 32)" docker run --rm -p 8765:8000 \
  -v "$PWD/models:/app/models:ro" -e SHMS_SECRET_KEY -e SHMS_DEMO_MODE=1 -e SHMS_RATE_LIMIT_PER_MIN=30 \
  -e SHMS_YOLO_WEIGHTS=/app/models/sh17_yolo9e.pt shms
```

Then open <http://localhost:8765>. The earlier YOLOv8s demo was tested on 2026-11-27. The commands above select YOLOv9e. The verification record identifies the modes exercised on the submitted revision.

| Username | Role | Try |
|---|---|---|
| `ahmed` | reporter | *Report hazard* → take or choose a photo → AI suggestions → confirm |
| `khalid` | Area Owner (Digestion side) | *My queue* → act on a report, close it with a control |
| `sara` | safety supervisor | verify closures, AI monitoring, control-room board |
| `yousef` | manager | report a hazard, dashboard, risk map, analysis, risk matrix |

The password for all accounts is the documented demo value `shms-demo-2026` (not a secret).

**Optional: a temporary public link (Cloudflare quick tunnel).** To try the app from a phone or show it to someone
remotely, while the Python demo above is running on port 8765:

```bash
cloudflared tunnel --url http://localhost:8765     # prints a random https://….trycloudflare.com address
```

> **Warning.**
> - The link works **only while your Mac is awake and running the app and the tunnel**.
> - **Photos and everything else sent through it leave your machine** and pass through Cloudflare.
> - Anyone with the link can reach the demo. Use demo mode only, never your normal data, and stop the tunnel
>   (Ctrl-C) when you are done.
> - `cloudflared` is not installed by this project; install it yourself if you want this
>   (e.g. `brew install cloudflared`).
>
> Over the tunnel's https address, "Use my current location" works on phones.

**What the demo cannot do.**
- The documented local demo selects YOLOv9e. The historical lighter demo used YOLOv8s.
- No e-mail is sent; notifications appear in the app only.
- The experimental unsafe-condition model and the Ollama vision-language model are off.
- Submissions are limited to 30 per minute per IP address.

*Hugging Face Space (needs a PRO plan).* `scripts/deploy_hf_space.sh` and `deploy/hf-space/` deploy the same demo
to a Docker Space. The token comes from `hf auth login` and is never stored in this repo; the SH17 weights are
downloaded at build time from the authors' release and checksum-verified. The script is kept for a future paid
plan; it has not been used.

## Project structure

```
shms/                     the web application (Python package)
  main.py, asgi.py        app factory and ASGI entry point
  settings.py             configuration from SHMS_* environment variables / .env
  models.py, db.py        SQLAlchemy data model (users, areas, hazards, events, notifications)
  escalate.py, notify.py  overdue escalation (CLI + page-load check) and notifications with a test mail outbox
  auth.py, tokens.py      passwords (scrypt), signed sessions, CSRF tokens, hashed API tokens (+ CLI)
  policy.py               who may see which hazard and photo
  migrations/             Alembic migrations (`alembic upgrade head`; configuration in alembic.ini)
  services.py             workflow state machine, routing, alerts, dashboard queries
  risk.py, taxonomy.py    risk matrix and hazard categories (data in shms/config/*.json)
  detection/              HazardDetector interface + YOLO, Ollama and mock implementations, PPE rules
  web/                    HTML routes (pages.py), JSON API (api.py), telemetry + /metrics, shared dependencies
  templates/, static/     Jinja2 pages and CSS (no JavaScript build)
  seed.py                 synthesized refinery layout, users and 6-month hazard history
evaluation/               offline evaluation on SH17
  prepare_sh17.py         builds the held-out test manifest and dataset statistics
  evaluate.py             runs a detector, writes predictions + metrics (P/R/F1, 95% CIs, latency, mAP)
  compare.py              comparison tables and figures
  label_audit.py          expert audit of the ground-truth labels (accuracy, Cohen's kappa)
  robustness.py           F1 on dark / blurred / compressed / distant versions of the test photos
  load_test.py            throughput and latency of the running service with concurrent users
  acceptance.py           SIMULATED reporter acceptance on the held-out split
  release_gate.py         decides which hazard types the app may use
  label_rule_audit.py     why model and derived labels disagree; stricter-label sensitivity analysis
  external_hardhat.py     pre-registered external validation (hard hat) on an independent dataset
  conditions.py           EXPERIMENTAL unsafe-conditions experiment (synthetic data)
  metrics.py, sh17.py     metric functions and dataset reader
  data/                   committed manifests and dataset statistics; completed human audit CSV
  results/                metrics.json per run, summary_full.md / summary_subset.md, figures (committed)
scripts/download_models.py  downloads and checksums the SH17 YOLO weights
tests/                    pytest suite (unit, workflow, API end-to-end, detectors, evaluation pipeline)
docs/architecture.md      architecture diagram, component responsibilities, design decisions
docs/requirements.md      user stories and data model, each story linked to code and tests
docs/verification.md      verification log: every command, number and decision behind the results
docs/*_plan.md            pre-registered plans (external validation, unsafe conditions), committed before the runs
docs/screenshots/         desktop and phone screenshots of the main pages
docs/course_mapping.md    which course lecture is applied where
Dockerfile, docker-compose.yml   container build (non-root, health check) and Compose stack (+ optional Ollama)
AGENTS.md                 rules for coding agents working in this repository
data/samples/             small sample photos for trying the app
```

## Prerequisites

* macOS, Linux or Windows with **Python 3.11 or newer** (`python3 --version`).
  macOS ships Python 3.9, which fails during installation with a misleading "setup.py not found" error. On macOS:
  `brew install python@3.12` and use `python3.12` in the installation step below.
* ~2 GB disk for the app with YOLO (PyTorch). Add ~6 GB for Ollama + `qwen2.5vl:7b`, and the SH17 dataset
  (download size shown on Kaggle) to reproduce the evaluation.
* Hardware: the app needs no GPU. Measured per photo on the test MacBook (Apple M5 Pro): CPU only – YOLOv9e ~0.2 s,
  YOLOv8s ~0.04 s; inside the Docker image (CPU, Linux VM) YOLOv9e 1.3–2.2 s. Slower machines will be slower; YOLOv8s
  is the fallback for weak hardware. The vision-language model needs
  ≥ 16 GB RAM (Apple silicon) or an 8 GB GPU; it was measured on an Apple M5 Pro with 24 GB.

## Installation

Repository: <https://github.com/Hind2102/shms>.

```bash
git clone https://github.com/Hind2102/shms.git
cd shms
python3 -m venv .venv                  # macOS: python3.12 -m venv .venv (see Prerequisites)
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[dev,yolo]" matplotlib
# Optional for the recorded Mac/Python environment:
# pip install -c constraints-macos-py312.txt -e ".[dev,yolo]" matplotlib
python scripts/download_models.py --all   # SH17 YOLOv9e (used) + YOLOv8s (fallback), SHA-256 verified
test -f .env || cp .env.example .env
```

Optional – the vision-language model:

```bash
# install Ollama from https://ollama.com/download, then
ollama pull qwen2.5vl:7b
```

## Configuration

All settings are environment variables (or lines in `.env`); see [`.env.example`](.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `SHMS_DETECTOR` | `mock` | AI used by the app: `yolo`, `ollama` or `mock` (no model, for tests) |
| `SHMS_YOLO_WEIGHTS` | `models/sh17_yolo9e.pt` | YOLO weights file (YOLOv8s is the faster fallback) |
| `SHMS_YOLO_CONF` | `0.35` | YOLO operating threshold (fixed before the evaluation; the threshold sweep on the test split later showed it is at or near the best F1) |
| `SHMS_YOLO_DEVICE` | auto | `cpu`, `mps` (Apple GPU) or `cuda:0` |
| `SHMS_OLLAMA_MODEL` | `qwen2.5vl:7b` | Ollama model tag |
| `SHMS_OLLAMA_PROMPT` | `v2` | Prompt version (`v1` kept to reproduce the first evaluation) |
| `SHMS_AI_RELEASE_FILE` | `shms/config/ai_release.json` | Release-gate decision: which hazard types the app may use |
| `SHMS_DATABASE_URL` | `sqlite:///shms.db` | Any SQLAlchemy URL |
| `SHMS_UPLOAD_DIR` | `uploads` | Where photos are stored |
| `SHMS_MAIL_OUTBOX` | `outbox` | Test mail backend: notifications are written here as `.eml` files (nothing is sent) |
| `SHMS_SECRET_KEY` | generated | Signs session cookies and CSRF tokens. If unset, a random key is created once in `instance/secret_key` (git-ignored) |
| `SHMS_INSTANCE_DIR` | `instance` | Where that generated key is kept (Docker: `/data/instance`) |
| `SHMS_EXPERIMENTAL_CONDITIONS` | `0` | `1` enables the EXPERIMENTAL unsafe-condition check (liquid on the floor, obstructed walkway; needs Ollama) |
| `SHMS_DEMO_HEADER_AUTH` | `0` | `1` lets the API accept an `X-User-Id` header instead of a token – tests and local scripts only |
| `SHMS_SHIFT_START_HOUR` | `6` | Start of the day shift in local time; 12-hour shifts (project setting for the supervisor's "since start of shift" counts) |
| `SHMS_SITE_UTC_OFFSET_H` | `4` | Site time zone offset from UTC, used for shift and "today" views (the database stores UTC) |
| `SHMS_DEMO_MODE` | `0` | `1` = public demo: warning banner on every page, data wiped and re-seeded on every start; requires `SHMS_SECRET_KEY` and a real detector |
| `SHMS_RATE_LIMIT_PER_MIN` | `0` | Form/API submissions allowed per client IP per minute (`0` = no limit; the demo uses 30) |

The risk matrix follows the **ADOSH-SF Technical Guideline "Process of Risk Management", version 4.0 (15 July 2024)**:
consequence levels and definitions from Table 1 (human health and safety; production loss and cost shown as guidance),
likelihood levels from Table 2, and the Table 3 grid with its band names (Low 1–3, Moderate 4–6, High 8–12, Extreme
15–25; score 5 is Moderate, 9 and 10 High and 16 Extreme, read from the table's cell colours) and action texts. The
`/matrix` page separates this from what the project defined: human-assessed likelihood, the separately displayed equipment recurrence, the close-out targets (the guideline sets no time frames) and the alert rule (High/Extreme, or
consequence ≥ 4 in any band, after Sec. 5(b)). Closures record the control type from the hierarchy of controls
(Sec. 5.3.4(c)) and the residual risk (Appendix 2). Source, page numbers and the PDF's SHA-256:
[docs/risk_matrix_source.md](docs/risk_matrix_source.md). Values are in `shms/config/risk_matrix.json`; hazard
categories are in `shms/config/taxonomy.json`.

> **Likelihood:** Assess the likelihood of harm using the exposure, existing controls and relevant experience. Past reports inform the assessment; their count does not automatically set likelihood. Older records retain their labelled history-based score.

**Upgrading an existing database:** `alembic upgrade head` (back up the `.db` file first). Migration `0008_adosh_v4`
adds the closure fields and re-scores every confirmed hazard to the v4.0 matrix, writing an audit event
"risk re-scored to ADOSH-SF v4.0 matrix" with old → new values; existing closures keep the control type and residual
risk empty ("not recorded"). Migration `0009_ata_site_map` (v1.5.0) renames the nine existing areas to the zone names
of the approved map (codes, ids, hazards and pins kept), adds the six new zones (EVP, HYD, ALS, LIM, WKS, WTR) with
project-assumed PPE, and moves existing report pins proportionally into their zone on the new map.

**Field use (v1.6.0).** Pages are built for gloves, sunlight, one hand and little time:
- every control is at least 48 × 48 px, and phone text is at least 16 px;
- on phones, a bottom bar carries the main action ("Report a hazard", or the page's submit);
- reporting starts with the photo, and the area is pre-selected from your last report;
- consequence is chosen on large labelled cards;
- risk badges always show the word and a shape icon (○ Low, ◆ Moderate, ▲ High, ■ Extreme);
- the "Check before entering" card shows required PPE as our own blue-circle pictograms with labels.

See [docs/ux_review.md](docs/ux_review.md) for the heuristic review and the before/after task timings.

## Usage

```bash
uvicorn shms.asgi:app --reload       # or: make run
```

Open <http://127.0.0.1:8000>. (If port 8000 is busy, add `--port 8765` and open that port instead.) On first start the database is created and filled with a synthesized refinery
(16 reporting areas, 130 selectable equipment items, 14 demo users and a generated six-month history tied to the original 36 equipment items; all cases and assessments are synthetic). Sign in with one of the **demo accounts** below. The password is the
same for all of them and is a documented demo value, **not a secret**: `shms-demo-2026`.

| Username | Person (synthesized) | Role |
|---|---|---|
| `ahmed`, `fatima`, `ravi`, `nadia`, `bilal`, `hessa` | Ahmad, Fatima, Ravi, Nadia, Bilal, Hessa | Employee |
| `khalid`, `mariam`, `omar`, `tariq`, `noura`, `layla` | Digestion, Clarification, Hydrate & Precipitation, Calcination, Workshops & Stores, Laboratory respectively | Area Owner |
| `sara` | safety supervisor | supervisor |
| `yousef` | Yusuf, Refinery Operations Director | Manager (reporting, analysis and photo-feedback inspection) |

Passwords are stored as salted scrypt hashes; sessions are signed cookies (12 h); every form carries a CSRF token.
A database upgraded from an older version has usernames but no passwords: set one with
`python -m shms.tokens set-password <username>`.

Main workflow:

1. **Report** – as *Ahmad* (username `ahmed`): *Report hazard* → take/upload a photo → select equipment or area (try
   `data/samples/`). Photograph the floor or access route for a physical condition, or a person and task for missing PPE.
   SHMS reads GPS latitude/longitude and the original capture timestamp from supported photo EXIF metadata before storing the resized JPEG. Review these in Photo and location, then correct them from the risk step if needed. A timestamp without an offset is shown in camera local time. Missing tags leave fields unavailable. Area and equipment are editable. A unique nearby asset is suggested only when the photo has GPS and the asset register has configured real coordinates. The supplied synthetic map deliberately has no invented GPS coordinates. The server records the submission time independently. Existing databases require the current Alembic head (see *Upgrading an existing database*).
2. **Confirm and score** – A numbered rectangle identifies the head, face or hand associated with a recorded positive PPE check. Open **Enlarge marked photo** to inspect it. **Record a correction** opens the observation editor. The final choice and original result remain available on the case. For a mock check or a result without coordinates, SHMS shows the available text. Then choose the condition you observed or confirm a PPE suggestion, assess both the worst credible consequence and likelihood using exposure and controls. Describe the observation and risk basis once. The calculated risk is shown immediately. Repeated reports provide context and add hotspot intensity without automatically changing likelihood. Answer **Has the hazard been corrected?** Record the temporary response or the evidence and residual risk for independent verification.
3. **Plan, close, verify** – the hazard goes to the Area Owner (e.g. *Khalid* for Digestion); High and Extreme
   hazards, and any hazard with consequence 4 or 5, alert the safety supervisor (*Sara*); the alert says why. The owner
   plans an action (action owner + deadline) and closes it with what was done, the type of control (elimination …
   PPE), residual consequence and residual likelihood. A photo or recorded completion evidence is required. Recurring equipment cases also need an investigation note and source action. A closure is final after independent **verification**. The current Area Owner for the facility, a safety supervisor or the original reporter can review according to their permissions. The person who submitted the repair and anyone who owned or completed a permanent action in that repair cycle cannot verify it. An eligible reviewer may return it to open with a reason. A verified hazard can
   be **reopened** with a reason. Every status change is a rule in `services.ALLOWED_TRANSITIONS` and is kept in
   the audit trail with from/to status, who and when.
   `draft → open → planned → pending verification → closed`, with `pending verification → open` (reject) and
   `closed → open` (reopen).
4. **Monitor.** Home shows the current unclosed cases, with the most severe first. Switch to **My workspace** for personal or assigned work. The supervisor can jump to the queue for each type of decision. Management Overview combines period totals, recurring locations, trends and the supporting cases. A historical period ends on the selected date; work requiring action now is labelled separately.
   The **risk map** (`/site`) shows the Al Taweelah **illustrative concept image** with 16 project-defined reporting
   zones (`shms/config/site_zones.json`; see `docs/site_layout.md` for the image source). It is a **weather-style heat
   map** computed from live data:
   - risk-weighted pins plus zone totals, coloured from pale yellow to red on an absolute scale;
   - filters for status, hazard type and time window;
   - zones with no matching records are hatched "no records – not a statement about conditions", never green;
   - the legend states the scale, calculation, window and denominator.

   Opening, closing or escalating a hazard changes the map on the next page load.
   **Management overview** (`/dashboard`) includes the area × hazard-type matrix and links to the underlying cases and CSV. Existing analysis links remain usable.
   **Hazard register** (`/hazards`): search, status chips with counts, a progress chip, one-click Plan / Close / Verify
   for people allowed to act, and CSV export.
   Every **hazard page** shows the **process flow**: the current stage highlighted, completed stages ticked with who and
   when from the audit trail, and the next action and its owner. *How it works* (`/process`) shows the full flow with
   its side paths.
   **Control-room board** (`/board`, v1.6.0; heat layer v1.7.0): a read-only large-screen page with the heat map, the
   active Extreme/High list and the overdue count. It refreshes every 60 s (pausable), has a dark-background option
   and requires sign-in.
   Select a reporting zone to see its **area profile** (typical hazards and required PPE as pictograms; project
   assumptions), active cases, overdue actions and recent closures.
   **Check before entering** shows area hazards and PPE. The synthetic map does not provide entry-route guidance.
   A selected asset with a registered point starts with a pin on the illustrative map. The reporter can move or clear it. Unknown equipment and missing location evidence can remain unpinned. Photo GPS is separate from the illustrated map point.
   The map groups nearby pins and links to the contributing cases.
   **Concept layout only — roads, equipment and facility positions are indicative and require a verified site plot
   plan.** The illustrated layout, zone codes and PPE lists are project assumptions. 16 reporting areas (BXH, DIG, GRD, CLR, FLT, PRC, EVP, CAL, HYD, ALS, TNK, LIM, PWR, WKS, WTR, LAB). See [site layout](docs/site_layout.md) and
   [desktop and phone screenshots](docs/screenshots/).

**Overdue escalation** (project rule): an open or planned hazard past its target date is escalated to the safety
supervisors (level 1) and, 7 days later, to the manager (level 2), once each. It runs on page loads (at most once a
minute) and can be scheduled, e.g. with cron: `python -m shms.escalate`. Notifications appear in the app and are
also written as `.eml` files to `outbox/`, a **local test mail backend**. The demo uses the reserved `shms.example` domain. A deployment could offer a general staff digest and time-sensitive messages to accountable owners, supervisors and management. That would require an approved recipient directory, authenticated mail transport and verified delivery and retry handling.

Supervisors and the manager also see **AI monitoring** (latency, errors and reporter acceptance against the SLOs
in `shms/config/slo.json`). The JSON API is documented at <http://127.0.0.1:8000/docs>. API calls and the
Prometheus metrics at `/metrics` need a per-user **API token** (only its SHA-256 is stored):

```bash
python -m shms.tokens create sara --label scripts          # prints the token once
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/api/dashboard
```

**Who can see and do what** (enforced on the server, `shms/policy.py` and `shms/services.py`): every page and API
call needs sign-in; confirmed hazards are visible to everyone signed in (a site hazard board); unconfirmed drafts
and their photos only to their reporter and supervisors; photos are served only through `/photos/…` with the same
checks. Every role can report. Managers can inspect photo feedback; only normal-mode safety supervisors may export labels. A supervisor must be distinct from the reporter and proposer to decide a label.

### Run with Docker (optional)

```bash
python scripts/download_models.py          # weights are mounted into the container, not baked in
docker compose up --build                  # http://localhost:8000
docker compose --profile vlm up            # also starts Ollama (then: SHMS_DETECTOR=ollama)
```

The image is built and smoke-tested by CI on every push (verified locally on 2026-11-18: build OK, 2.3 GB, health
check *healthy*, runs as non-root). Compose publishes port 8000; if that port is busy, change `"8000:8000"` to e.g.
`"8765:8000"` in `docker-compose.yml`.

To reset the demo: stop the server and move `shms.db` and `uploads/` aside (e.g. into `backups/`, which git
ignores), or point `SHMS_DATABASE_URL` at a new file such as `sqlite:///shms_demo.db`.

**Upgrading an existing database.** Schema changes are Alembic migrations (`shms/migrations/`). After pulling a new
version, back up the database file and run

```bash
cp shms.db backups/shms_$(date +%F).db     # rollback = put this copy back (and check out the older code)
alembic upgrade head                        # migrates the database in SHMS_DATABASE_URL, keeps all rows
```

The app refuses to start on a database that is not at the newest migration and prints this instruction. Databases
created before migrations existed (no `alembic_version` table) are recognised and upgraded too.

## Testing

```bash
pytest                 # or: make test
```

The test suite runs without a model or GPU (the YOLO tests run automatically when the weights are present); duration depends on the installed extras and hardware. They cover every cell of the risk matrix against the ADOSH-SF Table 3 grid, the alert rules, the hierarchy-of-controls and residual-risk closure fields, the
PPE rules, area-specific PPE checks, idempotent reporting, database constraints and migrations (an old database is
upgraded with identical rows, and the v4.0 re-scoring with its audit events), every state-machine transition and every action from every wrong state, permissions
per role, sign-in, CSRF, API tokens, upload checks, escalation and the test mail outbox, the role home pages and plan
view, the HTTP API end-to-end, the detectors (Ollama mocked at HTTP level), the metric functions against
hand-computed values, the evaluation pipeline on miniature fake datasets, and the experimental feature flag.
GitHub Actions runs lint (`ruff`) and the suite on Ubuntu and macOS with Python 3.11 and 3.12, then builds the
Docker image and smoke-tests the running container.

```bash
ruff check . && ruff format --check .      # lint and formatting
```

v1.4.0 statement coverage is **72%** (2,480 of 3,421 statements on a fresh clone; 2,482 on the development machine). Phase 6 candidate statement coverage was **72%** (2,269 of 3,166 statements). Baseline statement coverage was **71%** for `shms` and `evaluation` together (2,154 of 3,043 statements). Reproduce on the review base with `pytest --cov=shms --cov=evaluation` after installing pytest-cov. [Coverage by module](evaluation/results/phase6_baseline_coverage/statements.md).

## Evaluation

### Data

**SH17** (Ahmad & Rahimi, *Journal of Safety Science and Resilience*, 2024; 8,099 images, 17 PPE / body-part
classes, CC BY-NC-SA 4.0). The released YOLO weights were trained on SH17's training list only; we evaluate on
the **held-out list** (`val_files.txt`, 1,620 images) that the weights never saw.

1. Create a free Kaggle account, open <https://www.kaggle.com/datasets/mugheesahmad/sh17-dataset-for-ppe-detection>,
   click *Download*, and unzip into `~/datasets/sh17` (it must contain `images/`, `labels/`, `val_files.txt`).
   Alternatively, `data/download_from_pexels.py` in the [SH17 repository](https://github.com/ahmadmughees/SH17dataset)
   downloads the images from the original source.
2. Image-level ground truth (hazard present / absent) is derived from the boxes with the same rules the app uses
   (`shms/detection/rules.py`).

### Commands

```bash
export SH17=~/datasets/sh17
python -m evaluation.prepare_sh17 --root $SH17                         # manifest + statistics
python -m evaluation.evaluate --root $SH17 --detector yolo --weights models/sh17_yolo9e.pt --map
python -m evaluation.evaluate --root $SH17 --detector yolo --weights models/sh17_yolo8s.pt --map
python -m evaluation.evaluate --root $SH17 --detector yolo --weights models/sh17_yolo9e.pt --subset
python -m evaluation.evaluate --root $SH17 --detector yolo --weights models/sh17_yolo8s.pt --subset
# vision-language model (needs Ollama): develop on the dev split, then one final run on the test subset
python -m evaluation.evaluate --root $SH17 --detector ollama --prompt v2 --split dev
python -m evaluation.evaluate --root $SH17 --detector ollama --prompt v2 --subset
python -m evaluation.evaluate --root $SH17 --detector ollama --prompt v1 --subset   # first prompt, for comparison
python -m evaluation.compare && python -m evaluation.compare --only-subset
python -m evaluation.release_gate --run yolo_sh17_yolo9e --dry-run  # inspect the decision and preserve owner notes
python -m evaluation.acceptance --run yolo_sh17_yolo9e            # SIMULATED reporter acceptance (proposal criterion)
```

(`make eval-prepare eval-yolo eval-vlm eval-compare SH17=~/datasets/sh17` runs the same.)
Runs are cached in `predictions.jsonl` and resume if interrupted. The subset is a fixed random sample of 300
held-out images (seed 42), used to compare all models on identical images because the VLM is slower.

### Glove suggestions on close-ups

The glove check needs a localized hand. In the photo preview, inspect any numbered evidence box, or record the missing-glove observation manually if the check cannot assess the hand. The reviewer forms record human decisions. Training the detector on those decisions would require a separate training and evaluation exercise.

A paired framing check used one annotated target from each eligible photo in the 100-image SH17 development manifest. The released model localized a missing-glove suggestion on 45/76 bare-hand targets in a tight crop and 60/76 with wider original surroundings. Among 12 annotated gloved targets the model flagged 2 tight crops and none of the wider crops. All 12 wider gloved targets were unassessed. These development photos measure sensitivity to framing; field accuracy on hand-only uploads remains unknown.

```bash
python -m evaluation.hand_framing --root "$SH17" --weights models/sh17_yolo9e.pt --output /tmp/shms-glove-framing.json
```

The [paired results](evaluation/results/glove_framing_development.json) include target, crop and assessment for all three views, including a neutral-padding control.

### Non-functional tests

```bash
python -m evaluation.robustness --root $SH17 --weights models/sh17_yolo8s.pt --device mps   # dark / blur / JPEG / far
# with the app running (SHMS_DETECTOR=yolo); add --url http://127.0.0.1:<port> if it is not on port 8000:
python -m evaluation.load_test --image data/samples/<photo>.jpg --users 1 4 8 --requests 40 --token <API token>
```

`prepare_sh17.py` also checks for **train/test leakage**: exact file overlap and near-duplicate photos
(perceptual hash); add `--drop-near-dups` to `evaluate.py` to score without them.

### Assisted review and confirmation (4 December 2026)

Hind Alhmoudi, the project author, states that she (R1) and two safety supervisors at her company (R2 and R3) each personally assessed the photographs, made their own manual judgements and confirmed every final response. She explains that the electronic forms were prefilled to save time. [Dated author clarification and original file hashes](evaluation/assisted_review_clarification_20261204.json).

All three reviewers confirmed 60 photographs and 180 final responses each: 540 human-confirmed responses in total. The returns show that R1 filled 26 blanks and corrected 2 of 154 ChatGPT suggestions. R2 and R3 received R1’s answers as prefills and changed 5/180 and 2/180 respectively. All three agreed on 175/180 questions (hard hat 59/60, eye protection 56/60, gloves 60/60). Five answers differed across four photos. None selected “uncertain”. R1, R2 and R3 selected “not assessable” 20, 17 and 18 times. Shared prefills may influence agreement. These returns cannot establish blinded independence or detector accuracy. The separate independent-annotation requirement remains open.

The public evidence contains anonymous response-pattern counts, per-reviewer completion counts, source hashes and the five differing question rows across four photo IDs. The supervisors’ names, confirmation timestamps, file-service identifiers and complete individual returns stay private. R1’s identifier was assigned by the coordinator because that export has no rater ID. R2 and R3 have explicit IDs. Each peer’s starting answers matched R1’s final answers cell for cell and by canonical SHA-256. The raw files retain their assisted status. [Results and disagreement table](evaluation/results/assisted_review_20261204/summary.md).

From the project root, anyone can reproduce the tables from the public evidence:

```bash
python -m evaluation.assisted_review summary evaluation/results/assisted_review_20261204/evidence.json > /tmp/shms-assisted-summary.md
diff -u evaluation/results/assisted_review_20261204/summary.md /tmp/shms-assisted-summary.md
python -m pytest tests/test_assisted_review.py
```

To verify privately held originals, set `review_dir` to the directory containing the three returns. The importer validates the study and manifest hashes, IDs, question sets, four allowed labels, per-photo confirmations, overrides and prefill provenance before creating its output. It reads only `human_answers` as responses. An existing output directory is protected against replacement.

```bash
review_dir="$HOME/Downloads"
audit_dir=$(mktemp -d)
python -m evaluation.assisted_review import \
  --r1 "$review_dir/SHMS_AI_Assisted_Backup-2.json" \
  --r2 "$review_dir/SHMS_Assisted_R2_Backup.json" \
  --r3 "$review_dir/SHMS_Assisted_R3_Answers.json" \
  --out "$audit_dir/results"
diff -ru evaluation/results/assisted_review_20261204 "$audit_dir/results"
```

### Label audit

The derived labels are checked by one safety professional (the author) on 100 random held-out images. This
measures agreement between the dataset-derived labels and one expert; it does not create new ground truth and is
not a multi-annotator study. **Completed.** The reviewer agreed with 81/100 hard-hat labels, 61/100 eye-protection labels and 86/100 glove labels. The original export also retains 100 decisions for the rejected vest check. [Audit summary](evaluation/results/SH17_photo_audit.md) · [All scored decisions by category](evaluation/results/label_audit.json).

```bash
python -m evaluation.label_audit build --root $SH17     # writes evaluation/data/label_audit.html
# open it, click Agree/Disagree per label, Download CSV -> evaluation/data/label_audit_results.csv
python -m evaluation.label_audit score                  # accuracy, 95% Wilson CI, Cohen's kappa
```

### Why F1 alone is misleading here

Most SH17 photos show people *without* PPE (the test split has only 154 helmets and 97 safety vests across
1,620 images), so 62–89 % of test photos contain each violation. A model that always answers "violation" would
already score F1 0.76–0.94. Every result therefore also reports **specificity** (share of compliant photos
correctly left alone), **MCC** (0 = no better than always answering "violation") and the always-"yes" F1.

### Results (held-out SH17 split, 1,620 photos; YOLO confidence 0.35; Apple M5 Pro)

| Hazard | Model | Precision | Recall | Specificity | MCC | F1 (always-yes F1) | Release gate |
|---|---|---:|---:|---:|---:|---:|---|
| No hard hat | YOLOv9e | 0.964 | 0.968 | 0.887 | 0.859 | 0.966 (0.864) | ✅ approved – *validated on SH17 only – failed external validation (Hard Hat Workers): unverified suggestion* |
| No eye / face protection | YOLOv9e | 0.959 | 0.957 | 0.934 | 0.891 | 0.958 (0.761) | ✅ approved |
| No gloves | YOLOv9e | 0.965 | 0.957 | 0.885 | 0.833 | 0.961 (0.870) | ✅ approved |
| No hi-vis vest | YOLOv9e | 0.950 | 0.970 | **0.582** | 0.599 | 0.960 (0.942) | ❌ rejected |

YOLOv9e latency p95 0.15 s per photo; YOLOv8s (fallback) is slightly weaker on every hazard (MCC 0.51–0.82).
Full tables with 95 % bootstrap confidence intervals: `evaluation/results/summary_full.md` (all 1,620 photos)
and `summary_subset.md` (the shared 300-photo subset, including the vision-language model).

**Release gate.** `python -m evaluation.release_gate --run yolo_sh17_yolo9e` applies the thresholds in
`evaluation/release_gate.json` (precision ≥ 0.80, recall ≥ 0.75, specificity ≥ 0.80, p95 ≤ 20 s) and writes
`shms/config/ai_release.json`; the app only enables approved hazard types. The vest check wrongly flags 42 % of
the test photos that contain no vest violation (74 of 177), so it is **not released**.
A hi-vis vest check was evaluated and rejected by the release gate (specificity 0.58); it was removed from the app because coveralls are mandatory on site.
The precision/recall
targets were set for this evaluation; the proposal's own AI criteria are reporter acceptance (≥ 80 %, monitored
in the app) and latency (≤ 20 s). The specificity threshold was added after the first test results.

**Vision-language model.** With prompt v1 (refinery framing) Qwen2.5-VL 7B missed two thirds of violations
(recall ≈ 0.33, MCC 0.13–0.25). Prompt v2 removes the framing and asks about each person separately; developed on a
**dev set of 100 training-split images** and run once on the 300-photo test subset, it reached a macro MCC of 0.731
(YOLOv9e 0.823 on the same photos) at 5.6 s per photo (p50). Prompt v2 was written after seeing v1 fail on test
photos, so the test subset is not untouched for its design.

**Simulated reporter acceptance** (the proposal's ≥ 80 % criterion, `evaluation/acceptance.py`): if a reporter keeps
the AI's top suggestion whenever it names a violation that is really in the photo, the simulated acceptance rate is
97.2 % over photos with a released violation (1 450 / 1 492, including 27 photos with no suggestion in the denominator). This is a **simulation** and lenient by construction; real acceptance is recorded per
report and shown on *AI monitoring*.

### External validation and stricter checks (Phase 2)

* **External validation of the hard-hat check – FAIL.** Pre-registered in `docs/external_validation_plan.md` before
  any image was downloaded, run once on 5 000 images of the independent *Hard Hat Workers* dataset (CC0): precision
  **0.281**, recall 0.977, specificity **0.445** (`evaluation/results/external_hardhat_yolo_sh17_yolo9e/`). The model
  misses most hard hats in these small (416 px) photos (it detects about 39 % of them), so it flags compliant workers.
  The SH17 results above do not transfer to this data. **Owner decision (2026-11-18):** the hard-hat check stays
  enabled, but the app labels it everywhere it appears (confirm page, area page, hazard page) as "validated on SH17
  only – failed external validation (Hard Hat Workers): unverified suggestion"; the label comes from the `notes`
  field of `shms/config/ai_release.json`. The release-gate code and results are unchanged; re-running the gate
  rewrites that file and drops the note, which must then be re-added.
  Eye protection and gloves have no external validation (no public labelled set was found that maps to them).
* **Stricter label analysis on SH17** (`evaluation/label_rule_audit.py`): on photos where the relevant body part is
  labelled, specificity is lower than in the released figures – hard hat 0.750 (64 negatives), eye protection 0.828,
  gloves 0.636 (only 11 negatives). Much of the released specificity comes from photos without any person.

### Experimental: unsafe conditions (off by default)

Spilled liquid on the floor and objects obstructing a walkway were tested with the local vision-language model on a
**synthetic** warehouse dataset (CC BY 4.0) under a pre-registered plan (`docs/unsafe_conditions_plan.md`): prompt
tuned on 60 training images, then run once on 186 test images – liquid on the floor: precision 0.976, recall 0.932,
specificity 0.993; obstruction: precision 0.826, recall 0.792, specificity 0.942. Because the images are synthetic,
this is **not** validation for real sites and is never part of the release gate. With `SHMS_EXPERIMENTAL_CONDITIONS=1`
the confirmation page can show an experimental observation. It never pre-selects a physical condition or identifies the substance. Manual reporting works with the flag off and when inference fails.

**External liquid check:** the frozen model missed all five labelled indoor water photos in the versioned Mendeley archive. No inference errors occurred. Recall was 0/5 (descriptive 95% Wilson interval 0–43.4%). There were no dry controls to estimate false alarms. Keep the condition detector experimental. [Protocol and reproduction](docs/external_floor_liquid.md) · [Per-image predictions](evaluation/results/external_floor_liquid_v4/summary.json).

For Docker, start the optional service with `docker compose --profile vlm up -d`, then run `docker compose exec ollama ollama pull qwen2.5vl:7b` and `SHMS_EXPERIMENTAL_CONDITIONS=1 docker compose --profile vlm up -d app`. Restore the default by recreating the app with the flag set to 0.

### Success criteria

| Criterion | Target | Result |
|---|---|---|
| Precision / recall per released hazard (held-out SH17) | ≥ 0.80 / ≥ 0.75 | ✅ 0.96 / 0.96–0.97 (YOLOv9e) |
| Same check on an independent dataset (hard hat only) | ≥ 0.80 / ≥ 0.75 / spec ≥ 0.80 | ❌ precision 0.281, recall 0.977, specificity 0.445 |
| Specificity per released hazard | ≥ 0.80 | ✅ 0.885–0.934; vest 0.582 ❌ → not released |
| AI latency per photo, p95 | ≤ 20 s from upload to suggestion | Historical YOLOv9e detector-only p95 was 0.15 s. The submitted report gives three warm real-model loopback uploads of the same sample on the submission host. Human and field time remain unmeasured. |
| Robustness: F1 drop on dark / blurred / compressed / distant photos | report | ≤ 0.031 (YOLOv8s, `robustness_*.json`) |
| Load: 8 concurrent users | no errors | ✅ 0 errors; p95 371 ms (YOLOv9e), 181 ms (YOLOv8s) (`load_test_*.json`) |
| Train/test leakage | none | ✅ 0 file overlaps, 0 near-duplicates (pre-training overlap of YOLO/Qwen unknown) |
| Reporter accepts AI suggestion without change (proposal) | ≥ 80 % | **Unmet as a measured human objective.** Simulation gave 97.2%; shared-prefill assisted answers cannot establish field acceptance. The app records observations for a future reporter study. |
| New report visible on dashboard | visible on next dashboard request (proposal: within 5 min) | The submission record separately times dashboard visibility and changed heat-map pixels from the start of automated confirmation on three warm real-model uploads |
| Derived test labels agree with expert | report accuracy and κ | 100 photos per category. Agreement and κ were 81%, 0.35 for hard hats, 61%, 0.13 for eyes/face and 86%, 0.55 for gloves. |
| Automated tests and lint | all pass | See the commit-specific submission verification record. Historical Phase 6 suite: 305 tests. |

Detection mAP50 (object level, 17 classes – a different quantity from the image-level results above) measured
with the published weights was 63.6 (YOLOv9e) and 54.9 (YOLOv8s), 6–8 points below the SH17 paper (70.9 / 63.7)
on a split with the same 1,620 images and 15,358 boxes. Device, batch size, image size and the ultralytics
version that saved the weights (8.2.38: 65.0 / 55.9) were tested and do not explain the gap. **Not reproduced;
cause unknown** (details in `docs/verification.md`).

## What is implemented, simulated, experimental or planned

| Status | What |
|---|---|
| **Implemented + tested** | photo report with AI suggestion and manual fallback; risk scoring on the ADOSH-SF v4.0 5 × 5 matrix, alerts for High/Extreme or consequence ≥ 4, control type (hierarchy of controls) and residual risk at closure; workflow draft → open → planned → pending verification → closed with reject/reopen, four-eyes verification and a from/to audit trail; overdue escalation; in-app notifications; sign-in with hashed passwords, signed sessions, CSRF, hashed API tokens, per-object access rules, safe uploads; Alembic migrations; role home pages, process plan, area details, optional pins, equipment history, dashboard, risk-matrix page; AI monitoring and `/metrics`; release gate; offline evaluation on SH17 and the external dataset; Docker image; CI |
| **Simulated** | all people, areas and layout; six-month normal seed and three-year extended review history; reporter acceptance on held-out data; e-mail (written to a local outbox, never sent); demo accounts with one documented password |
| **Experimental** | liquid-on-the-floor and obstructed-walkway check (synthetic warehouse benchmark and a small positive-only external liquid check; flag off by default); the vision-language model as a PPE detector |
| **Human checks done** | Supplementary assisted confirmation on 60 photos by three reviewers with shared prefills (4 December 2026, detailed above); SH17 label audit by the author personally (commit `4693bc8`; single reviewer, not a multi-annotator study); realism review by a refinery safety supervisor, November 2026 – it covered the site layout and the **earlier** synthetic history (v1.4.0 and before); the history was regenerated afterwards in v1.4.1 (realistic frequencies per area, consequences mostly C2–C3, mixed closure controls) and that regenerated history has not been reviewed; risk matrix checked against the ADOSH-SF v4.0 PDF ([source](docs/risk_matrix_source.md)) |
| **Planned / not done** | single sign-on; real refinery photos with multi-annotator labels; external validation of eye protection and gloves |

## Data, privacy and limitations

* All people, areas and records in the app are synthesized; no refinery data is included.
* Photos are processed locally. Description analysis defaults to a local model. Configuring a remote text service sends the description and taxonomy to that service.
* Demo accounts share one documented demo password; a deployment would use the company's single sign-on and set
  `SHMS_SECRET_KEY`. Uploaded photos are checked (JPEG/HEIC/PNG/WebP, ≤ 30 MB, with bounded decoding and resizing) and re-encoded.
* Workers can manually report unsafe acts and conditions, including floor liquid, obstructed access, missing grating and visible corrosion. These use the usual risk, assignment, closure and verification workflow. An open panel does not establish energisation, and surface appearance does not identify a substance. Only area-required, released PPE checks can become the AI's top suggestion.
* Validation on refinery photos and independent human review of project-created labels remain future work. The model cannot certify a site as safe.
* SH17 images come from Pexels (manufacturing settings), not refineries, so field performance may differ.

## Licences of data and models

| Item | Used for | Licence / terms (as stated by the source) |
|---|---|---|
| SH17 dataset (Ahmad & Rahimi 2024), Kaggle `mugheesahmad/sh17-dataset-for-ppe-detection` | evaluation (held-out split), label audit | CC BY-NC-SA 4.0; images from Pexels (Pexels licence notice applies); research and education only. Full dataset downloaded separately; three demonstration images included in data/samples |
| SH17 YOLO weights (`yolo8s.pt`, `yolo9e.pt`, GitHub release v1 of `ahmadmughees/SH17dataset`) | the app's detector, evaluation | no licence is stated in the repository; used here for non-commercial academic evaluation only; not committed (downloaded and checksummed by `scripts/download_models.py`) |
| Ultralytics YOLO | running the weights | AGPL-3.0 |
| Qwen2.5-VL 7B via Ollama (`qwen2.5vl:7b`) | vision-language comparison | Apache 2.0 (`ollama show qwen2.5vl:7b --license`) |
| Hard Hat Workers (Make ML), Hugging Face `Voxel51/hard-hat-detection` | external validation of the hard-hat check | CC0 1.0. Not redistributed here |
| Warehouse Safety Hazard Detection (J. S. Sohal), Hugging Face `Jsohal174/warehouse-safety-hazard-dataset` | experimental unsafe-conditions test | CC BY 4.0; synthetic images (Blender + Google Gemini). Not redistributed here |
| Patil & Bhutad, Mendeley v4, DOI 10.17632/y6zyrnxbfm.4 | external positive-only indoor water challenge | CC BY 4.0; original photos downloaded separately |
| This project's code | – | GNU AGPL-3.0 (`LICENSE`), chosen because the app depends on Ultralytics (AGPL-3.0) |

### Reproducing the external evaluations

The source ZIP includes the derived SH17 reference manifest and evaluation outputs. The full SH17 download requires a free Kaggle account. The recorded SHA-256 values for the original split lists are `b8c7936d6842e8db04423aeb10426240dddb00c28efb90a084c3eae3d0ce6121` for `val_files.txt` and `6599473388c5b2ca68e909a9ab557a36bd829ab562f4852486caacc7ed3aaad9` for `train_files.txt`. Archive repackaging can change a ZIP checksum even when the lists are identical.

For the two Hugging Face datasets, run the following from a disposable evaluation checkout with [uv](https://docs.astral.sh/uv/) installed. The commands pin the revisions recorded by the original downloads. Use your extracted SH17 directory for `SH17`.

```sh
uvx --from huggingface_hub hf download Voxel51/hard-hat-detection --repo-type dataset --revision d11e7d6b69ba1a22422db3230c0415d39a699d7c --include "data/*" samples.json --local-dir ../hardhat_workers
uvx --from huggingface_hub hf download Jsohal174/warehouse-safety-hazard-dataset --repo-type dataset --revision b23808ec287ad4aa377f661f9cbda840e76865e1 --local-dir ../warehouse_hazards
python -m evaluation.external_hardhat --root ../hardhat_workers --sh17 "$SH17" --device cpu
```

The hard-hat reference file `samples.json` has SHA-256 `da9777e7dfede3906cd51a81b6520bc284e05335c39d5e2e82f7223f3be624e3`. Existing prediction files are reused by the external evaluation. To collect new predictions, preserve the released results and use a disposable checkout with a fresh output directory for that run. The [external floor-liquid challenge](evaluation/external_floor_liquid.py) pins the Mendeley v4 DOI and checks its archive hash. The [description-model evaluation](docs/description_classification.md) gives the model digest, frozen inputs and commands for a fresh run or cached rescoring.

## Acknowledgements

SH17 dataset and YOLO weights: H. M. Ahmad and A. Rahimi, <https://github.com/ahmadmughees/SH17dataset>.
Ultralytics YOLO (AGPL-3.0). Ollama and Qwen2.5-VL.
