# Site layout — illustrated refinery map

The starting point is the approved `shms/static/site_map/approved_refinery.png` illustration (1672 × 941). Its display derivative, `refinery-art.jpg`, uses image-assisted restoration beneath the original printed signs and equipment badges. The map draws area names and selectable equipment separately in SVG. Overview signs disappear at 1.35× zoom or when focusing an area. The artwork is illustrative, and the reporting coordinates stay in the original frame. It has **130 selectable equipment records**: the original 36 seed assets plus 94 empty-history additions. The previous 72 IDs and stored coordinates remain intact; display positions align them to the new drawing. The home page now leads with this map and period-linked management analysis; see [current operations design](MAP_FIRST_OPERATIONS.md). The blue/white operations workspace keeps the area zoom, equipment inspector, global search, expanded view and independent report/heat/guidance layers.

**Expand an area**, filter **Tanks, silos and basins** or **Pumps**, then select a marker or equipment row. Digestion lists **Tank 1, Tank 2, Tank 3, Tank 4, Tank 5** in numeric order. The **Report new hazard here** action prefills the equipment ID, area and initial pin; the reporter can refine the point. Neither this selection nor the diagram claims to recognize equipment from a photograph.

Compact equipment labels appear for the expanded area, or on hover/focus/selection. Their visibility can be toggled. Hit targets shrink in dense groups so that one tank's target does not cover a neighbouring pump. Counts remain based on the report filters. Search is site-wide and clears the area selection; equipment type filtering is retained until changed or **Whole site** is used. Required PPE and process-hazard guidance remain separate from report counts.

## Equipment and data preservation

- `config/equipment.json` remains byte-for-byte unchanged: the original 36 IDs, names, coordinates and aliases.
- `config/equipment_additions.json` supplies 94 additional fictional records and friendly display labels for selected existing assets. Labels are unique within an area, while IDs are unique site-wide. For example, `DIG-TK110` remains its stored ID/name but displays as Tank 1; `DIG-TK003` is the newly selectable Tank 3. Pump 210 keeps `HYD-PU210` and its DEMO-P13 alias.
- `equipment.all_equipment()` merges both catalogues for reporting, search and history. Explicitly loading the original register is reserved for the deterministic demo seed. Extending the map cannot silently reassign old sample reports to different equipment.
- The new assets start with **zero reports**. They contribute no heat or risk until a report is confirmed. The source illustration repeats DEMO-P16 at cooling water; `PWR-PU018` deliberately has no printed alias, avoiding confusion with `HYD-PU016`.
- All new GPS fields remain null and positions are illustrative. There is no real-photo geolocation without surveyed coordinates.

During the earlier 36-to-72 expansion, at a fixed seed date (`2026-11-25 12:00`), all **254 sample hazard rows, every database column**, were compared before/after this change and matched exactly. The canonical JSON SHA-256 was `215f1521aff479354748a2ea72f2b106425fbf9377cd369694927cbd56fb6da1`. All 47 protected file fingerprints also matched, covering the original register/image and the tracked evaluation data/results. No images, labels, test splits, predictions or reported precision/recall were changed by this map expansion. A richer map is software functionality, not additional model-validation evidence.

Migration `0014_illustrated_asset_pins` remains the latest migration. It preserves custom pins and assessments when upgrading older databases. This map expansion changes no stored IDs or coordinates and needs no additional migration. Back up an existing database before `alembic upgrade head`.

## Archived equipment drawing

The legacy `equipment_plan.svg` remains in the repository for earlier integrations. The current website uses the illustrated map throughout. The archived SVG uses stored catalogue coordinates. To reproduce that archived drawing, run:

```bash
python scripts/generate_equipment_plan.py
```

The generator writes only the SVG. Add future optional equipment to `equipment_additions.json`, use unique area-qualified IDs, confirm positions inside the relevant polygon, then regenerate and test. Do not edit the original catalogue merely to add map detail: the demo seed intentionally uses that catalogue to preserve its history. The legacy `generate_schematic.py` changes coordinates and must not be used for this map.

The Site map limits zoom to two screen pixels per source pixel. Home supports bounded pointer, touch and keyboard zoom. The map is illustrative and not to scale, and offers no route or entry-clearance recommendation.

## Known area hazards and controls

`config/known_area_hazards.json` holds conditional process exposures and controls, accepted as academic examples by the author; site verification remains pending. Every reporting zone has a profile. Outdoor heat guidance applies only to relevant outdoor tasks, not all occupancy. Controls are examples for site assessment rather than evidence of installed measures. Equipment noise is not inferred from a photograph or a live noise measurement.

The **Area hazards** inspector and optional information badges show these profiles. They never create database hazard rows, enter report counts, add heat weights or imply entry clearance. A new spill, leak, failed guard or other defect is recorded against equipment through the normal report/assess/close/verify workflow. Closing that case does not erase the area's process-exposure guidance or equipment history. Existing `area_profiles.json` PPE assumptions remain unchanged.

