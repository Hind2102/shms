# Hazard observation taxonomy

The reporting vocabulary is versioned as `shms-observations-v2.0`. The unit of classification is one observed hazard. Each case has a primary group, a primary category and an applicable subtype. Additional category tags describe the same case. A second hazard in the same description can have a different group, assessment, action owner and closure history.

[Machine-readable definitions, inclusion and exclusion examples, subtype IDs and legacy mapping](../shms/config/observation_taxonomy_v2.json).

## Approved categories

The category ID is stable across views, exports and the text-model schema. Subtype IDs are scoped to the parent category. The form requests a subtype only for categories that list options.

### Unsafe Act

| ID | Category | Subtypes |
|---|---|---|
| `ppe` | Required PPE not worn correctly | Hard hat (`hard_hat`), Eye or face protection (`eye_face`), Gloves (`gloves`), Other required PPE (`other_ppe`) |
| `restricted_entry` | Entering a restricted or exposed area | — |
| `isolation` | Working without confirmed isolation | — |
| `equipment_use` | Using equipment outside approved conditions | — |
| `protective_bypass` | Bypassing a protective measure | — |
| `handling` | Unsafe handling or positioning | — |
| `vehicle_behaviour` | Unsafe vehicle or pedestrian behaviour | — |
| `work_controls` | Required work controls not followed | — |
| `other_act` | Other observed act | — |

### Unsafe Condition

| ID | Category | Subtypes |
|---|---|---|
| `liquid_leak` | Liquid spill or leaking equipment | Liquid of unknown identity (`unidentified_liquid`), Caustic identified by reporter (`reported_caustic`), Other liquid identified by reporter (`other_liquid`) |
| `access_housekeeping` | Obstructed access or poor housekeeping | Obstructed access (`walkway_obstruction`), Other housekeeping concern (`housekeeping`) |
| `walking_surface` | Damaged walking surface or fall protection | Floor opening or missing grating (`floor_opening`), Missing or damaged edge or fall protection (`fall_protection`), Damaged walking surface (`damaged_surface`) |
| `moving_parts` | Exposed moving parts or trapping points | — |
| `damaged_equipment` | Damaged tools, equipment or protective gear | Visible surface corrosion (`corrosion`), Tool or equipment damage (`equipment_damage`), Damaged protective gear (`protective_gear`) |
| `electrical` | Electrical damage or exposed components | — |
| `falling_objects` | Unsecured materials or falling-object potential | — |
| `traffic_separation` | Inadequate vehicle–pedestrian separation | — |
| `chemical_atmosphere` | Chemical, dust or atmospheric concern | Dust release (`dust`), Reported chemical concern (`chemical`), Atmospheric concern (`atmosphere`) |
| `exposure` | Heat, noise or weather exposure concern | Noise exposure (`noise`), Heat or hot-surface exposure (`heat`), Weather exposure (`weather`) |
| `emergency_protection` | Emergency protection unavailable or obstructed | — |
| `pressure_lifting` | Lifting or pressurized-system defect | Steam leakage (`steam_leak`), Other pressure-system defect (`pressure_defect`), Lifting-system defect (`lifting_defect`) |
| `other_condition` | Other physical condition | — |

An act category records a reported observation about an activity. It does not establish misconduct, intent, or whether someone was authorised. PPE observations describe a reported requirement and the visible or described concern. The released photo checks still cover hard hat, eye or face protection and gloves. Appearance cannot establish chemical identity, noise exposure, or the suitability of glove material.

## Historical records and photo checks

Existing case codes, photo-detector codes, evaluation artifacts and audit events retain their original meanings. The old app kept a single category code without a taxonomy-version column. A legacy projection keeps the recorded code and label, leaves the original per-row version unknown and identifies the vocabulary used for the current view. Earlier wording can be inspected in the submitted revision's history. The current projection writes nothing to existing records.

