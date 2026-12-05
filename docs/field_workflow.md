# Field reporting, corrective work and recurrence

## Submit the observation

1. Open **Report a hazard** and take or upload a photo. If photography is unsafe or prohibited, give the reason and describe how the condition will be documented or checked. Choose an area, confirm the equipment when known, and enter the observation time or mark it unknown.
2. Check the original capture time, available photo GPS, selected equipment and location source. Several nearby registered assets require a human choice. Device location is optional and applies when the reporter is at the observation location. The training GPS fixture on the loopback walkthrough uses simulated equipment positions. An area's illustrative map does not supply surveyed coordinates.
3. Review the visible observation. Confirm or correct the AI suggestion, or select a manual hazard category. Assess consequence and likelihood, read their definitions and record the basis for the assessment. The reported score is the selected consequence multiplied by the selected likelihood. Earlier reports supply context for a human assessment.
4. Answer **Have you completed the corrective action?** With **Yes**, describe the action, choose the control type, assess residual consequence and likelihood, explain the change, and attach completion evidence or describe the alternative inspection evidence. A different authorized person must verify the closure. With **No**, record what was done temporarily or explain why immediate action could not safely be taken. SHMS assigns the case and risk-band deadline to the area owner. A specific permanent action can be assigned at submission or from the case afterward.
5. When one image supports an additional hazard, use the additional-observation action on the first confirmed case. The linked case reuses source evidence and needs its own category, risk assessment, response and independent workflow.

## Review temporary controls and track permanent work

A reporter or owner records the hazard addressed, measure actually applied, implementer's name and time, and a human assessment of consequence and likelihood with the measure in place. The submission records the author separately from the implementer. Set a deadline for the supervisor's decision and a time when the temporary measure expires. Both can be the same. The entry forms use site-local time and the case record displays UTC. The original report assessment remains available alongside the temporary and permanent assessments.

A safety supervisor opens the case from **My workspace → Temporary controls awaiting review**, inspects the record, and selects **Accepted**, **Accepted with conditions**, **Rejected**, or **Needs more information**. Every decision needs a reason. Conditional acceptance also needs explicit conditions. The case displays the reviewer, time, conditions, and decision history. Opening an alert only marks that alert read. An owner can submit a replacement and identify the earlier control. An expired measure needs a replacement before it can be accepted. The earlier measure and decisions stay in the case. Independent verification of the permanent closure ends current temporary controls. A subsequent reopening requires a fresh control record for any new temporary measure.

Assign each permanent work item to an existing user with its description and deadline. The assignee, area owner, assigned case owner, or safety supervisor can record progress and completion evidence. Multiple work items may be outstanding. A temporary decision leaves the permanent work open. An independent reviewer can verify closure only after every permanent action has recorded completion evidence. The closure submitter, owners of completed permanent actions, and people who recorded that completion cannot verify the same repair cycle. Rejection keeps the same cycle open. Reopening after independent verification starts a new repair cycle. Legacy case-level action plans remain labelled separately where applicable. Missing historical control and action records are left unknown.

**Checking a repair as an Area Owner.** Open Home → **Closures to verify**. Choose the case, read the repair note and inspect its after-photo or alternative evidence. Describe what you checked and choose **Verify and close**, or use **Reject – back to open** with a reason. An owner can validate a case in a facility currently assigned to them when someone else reported it and they did not participate in that repair cycle. Cases that need another reviewer remain visible separately. A safety supervisor can check these when independent of the repair. Opening the case or reading its alert leaves the closure pending.

**My workspace** and **My queue** show new High/Extreme cases, pending temporary decisions, rejected or expired controls, late reviews, open recurrence investigations, and permanent repairs awaiting verification. A new High/Extreme case stays in the new-report queue until the first documented response following its initial assignment. The case summaries give equipment, initial risk, action owners, deadlines, decision, latest update, and next action. A supervisor sees site-wide cases. An area owner's scope includes their areas and assigned work. Other action assignees see their own active work. Counts are cases and one case may appear in several queues.

## Investigate recurring occurrences

Open the related-report review from the case. Exact equipment and hazard type provide the strongest candidates. When equipment is unknown, an area and hazard-type match is labelled weaker. Review timestamps, descriptions and earlier closure evidence. An authorized area owner or supervisor records one of three findings with a reason: the same occurrence reported again, a distinct recurrence, or an unrelated observation. The same occurrence contributes once even when several people reported it.