The heat overlay continues to sum recorded risk weights. Repeated equipment reports accumulate intensity but never automatically choose likelihood or produce a probability of harm. Opacity changes display only. There is no route recommendation.

Real-photo GPS matching requires configured equipment latitude/longitude; all supplied synthetic assets have null GPS. A later upload location never substitutes for photo GPS. The plan is illustrative and not to scale.

## Verification and preview limits

Python tests check one-to-one SVG/register alignment, deterministic generation, untouched original metadata and seeded associations, zero-history additions, numeric tank ordering, distinct click targets, and a real HTTP report against a new tank. Earlier tests retain guidance separation and migration coverage. The Node DOM/event harness checks area expansion, global search, tank/pump filtering, equipment selection/labels, guidance switching, layer controls and per-base zoom caps. These are not a browser visual/accessibility audit. Offline pages are generated from real server templates; reporting/filter forms intentionally do not save or submit. The submission verification record lists the live browser checks for its exact revision.

## Previous site layout (v1.7.0) — historical record

**Illustrative concept image, not a verified site plot plan.** Roads, equipment (DEMO-T/P labels) and facility
positions are indicative.

## Image source

"Illustrative concept image generated by the project author with an AI image tool from a written layout description
and public photographs of an alumina refinery; not a verified site plot plan; equipment labels (DEMO-T/P) are
illustrative; 4664 and 550 labels supplied by the author." (wording confirmed by the owner, 27 Nov 2026)

- Original: `map_proposal/al_taweelah_map.png` (1672 × 941 px, outside the repository). The app serves a WebP copy,
  `shms/static/site_map/al_taweelah_map.webp` (quality 88, 428 KB instead of 2.8 MB).
- No larger version exists. The map's zoom stops at 2 screen pixels per image pixel (`max_zoom_px_per_image_px` in
  the config), where the image still looks sharp: about 2.6× on a 1366 px screen and about 8× on a phone.
- The image's own title strip (top 64 px) is hidden in the app; the page heading and the note above name the site.

## Reporting zones (project-defined)

The 16 reporting zones are **project-defined polygons** traced on the image in its own pixels. They are not a survey
or a plot plan.
- Stored in `shms/config/site_zones.json`, together with the road centre-lines and the south gate used for the
  suggested route.
- The owner approved the boundaries on 27 Nov 2026, with these changes:
  - FLT and PWR keep their codes but take the image's names: "CCL wash (550)" and "Cooling water & utilities
    (4664)";
  - LAB "Laboratory & offices" became the 16th reporting zone;
  - the unlabelled blocks east of Evaporation, and the small building west of it, belong to EVP;
  - no part of the site is outside a zone except the roads.
- Preview: `docs/screenshots/v170_zone_preview.png`, regenerated with `python scripts/site_plan/zone_preview.py`.
- Migration `0011_taweelah_map` renames FLT and PWR, adds LAB and sets each area's bounding box and required PPE.
  Existing report pins keep their relative position inside their zone and are nudged inside the new polygon where
  needed. Nothing is deleted.

| Code | Zone | Code | Zone |
|---|---|---|---|
| BXH | Bauxite storage & handling | ALS | Alumina storage |
| DIG | Digestion | TNK | Caustic & reagents |
| GRD | Grinding & slurry preparation | LIM | Lime handling |
| EVP | Evaporation | PWR | Cooling water & utilities (4664) |
| CLR | Clarification | WKS | Workshops & stores |
| PRC | Precipitation | LAB | Laboratory & offices |
| CAL | Calcination | WTR | Water basins |
| HYD | Hydrate filtration | FLT | CCL wash (550) |

**Pins.** Reporters tap the exact spot. The pin must lie inside the chosen zone's polygon (server-side check), and it
uses the same image-pixel coordinates.

**Area profiles.** Typical hazards and required PPE per zone are project assumptions for the owner to confirm, kept in
`shms/config/area_profiles.json`. They are shown on the check-before-entering card with PPE pictograms.

**Suggested route.** It uses the same rule as before: start at the south gate, follow the road centre-lines and avoid
every road stretch within 30 px of a zone with active High or Extreme hazards. On this image the south gate lies
between the water basins (WTR) and the laboratory (LAB). If either of them is flagged, every approach is closed and the
page says so; the rule is not relaxed for the gate.

---

*History: the v1.5.0 concept map (below) was used up to v1.6.1.*

## Site layout (concept map, v1.5.0) – history

**Concept layout only — roads, equipment and facility positions are indicative and require a verified site plot plan.**

The site map is an **illustrative concept based on public photographs**. It is not a verified plot plan.
- Positions, sizes and distances are indicative.
- Zone codes, zone boundaries and the PPE lists of each zone are **project assumptions**.
- No confidential drawings or geographic survey data were used.

The project owner approved this map on 25 Nov 2026. It replaces the earlier invented schematic.

## Source and generation