[Pre-change source and legacy category definitions](https://github.com/Hind2102/shms/blob/5a6336f846e5c2b61822abd2b4d6a84dd2c85256/shms/config/taxonomy.json).

| Historical code | Current primary category and subtype | Interpretation |
|---|---|---|
| `no_hard_hat` | Unsafe Act → Required PPE not worn correctly → Hard hat | Read projection |
| `no_eye_protection` | Unsafe Act → Required PPE not worn correctly → Eye or face protection | Read projection |
| `no_gloves` | Unsafe Act → Required PPE not worn correctly → Gloves | Read projection |
| `unsafe_access` | Unsafe Act → Entering a restricted or exposed area | Read projection |
| `unsafe_manual_handling` | Unsafe Act → Unsafe handling or positioning | Read projection |
| `floor_liquid` | Unsafe Condition → Liquid spill or leaking equipment → Liquid of unknown identity | Read projection |
| `caustic_leak` | Unsafe Condition → Liquid spill or leaking equipment → Caustic identified by reporter | Read projection |
| `walkway_obstruction` | Unsafe Condition → Obstructed access or poor housekeeping → Obstructed access | Read projection |
| `floor_opening` | Unsafe Condition → Damaged walking surface or fall protection → Floor opening or missing grating | Read projection |
| `steam_leak` | Unsafe Condition → Lifting or pressurized-system defect → Steam leakage | Read projection |
| `excessive_noise` | Unsafe Condition → Heat, noise or weather exposure concern → Noise exposure | Read projection |
| `hot_surface` | Unsafe Condition → Heat, noise or weather exposure concern → Heat or hot-surface exposure | Read projection |
| `dust_release` | Unsafe Condition → Chemical, dust or atmospheric concern → Dust release | Read projection |
| `electrical_hazard` | Unsafe Condition → Electrical damage or exposed components | Read projection |
| `other_condition` | Unsafe Condition → Other physical condition | Read projection |
| `open_panel` | Needs review | An open machine panel does not specify electrical damage or exposed moving parts. |
| `surface_corrosion` | Needs review | The recorded surface could be equipment, a walking surface or a structure. |
| `work_at_height` | Needs review | The code could describe an activity, a control gap or missing structural protection. |
| `confined_space` | Needs review | The code does not distinguish entry, procedure and atmospheric conditions. |
| `unsafe_equipment_use` | Needs review | The legacy code spans use outside approved conditions and unconfirmed isolation. |
| `no_hi_vis_vest` | Needs review | Retired photo check. Original evaluation and historical migration events retain their documented meaning. |

Unrecognised codes stay visible and are marked for review. In particular, an open panel alone does not identify an electrical exposure or exposed machinery. Historical surface corrosion may have affected equipment or a walking surface. For explicit new observations, the reporter can select corrosion of equipment. Earlier life-saving-rule concerns can be recorded under entry, isolation, equipment use, bypass or work controls when the observation supports the choice. No third reporting group is required.

## Dashboard and export interpretation

- **Submissions represented** counts distinct confirmation receipts among the cases in the selected scope. Submitting a later observation using an earlier photo creates a separate receipt while keeping the original photo-event link. Older cases without a receipt use their shared intake reference, or their own case ID when no such reference exists. A split submission can be represented in more than one filtered area or time period.
- **Distinct hazard cases** counts each selected case once. Each case carries its own assessed risk, response and status.
- **Primary or secondary category counts** count each reporting category once per case. One case with two categories produces two category assignments. Cases requiring historical classification review are still counted as cases and are identified separately.
- **Recorded case-type charts** retain the original leaf-code breakdown for historical comparisons. The current category table includes secondary tags. Map markers and risk totals operate on cases.
- **Filtering** by a current parent category matches its primary or secondary assignment. Previously saved links such as `?category=no_gloves` continue to filter the recorded leaf code. The canonical PPE parent filter is `?category=category%2Fppe`.
- **Register CSV** includes the shared submission ID, case ID, original category code, source version where recorded, view version, primary group/category, subtype, secondary tags and legacy-review flag. The period export gives distinct submissions represented in each area, cases, category assignments and cases needing historical review. The case API and audit JSON expose the same classified case data. The authorised audit package includes the linked text proposals with their exact supporting quotes, model and prompt versions, and the reporter’s decisions. It excludes unlinked suggestions, raw model requests and other cases’ review decisions. If the original single-case form confirms a case after a text analysis, the saved proposals remain visible as unreviewed. A confirmed case category alone supplies no evidence of a decision on those proposals. A historical case without a saved text analysis has no reconstructed proposal.

To check this projection and the resulting filters and counts, run `.venv/bin/pytest tests/test_observation_taxonomy.py tests/test_observation_reporting.py`.
