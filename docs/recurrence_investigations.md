# Occurrence review and investigation

On a confirmed case, open **Compare related reports and verified closures**. The comparison lists matching hazard types on the same registered equipment first. A match within the same area is weaker when either report has unknown equipment. Two different registered assets cannot be joined through an area-only report. The case page also lists sign-offs that precede its observation, including earlier verification cycles on subsequently reopened cases.

The responsible area owner or a safety supervisor selects **Same occurrence**, **Confirmed distinct occurrence of the same issue**, or **Unrelated observations**, and records the supporting reason. The application saves the two case IDs, decision, matching basis, actor and time. Check the existing group before confirming a new distinct occurrence. Multiple observers of the same spill, linked duplicate observations and retries count once. Choosing a different relationship for an already reviewed pair produces a conflict and preserves the recorded decision.

## Academic trigger

The defaults in `shms/config/recurrence.json` are project settings. Three confirmed distinct occurrences within an inclusive 30-day interval open an investigation. A confirmed distinct return after a prior independent closure verification also opens one. The timestamp of each occurrence is the earliest dated report for that event. The rule uses the recorded observation time when available, then confirmation time or historical creation time. An observation time without a UTC offset is interpreted in site time. The investigation saves the time and its basis for each contributing event.

Change `distinct_occurrences`, `window_days`, `return_after_verification` or `investigation_due_days` for future reviews. The initial deadline is seven days from the decision that opens an investigation. Each opening preserves the rule then in force, contributing cases, reasons, qualifying dates and earlier verification where relevant. Historical cases acquire links only through human review. The case risk matrix and first-report high-risk alerts operate independently.

The group shares one active investigation. Its creation immediately alerts the responsible area owner and safety supervisors. When a human-reviewed link joins two investigated groups, work continues in the earliest active investigation and the other record links to it with its history intact. Once an investigation closes, old observations alone cannot trigger another.

## Findings and verification

Open the linked investigation to record the suspected source, established cause and supporting inspection evidence. Five Whys is optional. Record corrective and preventive actions, owner, deadline and planned effectiveness check. **Awaiting effectiveness check** requires a corrective action and a check plan. Closing an investigation also requires evidence and a recorded follow-up result. Saving appends a revision showing the actor, time, status, findings, owner and deadline. The separate case closure workflow still requires evidence and independent verification.

The equipment history links to observations and closure verifications in chronological order. The closure library links verified examples to their subsequent investigation and effectiveness records. A historical correction can inform a new assessment. Site-authorized personnel select actual controls and determine the suitability of maintenance work.

## Reproduce the synthetic Pump 210 example

Run the walkthrough from the project root in the active project environment.

```sh
python scripts/demo_pump_recurrence.py
```

The isolated exercise creates three reports of spilled liquid at `HYD-PU210`, separate shift evidence, temporary measures with conditional supervisor decisions and a return after a verified closure. It records a suspected flange leak, a later inspection establishing the source, work completed by site-authorized maintenance, independent case verification and two follow-up checks. The JSON output identifies the cases, investigation and both academic triggers. All observations and maintenance records are synthetic.

To inspect it in the normal authenticated browser, use a **new** filename. Run the app with the database URL printed by the command and open the investigation path it reports. Sign in with a seeded walkthrough account. The following commands use a database under the temporary directory.

```sh
python scripts/demo_pump_recurrence.py --database /tmp/shms-pump-review.db
SHMS_DATABASE_URL=sqlite:////tmp/shms-pump-review.db uvicorn shms.asgi:app --host 127.0.0.1 --port 8765
```

The browser verification uses separate temporary databases and local mock photo analysis at 1366 × 900 and 390 × 844. It submits a new report, completes the review and repair, verifies independently, and checks the exported audit ZIP, PDF and two photos.

```sh
uv run --no-project --with playwright==1.55.0 playwright install chromium
uv run --no-project --with playwright==1.55.0 --with pypdf --with pillow python scripts/verify_field_workflow.py
```