| | |
|---|---|
| Image | [`shms/static/ata_concept_map.svg`](../shms/static/ata_concept_map.svg), 1920 × 1080 drawing units, origin top left |
| Generator | [`scripts/site_plan/make_map5.py`](../scripts/site_plan/make_map5.py), copied from the owner's `map_proposal/make_map5.py`. Its only change is an optional output path. It is excluded from ruff so that it stays as approved. |
| Regenerate | `python scripts/site_plan/make_map5.py shms/static/ata_concept_map.svg` |
| Approved file | `map_proposal/ata_concept_map.svg` is byte-identical to the generator output once its embedded C2PA provenance block and an empty `<metadata>` tag are removed (checked 25 Nov 2026) |

The title strip, coast, legend and footer note are part of the image. The app draws its own layers on top:
- overlay strips;
- zone outlines for selection;
- pins;
- the suggested route.

## Zones

[`shms/site_layout.py`](../shms/site_layout.py) reads every `<g id="zone-CODE" data-code data-name
data-reporting data-points>` group from the SVG. The polygons are used for:
- the site plan;
- the dashboard heat map;
- pin validation, which uses point in polygon with the outline counting as inside;
- routing.

| Code | Zone (name from the map) | Reporting | Required PPE (project assumption) |
|---|---|---|---|
| BXH | Bauxite storage & handling | yes | base PPE, dust mask, hearing protection |
| DIG | Digestion | yes | base PPE, face shield over glasses (caustic), chemical gloves |
| GRD | Grinding & slurry preparation | yes | base PPE, hearing protection |
| CLR | Clarification | yes | base PPE, face shield over glasses (caustic), chemical gloves |
| FLT | Security filtration | yes | base PPE, face shield over glasses (caustic), chemical gloves |
| PRC | Precipitation | yes | base PPE, chemical gloves |
| EVP | Evaporation (new) | yes | hard hat, face shield, chemical gloves |
| CAL | Calcination | yes | base PPE, heat-resistant gloves, dust mask |
| HYD | Hydrate filtration (new) | yes | hard hat, face shield, chemical gloves |
| ALS | Alumina storage (new) | yes | hard hat, safety glasses, gloves, dust mask |
| TNK | Caustic & reagents | yes | base PPE, face shield (caustic transfers), chemical suit |
| LIM | Lime handling (new) | yes | hard hat, goggles, gloves, dust mask |
| PWR | Water & utilities | yes | base PPE, hearing protection, arc-rated clothing (switchrooms) |
| WKS | Workshops & stores (new) | yes | hard hat, safety glasses, gloves, hearing protection |
| WTR | Water basins (new) | yes | hard hat, safety glasses, life jacket (near open water) |
| LAB | Laboratory & offices | no – support area, no hazard totals | – |

Base PPE: hard hat, safety glasses, gloves, safety boots, flame-resistant coverall.

AI checks in every zone are limited to the PPE checks the release gate approved.

Migration `0009_ata_site_map`:
- renamed the nine existing areas (codes, ids, hazards and pins kept);
- added the six new zones; each new zone's owner is the owner of a neighbouring process area;
- moved existing report pins proportionally from the old 1200 × 800 rectangles into the new polygons.

## Overlays (unchanged rules)

Each overlay states its calculation, window, site total and number of hazards counted.
- *Open risk*, *Overdue* and *Reports* are shaded relative to the highest zone.
- Hatching means no matching records. It is not a statement about conditions.
- Report volume uses a neutral colour, because it shows how much people report, not danger.
- Pins show active cases with a reported point. Pins within 48 map units of each other in the same zone are grouped.

## Route from the south gate

The road graph is built from the road centre-lines in the map's `<g id="roads">` group:
- the perimeter road;
- the main access road (vertical, east of the process blocks, opening to the south gate);
- the main road above the water basins;
- the service roads.

Lines are split at:
- junctions;
- zone extents;
- zone entrances. An entrance is the zone centre projected onto each road within 30 map units of the zone.

The route starts at the **south gate** (1458, 1000) and uses Dijkstra's algorithm, with edge length in map units.

It avoids every stretch of road beside a zone with an **active High or Extreme** hazard (open, planned or awaiting
verification), whatever the display window or level filter. The route ends at the nearest entrance of the
destination and steps onto its outline.

When there is no route, the panel says why and directs the user to the Area Owner:
- the destination itself has active High or Extreme hazards, or
- the flagged zones block every road approach.

The approved map shows no muster points, so the area card shows none.

Limits: the junction at the south gate is never closed. Rounded road corners are treated as square, which is
indicative only.

**Illustrative routing on a concept layout – follow site rules and permits.** The app has none of the following:
- live access restrictions;
- gas or wind data;
- clearance checks;
- emergency-routing authority.

## Controls

- Select a zone on the map, or choose it under **Check before entering**. The panel shows:
  - required PPE (marked as a project assumption);
  - open hazards;
  - overdue work;
  - recent verified closures;
  - a link for the suggested route.
- Zoom with + and −.
- Pan with the arrow keys or the buttons once zoomed. Pointer users can also drag.
- Home or **Reset view** restores the whole map.
- The map, its controls and the native zone selector work at phone width. `docs/screenshots/audit_ui.py` checks
  390 px and 1366 px with axe-core.
