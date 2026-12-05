# Equipment-first review (v1.9)

This revision implements Hind's usability feedback. It is a local academic prototype with synthetic records, not a surveyed refinery or an operational safety system.

## Launch the correct copy

From the updated repository, with its Python environment active:

```bash
python scripts/start_review.py
# optional, deterministic workflow demonstration without a model:
python scripts/start_review.py --detector mock
```

Open http://127.0.0.1:8766/welcome and choose a role. Select a person, then enter the displayed demo password (123). Direct links return to the requested page after entry. Switching people requires the same step. The launcher chooses YOLOv9e if its weights exist; otherwise it explicitly uses mock predictions. To use real inference, download the documented weights and select `--detector yolo`. The existing model/evidence gate still applies.

The review database is `review-instance/shms_review.db`, with separate uploads/outbox and persistent state. It is not reset on each start. Role preview is opt-in (`SHMS_REVIEW_MODE=1`), requires this isolated data location, and rejects non-loopback HTML requests. The launcher binds to 127.0.0.1 with proxy headers disabled. Ordinary application sign-in, CSRF, API-token authentication and workflow permissions remain enforced outside this mode. Choose one of six employees or six Area Owners, Safety Supervisor Sara or Refinery Operations Director Yusuf. Selecting a persona does not grant extra actions to that role.

## Map and analysis

Home and Site map display the same refinery illustration and 130 selectable equipment records. The site-wide view uses separate text signs for the main processing areas and buildings. A clean illustration restores the small patches previously occupied by printed signs. On area focus or at 1.35× zoom the signs disappear; Fit restores the overview. Equipment tags, hazard pins and report counts remain independent interactive layers. Supervisor Home uses fewer overview signs. Home's risk layer keeps the selected period and role scope. The control-room board uses the overview, and the report pin picker uses the focused drawing for the selected area. Equipment selection opens reporting and history. Manually adjusted pins keep their recorded locations.

The schematic changes display geometry only. Stored equipment coordinates, custom pins and the original 36 seed associations are preserved. Known equipment pins project to the corresponding new glyph; custom pins project proportionally inside the corresponding area. Distances on this schematic are not surveyed distances. The density overlay uses the same projection, so hotspots stay aligned with equipment.

Map and dashboard share site-local dates, area, category and initial risk filters. The management snapshot adds the priority area (outstanding High/Extreme count), most reported type, repeated equipment/type pairs, and a top-8-area by top-5-type frequency matrix. These join the pipeline, aging, closure medians, controls and risk distributions. Matrix cells open the underlying reports with the displayed period, area, category and initial risk selection. Counts are not exposure-adjusted incident rates or proof of causation. A repeated issue is now the same equipment AND hazard type, not just multiple unrelated reports at one asset.

Risk scoring is an inline reference under **Risk guidance**, with the full matrix page retained as documentation. Known area controls are collapsed by default; required PPE is presented as short labelled chips.

## Conditions, task concerns and protection gaps

The original three PPE codes and AI evaluation contracts are unchanged. Their user-facing names are now Head / Eye-face / Hand protection gap. Three manual categories bring the application total to 20: restricted access or line-of-fire concern, equipment-use/isolation concern, and manual-handling task concern. These have no AI validation claim. Historical category codes remain unchanged.

| Observation | Immediate response to record | Follow-up / closure evidence |
|---|---|---|
| Spill / leakage | Access restriction and authorised response | Source investigation, containment repair and inspection |
| Blocked walkway | Controlled clear access | Storage or routing correction and verification |
| PPE protection gap | Task review and suitable protection where required | Availability, suitability, fit and task-design review; effectiveness check |
| Access / line-of-fire concern | Stop or redirect the affected activity under site procedure | Practical access, barriers or task redesign |
| Equipment-use / isolation concern | Escalation to authorised personnel | Competent review of equipment, isolation and work arrangement |
| Handling task concern | Pause and request appropriate assistance | Suitable aid and revised handling arrangement |

The record describes the task/control gap without naming a worker. If the underlying issue persists, leave an assigned action open. If fully corrected, the existing on-the-spot route records evidence and still requires independent verification. No punitive worker ranking is implemented. HSE's human-factors guidance recommends investigating underlying job and organisational contributors rather than stopping at operator error: https://www.hse.gov.uk/humanfactors/topics/humanfail.htm and https://www.hse.gov.uk/humanfactors/topics/investigation.htm (checked 3 December 2026). These are design references, not a local compliance assessment.

## Data and GPS demonstration

Fresh databases generate the original 254-case cohort with reporters assigned by plant. The isolated review database also contains the 390 equipment scenarios (seed 20261204) across approximately three years and six staff examples. Upgrading a recognized legacy seed retains the original reporters and adds one current case per employee. Each is marked synthetic, uses the normal workflow service, and has no AI prediction attached. Its source is `shms/review_seed.py`; scenario generation is idempotent. Synthetic frequencies are invented to exercise filters and must not be used as evidence of refinery safety performance. The new history still needs the author's domain review. Nothing in `evaluation/data` or `evaluation/results` was changed.

Photo time/GPS is extracted before resizing and retained. The first report screen shows editable observation time, an explicit “I am observing this now” button, equipment search and nearby candidates. Current device location is requested only by pressing its button. Photo GPS takes priority; current location is never substituted for an older photo's GPS. Without metadata, no capture timestamp is invented.

The supplied register has no surveyed GPS. In review mode only, the labelled test JPEG at `/report/location-sample.jpg` has EXIF time 3 December 2026 10:00 +04:00 and coordinates (0,0). These map to an in-memory three-asset test fixture, with Pump 210 nearest. Multiple candidates require manual confirmation. The actual register is never updated with these coordinates. Real GPS outside this explicit fixture remains unmapped and equipment is selected manually. This demonstrates plumbing, not real-site positioning accuracy.

## Historical verification of the equipment-first release

Baseline: 616 Python tests passed and Ruff passed. New tests cover non-overlapping SVG geometry, stable IDs/custom pins, local-only role preview and CSRF, unchanged API authentication, all-persona rendering, deterministic history and independent closers, honest nearby fixture handling, capture-time correction with photo-GPS precedence, and same-equipment/type recurrence. Node harnesses cover geometry bounds and existing UI events. Wording assertions were updated because the user explicitly requested protection-gap terminology; workflow/evaluation assertions were retained.

The initial equipment-first verification had no desktop browser or clean-install evidence because that session lacked filesystem and network access. See the verification record beside the submitted PDF for the checks performed on the submitted revision.

On 4 December all three assisted returns were validated and incorporated in the submission report. Independent annotation remains outstanding. [Assisted-review results](../evaluation/results/assisted_review_20261204/summary.md).

Final local verification for this revision: **625 Python tests passed** in 95.39 s (22 existing deprecation warnings); Ruff lint/format passed for 169 Python files; all three Node harnesses passed, including new zoom-anchor/bounds checks. PDFKit opened the 61-page / 184-field review PDF and successfully saved/reopened a temporary test field without changing the delivered blank form.