The academic configuration opens an investigation after three confirmed distinct occurrences in 30 days, or after a confirmed return following an independently verified closure. A new investigation receives an owner and a target seven days later. Its trigger record preserves the rule and the supporting cases. The investigator can record a suspected source, an established cause with inspection evidence, corrective and preventive actions, and a planned effectiveness check. **Monitoring** keeps the effectiveness check visible. Record its observed result and supporting evidence before closing the investigation. These thresholds are configurable project assumptions.

Run these commands in the project root with the virtual environment active:

```bash
python scripts/demo_pump_recurrence.py
python scripts/verify_field_workflow.py
```

The browser verifier needs Chromium, Playwright, Pillow and pypdf. With the app dependencies already installed in `.venv`, a separate runner can supply those packages:

```bash
uv run --no-project --with playwright==1.55.0 playwright install chromium
uv run --no-project --with playwright==1.55.0 --with pypdf --with pillow python scripts/verify_field_workflow.py
```

The Pump 210 example creates three synthetic spilled-liquid occurrences, records human review, captures the suspected and subsequently investigated flange leak, records a site-authorized repair, and documents the later effectiveness check. The default run uses an in-memory database and prints the case IDs, investigation trigger and outcome. For an inspectable copy, supply a new filename and launch the app with the printed database URL:

```bash
python scripts/demo_pump_recurrence.py --database /tmp/shms-pump-field-demo.db
SHMS_DATABASE_URL=sqlite:////tmp/shms-pump-field-demo.db SHMS_DETECTOR=mock uvicorn shms.asgi:app --host 127.0.0.1 --port 8768
```

Sign in using the synthetic supervisor account documented in the README and open the printed investigation path. The demonstration refuses to overwrite an existing file. The browser verifier uses password-authenticated sessions and synthetic evidence to exercise desktop and mobile layouts, the repair and verification path, and audit downloads. See its terminal output and the submission verification record for the scope of the checks.

## Run escalation independently of page visits

The scheduler uses the same project environment, database, time basis and internal test outbox as the web application. Run from the installed project's root in the active virtual environment. Upgrade existing databases to the Alembic head before starting either process.

```bash
python -m shms.escalate
python -m shms.escalate --interval-seconds 900
```

The first command runs one pass and exits. The second runs immediately and repeats until stopped. The standalone check was exercised on a disposable file-backed case with a pending review, an expired control, and an overdue action. The first pass produced three events and six in-app messages for two recipients. Two subsequent scans produced zero duplicate alerts. A pending decision alerts when its review deadline arrives. Every current control on an active case alerts on expiry, including an accepted one. An incomplete action alerts when due. Each deadline or expiry alerts once per control/action. Recipients include the safety supervisors, area owner, and the person who recorded the control or owns the action. Existing case-level escalation also alerts supervisors after the case deadline and managers after seven days. If two workers overlap, a conditional database update claims each alert once. SHMS records alerts internally. Users with a configured test address also get local `.eml` files. The deadline worker has no external delivery backend.

The Linux systemd units in `deploy/` install a persistent 15-minute timer. They assume the repository is installed at `/opt/shms`, the virtual environment is `.venv`, and the service account is `shms`. Adjust these values and configure the same `SHMS_DATABASE_URL` and `SHMS_MAIL_OUTBOX` as the web app in the project's private environment file before deploying.

```bash
sudo install -m 0644 deploy/shms-escalation.service deploy/shms-escalation.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now shms-escalation.timer
systemctl list-timers shms-escalation.timer
journalctl -u shms-escalation.service
```

Choose the timer or the repeating foreground process. The web application's throttled check remains available as a fallback. On a development machine, running the foreground worker in another terminal works while the browser is closed.

## Synthetic walkthrough

1. In an isolated review database, report an observed issue against a training asset. Select the incomplete corrective-action branch. Enter a synthetic temporary measure, its implementer, implementation time, remaining risk, review deadline and expiry. Assign a permanent action to the area owner.
2. Switch to the safety-supervisor persona. Read the notification and revisit **Temporary controls awaiting review**. Open the control and choose **Needs more information** with a reason. The decision appears in the attention queue and case history.
3. As the owner, submit the clarified replacement with fresh review and expiry times. As the supervisor, accept it with explicit conditions. Confirm that the case and permanent work remain active.
4. Assign a second permanent item with its own owner and deadline. Mark one in progress, then complete both using specific synthetic inspection records as evidence. Record the permanent repair and ask a different authorized reviewer to verify the result.
5. To exercise a timed alert in the walkthrough, set a near-future deadline using the site's displayed local time and run the one-pass command after that time, pointing to the same isolated database. Run it again and compare notifications and the case timeline. The second pass produces no duplicate alert for the same deadline.

Operational examples and dates belong to the synthetic course project. Site-authorized personnel supply actual controls, conditions, deadlines and inspection evidence.
