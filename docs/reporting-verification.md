# Field reporting and release verification

| Previous field or step | Current interaction | Reason |
|---|---|---|
| Area plus equipment selection | Search across equipment, scan a label or pick from the map. Equipment identifies the area. Choose a reporting area alone for an unidentified asset. | Avoid asking for location twice. |
| Repeated area, equipment, time and coordinates | Review captured context once. An explicit correction disclosure remains available at the risk step. | Preserve operator corrections and original metadata with less repeated input. |
| Original capture, device GPS, map pin and camera settings | Show source and uncertainty. Device sharing and map adjustments open on request. | Device location is a separate observation. The layout has illustrative positions. |
| Detailed inference output and learning guidance | Present the eligible suggestion or a short assessment outcome. Technical details, matrix and site guidance expand on demand. | Keep the hazard choice and safety limitation visible. |
| Description and risk rationale | Enter one observation describing harm, exposure and existing controls. The server records that entry in both original fields for this form. | Preserve searchable evidence and human risk reasoning. |
| All control and follow-up fields together | Choose corrected, temporary control, or no safe action possible. Only the selected branch is submitted by the enhanced form. | Avoid irrelevant questions. Both initial and residual risk are chosen by the person. |
| Reporter’s optional permanent-work plan | The Area Owner assigns and dates work from the case after routing. | Preserve accountability without delaying the report. |
| Re-entering a temporary control’s implementer and time | “I applied it just now” records the signed-in person and current site time only when selected. Both fields remain editable. | One explicit action can supply two facts. |
| Expiry, alternative evidence and recurring-equipment source questions | Use the review time as expiry unless a later expiry is entered. Alternative evidence is explicit. A corrected recurring-equipment case still requires source investigation and follow-up. | Keep additional evidence where it changes a decision. |
| Repeating a submission after a lost response | The draft key, case revision, selected files and entered fields support retries in the open form. After a competing or already completed decision, open the latest case. | Avoid duplicate cases and stale updates. Closing or reloading a tab can discard unsent changes. |

## Measured reporting effort

The comparison began at the Pump 210 reporting link on the previous master (`28e2852`). A worker with the same synthetic JPEG selected “time unknown”, changed a mock PPE suggestion to floor liquid, and recorded the same observation and risk basis. Each version used a separate seeded database. The table shows logical form interactions in authenticated Chromium, including stage navigation. Selecting an option counts as one interaction. Browser chrome, scrolling, sign-in and opening the preselected link are outside the count.

| Response | Required facts before / after | Value-setting actions for the same evidence | All interactions before / after |
|---|---:|---:|---:|
| No safe action possible | 8 / 8 | 9 / 8 | 11 / 11 |
| Temporary control | 13 / 13 | 14 / 12 | 16 / 15 |
| Corrected on recurrent equipment | 15 / 15 | 16 / 15 | 18 / 18 |

The earlier optional description was filled to carry the same information. Equipment and area came from the link in both versions. The temporary path used “I applied it just now”. The corrected path included an after-photo and the two required recurring-equipment source entries. The old two input screens became three focused stages, followed in both versions by the case receipt. The new stages ask for the same essential facts.

At 390 × 844, the visible main text in the ready photo step changed from 184 to 82 words, the risk step from 475 to 132, and the no-safe-action screen from 584 to 108. These counts describe the scripted states with optional details collapsed. Initial risk and response were previously on the same scrolling page. All 24 attempts per version completed across phone and desktop dimensions. Three timed runs per path and width gave sub-half-second automated medians in both versions. The revised form took longer in these scripted comparisons. This exercise establishes less reading and scrolling. Human reporting time and acceptance remain unmeasured.

## Reproduce the checks

From the project root, activate the documented environment, then run:

```sh
pytest -ra
ruff check .
ruff format --check .
for name in operations workspace_live map_workspace blind_review; do node "tests/frontend/$name.cjs" || exit 1; done
python scripts/verify_submission.py workflow
python scripts/verify_submission.py fallback
python scripts/verify_submission.py real
uv run --no-project --with playwright==1.55.0 playwright install chromium
uv run --no-project --with playwright==1.55.0 --with pypdf --with pillow python scripts/verify_field_workflow.py --app-python .venv/bin/python
uv run --no-project --with playwright==1.55.0 --with pillow python scripts/verify_photo_feedback.py --app-python .venv/bin/python
uv run --no-project --with playwright==1.55.0 --with pillow python tests/frontend/report_intake.py --app-python .venv/bin/python
```

The live checks use temporary databases, fixture photos and separate sessions. The real check requires the documented YOLO weights. The fallback check starts with unavailable weights. Browser automation time measures execution on loopback and excludes a person's decision time. The submission verification record contains the release measurements and screenshots.

## Publish a later revision

Inspect local status and fetch first. Back up private evidence and the prior submission. Branch, run checks, commit only intended source and open a PR. Wait for the required checks and review, merge, then fast-forward the original checkout. Compare the merged tree with the tested PR tree. Local edits reach GitHub through this process.

Freeze the full merge commit. Build the source with `git archive`, extract it, compare every tracked file with Git, and repeat setup and verification there. Run `python scripts/render_final_report.py --help` for the report inputs. Supply the actual full commit and measured test and timing results. Check rendered pages and links, GitHub access, archive checksum and both running SHMS processes before replacing the previous submission files.
