"""Verify the multi-case browser workflow on an isolated server with a deterministic model-API fixture.

Run with the browser dependencies used for tests/frontend/report_intake.py:
    python tests/frontend/description_reporting.py --app-python .venv/bin/python
Use --real-text to call the actual configured text model on the documented development example.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from report_confirmation import _open_draft

from scripts.verify_photo_feedback import select_liquid_observation, server

TEXT = "Liquid beneath Pump 210, a hose across the walkway, and a worker handling material without gloves."
CONDITIONS = [
    ("condition", "liquid_leak", "unidentified_liquid", "Liquid beneath Pump 210"),
    ("condition", "access_housekeeping", "walkway_obstruction", "a hose across the walkway"),
    ("act", "ppe", "gloves", "a worker handling material without gloves"),
]


@contextmanager
def model_service(real):
    if real:
        yield
        return

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.path == "/api/chat" and json.loads(req["messages"][-1]["content"]) == {"description": TEXT}
            if "disposition" in req["format"]["properties"]:
                answer = {"disposition": "observed"}
            else:
                # This fixture serves the supported model grammar. The expected UI cases and risk
                # values below are independent assertions against the actual committed database.
                schema = req["format"]["properties"]["observations"]["items"]
                packed = "choice" in schema.get("properties", {})
                observations = []
                for group, category, subtype, quote in CONDITIONS:
                    choice = (
                        {"choice": f"{category}/{subtype}"}
                        if packed
                        else {"group": group, "category": category, "subtype": subtype}
                    )
                    observations.append({**choice, "quote": quote, "tags": []})
                answer = {"status": "suggestions", "observations": observations}
            output = json.dumps(answer)
            body = json.dumps(
                dict(done=True, done_reason="stop", model=req["model"], message=dict(role="assistant", content=output))
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as model:
        thread = Thread(target=model.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {"SHMS_DESCRIPTION_URL": f"http://127.0.0.1:{model.server_port}"}):
                yield
        finally:
            model.shutdown()
            thread.join()


def complete(browser, base, width, db, evidence_dir):
    page = browser.new_page(viewport={"width": width, "height": 900 if width > 500 else 844})
    uncaught = []
    page.on("pageerror", lambda error: uncaught.append(str(error)))
    try:
        draft = _open_draft(page, base, "fixture_no_gloves.jpg")
        page.locator("#assessment-note").fill(TEXT)
        with page.expect_response(lambda r: r.url.endswith("/observations/suggest"), timeout=180000) as future:
            page.locator("#suggest-categories").press("Enter")
        assert future.value.ok, future.value.text()
        cards = page.locator(".observation-card:visible")
        expect(cards).to_have_count(3)
        for card in cards.all():
            card.get_by_role("button", name="Confirm", exact=True).click()
        if width == 390:
            origin = cards.nth(1)
            origin.get_by_text("Split or combine observations", exact=True).click()
            origin.get_by_role("button", name="Split into two observations").click()
            expect(cards).to_have_count(4)
            split = cards.last
            split.get_by_label("Observation title").fill("Second view of the same hose")
            origin.locator('[data-el="target"]').select_option(index=3)
            origin.get_by_role("button", name="Combine", exact=True).click()
            expect(cards).to_have_count(3)
            origin.get_by_role("button", name="Confirm", exact=True).click()
            origin.get_by_role("button", name="Dismiss", exact=True).click()
            expect(page.locator(".case-assessment:visible")).to_have_count(2)
            origin.get_by_role("button", name="Restore", exact=True).click()
            origin.get_by_role("button", name="Confirm", exact=True).click()
            expect(page.locator(".case-assessment:visible")).to_have_count(3)
        # The explicit photo agreement must associate with the existing PPE observation.
        page.locator("#confirm-suggestion").click()
        expect(cards).to_have_count(3)
        expect(cards.filter(has_text="handling material without gloves")).to_contain_text("also confirmed the photo")
        # Revising the narrative invalidates every description-derived decision, even if each quote still matches.
        page.locator("#assessment-note").fill(TEXT + " Foot traffic continues.")
        page.locator("#continue-action").press("Enter")
        expect(page.locator("#confirm-error")).to_contain_text("current description")
        for card in cards.all():
            card.get_by_role("button", name="Confirm", exact=True).press("Enter")
        # Keep a second classification for one observation without creating a fourth case.
        first = cards.nth(0)
        first.get_by_role("button", name="Edit", exact=True).click()
        first.get_by_text("Secondary categories", exact=True).click()
        first.get_by_role("checkbox", name="Obstructed access or poor housekeeping", exact=True).check()
        first.get_by_role("button", name="Confirm", exact=True).click()
        expect(first.locator('[data-el="classification"]')).to_contain_text("Obstructed access")
        if evidence_dir:
            page.locator("#observation-review").screenshot(
                path=str(evidence_dir / f"{width}-reviewed-observations.png")
            )
        risks = page.locator(".case-assessment:visible")
        for i, panel in enumerate(risks.all()):
            panel.locator(f'input[type="radio"][value="{i + 2}"]').check()
            panel.locator("select").select_option(str(i + 1))
        page.locator("#continue-action").press("Enter")
        expect(page.locator("#action-heading")).to_be_focused()
        actions = page.locator(".case-disposition:visible")
        expect(actions).to_have_count(3)
        for i, action in enumerate(actions.all()):
            if i != 1:
                action.locator('input[value="none"]').check()
                action.locator('[name^="no_safe_action_reason"]').fill(
                    "The synthetic route requires authorized access."
                )
                continue
            action.locator('input[value="corrected"]').check()
            action.locator('[name^="closure_action"]').fill("The synthetic hose was removed from the walkway.")
            action.locator('[name^="control_type"]').select_option("engineering")
            action.locator('[name^="residual_consequence"]').select_option("2")
            action.locator('[name^="residual_likelihood"]').select_option("1")
            action.locator('[name^="residual_assessment_note"]').fill(
                "Walking route is clear; a supervisor must verify."
            )
            action.get_by_text("Use alternative evidence", exact=True).click()
            action.locator('[name^="closure_evidence_note"]').fill(
                "Photography prohibited; inspect the signed work order."
            )
            if not action.locator('[name^="cause_note"]').is_visible():
                action.get_by_text("Source investigation and follow-up", exact=True).click()
            action.locator('[name^="cause_note"]').fill("The hose crossing was confirmed by inspection.")
            action.locator('[name^="source_action"]').fill("Owner recorded the replacement storage location.")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_response(lambda r: r.url.endswith("/observations/confirm")) as submitted:
            page.get_by_role("button", name="Submit report", exact=True).press("Enter")
        assert submitted.value.ok, submitted.value.text()
        page.wait_for_url("**/hazards/*?created=1")
        root = int(draft.split("/")[-2])
        with sqlite3.connect(db) as conn:
            raw_ids, raw_decisions = conn.execute(
                "SELECT case_ids,decisions FROM observation_submissions WHERE draft_id=?", (root,)
            ).fetchone()
            ids = json.loads(raw_ids)
            decisions = json.loads(raw_decisions)
            assert len(ids) == len(set(ids)) == 3 and ids[0] == root
            assert [d["decision"] for d in decisions].count("edited") == 1
            rows = conn.execute(
                "SELECT h.status,h.risk_score,c.category,c.tags,h.photo_path FROM hazards h "
                "JOIN case_classifications c ON c.hazard_id=h.id WHERE c.submission_id=? ORDER BY h.id",
                (ids[0],),
            ).fetchall()
            assert [(s, r, c) for s, r, c, _, _ in rows] == [
                ("OPEN", 2, "liquid_leak"),
                ("PENDING_VERIFICATION", 6, "access_housekeeping"),
                ("OPEN", 12, "ppe"),
            ]
            assert conn.execute(
                "SELECT h.ai_accepted FROM hazards h JOIN case_classifications c ON c.hazard_id=h.id "
                "WHERE c.submission_id=? AND c.category='ppe'",
                (root,),
            ).fetchone() == (1,)
            assert json.loads(rows[0][3]) == ["access_housekeeping"] and len({r[4] for r in rows}) == 1
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"{width}-submitted-case.png"))
            (evidence_dir / f"{width}-submission.json").write_text(
                json.dumps(
                    {
                        "browser": browser.version,
                        "width": width,
                        "cases": ids,
                        "decisions": decisions,
                        "outcomes": [dict(status=r[0], risk=r[1], category=r[2], tags=json.loads(r[3])) for r in rows],
                    },
                    indent=2,
                )
            )
        assert not uncaught, uncaught
        print(
            f"{width}px: 1 submission, 3 cases, 4 primary/secondary assignments; separate scores/statuses; no JS errors."
        )
    finally:
        page.close()


def manual_after_network_failure(browser, base, db):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        draft = _open_draft(page, base, "fixture_clean.jpg")
        desc = "An unidentified liquid is visible beside the pump. Workers use the route."
        page.locator("#assessment-note").fill(desc)
        select_liquid_observation(page)
        page.locator("#correct-context > summary").click()
        area = page.locator("#context-area")
        latest = area.locator('option[data-code="DIG"]').get_attribute("value")
        area.select_option(latest)
        expect(page.locator("#context-equipment")).to_have_value("")
        expect(page.locator(".observation-state")).to_have_text("Confirmed")
        page.route("**/observations/suggest", lambda route: route.abort("connectionfailed"))
        page.locator("#suggest-categories").click()
        expect(page.locator("#suggest-status")).to_contain_text("continue manually")
        expect(page.locator("#assessment-note")).to_have_value(desc)
        page.locator('input[name="consequence"][value="2"]').check()
        page.locator("#likelihood").select_option("2")
        page.locator("#continue-action").press("Enter")
        page.locator("#unable").check()
        page.locator("#no-safe-action").fill("The site procedure requires a permit.")
        page.get_by_role("button", name="Submit report", exact=True).press("Enter")
        page.wait_for_url("**/hazards/*?created=1")
        with sqlite3.connect(db) as conn:
            row = conn.execute(
                "SELECT area_id,equipment_id,risk_score,category_code FROM hazards WHERE id=?",
                (int(draft.split("/")[-2]),),
            ).fetchone()
            assert row == (int(latest), None, 4, "floor_liquid")
        print(
            "390px: corrected location and manual confirmation preserved through a simulated text-service network failure."
        )
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-python", type=Path, required=True)
    parser.add_argument("--real-text", action="store_true")
    parser.add_argument("--evidence-dir", type=Path)
    args = parser.parse_args()
    if args.evidence_dir:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shms-description-browser-") as temp, model_service(args.real_text):
        folder = Path(temp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with server(args.app_python.absolute(), folder, port, secrets.token_hex(32)) as base, sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                print("Chromium", browser.version, "real model" if args.real_text else "fixture model API", flush=True)
                for width in (1366, 390):
                    complete(browser, base, width, folder / "fixture.db", args.evidence_dir)
                manual_after_network_failure(browser, base, folder / "fixture.db")
            finally:
                browser.close()


if __name__ == "__main__":
    main()
