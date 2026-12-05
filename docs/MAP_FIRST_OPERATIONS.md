# Map-first SHMS operations overview

Every role’s Home begins with current unclosed cases by risk and the equipment map. Employees and Area Owners see their assigned cases immediately below. The map can be explored independently. The period calendar and role work follow. Management overview at `/dashboard` adds rankings, detailed tables, supporting cases and CSV downloads. Existing `/analysis` bookmarks open the consolidated view. `/work` provides the current role workspace. All authenticated roles can report a hazard.

## Equipment and location preservation

The approved illustration is `shms/static/site_map/approved_refinery.png`. Its 130 principal selectable equipment records are mapped by `shms/config/approved_map.json`. The original 72 IDs, names and stored coordinates remain intact; 58 additional records have empty history. The original 36-record seed register still produces the same 254 synthetic reports. Adding equipment does not create hazards, measurements or evaluation images.

Display positions align existing default equipment pins with the approved drawing. Custom pins remain at their stored position. Seven retained equipment associations are approximate and are labelled accordingly in the overview inspector. Forty-nine label overlays correct or disambiguate printed illustration labels. This is a synthetic reporting layout, not a surveyed site map or a process-design drawing; decorative pipes/buildings are not individual registered assets. GPS fields remain null until genuine surveyed coordinates are supplied.

## One period definition for map and analysis

`operations.Selection` uses the configured site UTC offset (default +4). The default period is the current month. Choose **From** and **To** on any role’s Home or on Management overview to include both local calendar dates. The maximum lookback is three years. For a period of 15 November through 15 December viewed on 5 December, the calendar retains 15 December and the results cover records available through 5 December. A period that has yet to start has no period results. The trend plots reports received and closures verified and provides the underlying interval counts in a table. It defaults to daily for up to 14 days, weekly for up to 91 days and monthly for longer periods. Users can also choose quarterly or half-yearly grouping. Dates preceding the first recorded site history appear as gaps. Daily ranges longer than 120 days use monthly groups with an explanation.

The map defaults to **outstanding at period end**, including older unresolved carryover. **Reported during period** instead maps cases confirmed in that period, with their state at period end. Area and hazard-type filters apply to both map and analysis. The heat PNG and CSV use the same selection parser. Historical states come from audit transitions, not today's status. Cases without sufficient historical transitions are excluded and counted explicitly. A later reopen can replace a target date; such a case is not classified historically overdue using the replacement deadline.

The demonstration contains about six months of records. Selecting three years exposes the available coverage and empty earlier intervals; it does not fabricate three years of history. Live responsibilities below the charts are clearly separate from the historical selection.

## Colour and hazard layers

| Layer | Meaning |
|---|---|
| Risk zones | Highest stored initial assessed risk among matching cases in an area: Low green, Moderate yellow, High amber, Extreme red. No matching records are neutral/hatched. |
| Report hotspots | Continuous risk-weighted Gaussian concentration at located reports, with a fixed scale. Overlapping reports accumulate. Area-only reports count in totals but create no invented spatial location. |
| Known area hazards | Optional guidance and conditional controls, independent of report counts and heat weights. |

Heat weighting retains score ×2 for open/planned High or Extreme cases, ×1.5 when overdue, ×1 for pending verification and ×0.25 for verified historical cases. Smoothing uses sigma 30 image pixels and a reference weight of 50. Hotspots describe recorded report concentration, not temperature, spill spread, likelihood or a newly assessed risk band. Green is not entry clearance. Actual heat stress would require measurements or weather input and is not implemented here.

## Management measures

- Period reports use confirmation time, falling back to creation time for legacy rows.
- Outstanding, High/Extreme, pending verification and overdue totals describe the selected period end, including carryover.
- Verified closures count distinct cases with verification events during the period. Trend buckets count distinct cases per bucket; a reverified case can appear in more than one bucket.
- The pipeline is the period reporting cohort's status distribution, not a conversion funnel. Its closed share uses that cohort as the denominator.
- Report-to-first-verification and confirmation-to-first-plan display medians and sample sizes. Verification events and plans after the snapshot are excluded.
- On-time first verifications use known risk target dates; superseded deadlines are excluded. This is not the separately recorded action-plan due date.
- Outstanding age, area priorities, Pareto category counts and repeated equipment reports support investigation. These are counts, not exposure-normalized incident rates or proof of common cause.
- Control types and paired initial/residual scores are used only when the stored closure belongs to the relevant first verification cycle. Missing/superseded controls are explicitly unknown. Residual assessments do not establish measured incident reduction.

## Roles and workflow

| Role | Main tasks |
|---|---|
| Every employee, including all other roles | Report → review photo context and AI suggestion → confirm hazard and human risk assessment → record immediate action → track response. |
| Area owner | Prioritise assigned areas, review immediate controls, plan permanent correction with owner/deadline, record completion evidence and residual risk. Recurrence requires source-investigation and correction notes. |
| Safety supervisor | Review cross-site urgent/overdue cases, independently verify or reject closure, and reopen ineffective corrections. Cannot verify own closure. |
| Management | Review spatial concentration, recurrence, backlog and action performance; report hazards and prioritise resources. |

The existing state machine, server permission checks and independent-verification requirement remain authoritative. The reporting employee may verify a completed case if they did not record its closure, matching the existing policy. `/work` displays current immediate-control and permanent-action notes separately.

## Validation and review

New tests cover date boundaries, carryover/cohort distinctions, historical reopen and deadline handling, denominator/median calculations, empty/missing history, display projection, every target's identity and non-overlapping hit radius, heat accumulation, shared filter endpoints and reporting for all roles. Existing tests that assumed 72 assets, the previous image URL, the previous legend or action cards before the map have been updated to the explicitly requested design; seed, migration, evaluation and permission assertions remain.

Run:

```bash
pytest
ruff check .
ruff format --check .
node tests/frontend/map_workspace.cjs
node tests/frontend/operations.cjs
python -m scripts.export_operations_review --out review
```

The offline export uses actual rendered application pages, saved period snapshots and synthetic records. Map exploration works locally; saving and arbitrary filtering require the running app. It is labelled as a read-only design review. Browser visual, touch and accessibility checks still require a live browser; HTTP and Node tests do not replace them. No AI weights, test images, labels, predictions or evaluation results changed in this redesign.
