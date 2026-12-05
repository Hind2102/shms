"""Browser regressions for the last two reporting steps; run through report_intake.py."""

from __future__ import annotations

import io
import re
import sqlite3
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, Page, expect

from scripts.verify_photo_feedback import select_liquid_observation, sign_in


def _photo(name: str) -> dict:
    buffer = io.BytesIO()
    Image.new("RGB", (96, 64), "#aec7be").save(buffer, "JPEG")
    return {"name": name, "mimeType": "image/jpeg", "buffer": buffer.getvalue()}


def _open_draft(page: Page, base: str, photo_name: str = "fixture_no_hard_hat.jpg") -> str:
    sign_in(page, base, "ahmed")
    page.goto(base + "/report?asset=HYD-PU210")
    page.locator("#photo").set_input_files(_photo(photo_name))
    page.locator("#time-unknown").check()
    page.get_by_role("button", name="Confirm location and time, then review", exact=True).click()
    page.wait_for_url("**/confirm")
    return page.url


def _assess(page: Page) -> None:
    page.locator('input[name="consequence"][value="3"]').check()
    page.locator("#likelihood").select_option("2")
    page.locator("#assessment-note").fill("Regular foot traffic on the wet route exposes workers to a fall.")


def _check_recovery(browser: Browser, base: str, db_path: Path) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        url = _open_draft(page, base)
        page.get_by_role("button", name="Confirm suggestion").press("Enter")
        expect(page.locator('.observation-card [data-el="classification"]')).to_contain_text("Hard hat")
        page.get_by_role("button", name="Record a correction").press("Enter")
        expect(page.get_by_label("Group", exact=True)).to_be_focused()
        expect(page.locator(".observation-card:visible")).to_have_count(1)
        select_liquid_observation(page)
        _assess(page)
        page.locator("#continue-action").press("Enter")
        expect(page.locator("#action-heading")).to_be_focused()
        page.locator("#fixed").check()
        page.locator("#act").fill("Repaired a leaking coupling and inspected the dry walkway.")
        page.locator("#fx-control").select_option("engineering")
        page.locator("#fx-res").select_option("2")
        page.locator("#fx-res-likelihood").select_option("1")
        page.locator("#fx-basis").fill("The coupling passed the leak test. Staff still use the route.")
        if page.locator("#fx-cause").is_visible():
            page.locator("#fx-cause").fill("Inspection located the leak at a worn coupling.")
            page.locator("#fx-source-action").fill("Replaced the coupling and scheduled an inspection.")
        image = _photo("after.jpg")
        # The browser retains even a rejected file until the reporter chooses its replacement.
        page.locator("#cphoto").set_input_files({**image, "buffer": b"invalid image"})
        page.locator("#back-risk").press("Enter")
        expect(page.locator("#risk-heading")).to_be_focused()
        expect(page.locator('.observation-card [data-el="classification"]')).to_contain_text(
            "Liquid of unknown identity"
        )
        expect(page.locator("#risk-preview")).to_contain_text("Moderate")
        page.locator("#continue-action").press("Enter")
        expect(page.locator("#fixed")).to_be_checked()
        assert page.locator("#cphoto").evaluate("field => field.files[0].name") == "after.jpg"
        submit = page.get_by_role("button", name="Submit report", exact=True)
        expect(submit).to_have_count(1)
        submit.press("Enter")
        expect(page.locator("#confirm-error")).to_contain_text("could not be read")
        expect(page.locator("#act")).to_have_value("Repaired a leaking coupling and inspected the dry walkway.")
        assert page.locator("#cphoto").evaluate("field => field.files[0].size") == len(b"invalid image")
        page.locator("#cphoto").set_input_files(image)

        def lose_receipt(route):
            assert route.fetch().ok
            route.abort("connectionreset")

        submit_url = url.removesuffix("/confirm") + "/observations/confirm"
        page.route(submit_url, lose_receipt)
        submit.press("Enter")
        expect(page.locator("#confirm-error")).to_contain_text("Connection interrupted")
        assert page.locator("#cphoto").evaluate("field => field.files[0].size") == len(image["buffer"])
        page.unroute(submit_url, lose_receipt)
        submit.press("Enter")
        # An identical retried batch now replays its original receipt and case number.
        page.wait_for_url(re.compile(r"/hazards/\d+\?created=1$"))
        case_id = int(page.url.split("/hazards/")[1].split("?")[0])
        with sqlite3.connect(db_path) as db:
            state = db.execute("SELECT status, category_code FROM hazards WHERE id = ?", (case_id,)).fetchone()
            assert state == ("PENDING_VERIFICATION", "floor_liquid")
            assert db.execute(
                "SELECT count(*) FROM hazard_events WHERE hazard_id = ? AND kind = 'confirmed'", (case_id,)
            ).fetchone() == (1,)
    finally:
        page.close()


def _check_glove_confirmation(browser: Browser, base: str) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        url = _open_draft(page, base, "fixture_no_gloves.jpg")
        accept = page.locator('[data-confirm-photo="no_gloves"]')
        accept.click()
        expect(accept).to_have_text("Confirmed · Missing gloves")
        expect(page.locator('input[name="consequence"]').first).to_be_focused()
        expect(page.locator('input[name="consequence"]:checked')).to_have_count(0)
        expect(page.locator("#likelihood")).to_have_value("")
        page.locator('input[name="consequence"][value="3"]').check()
        page.locator("#likelihood").select_option("2")
        page.locator("#assessment-note").fill("Handling material with bare hands could cause a cut.")
        page.locator("#continue-action").click()
        expect(page.locator("#action-heading")).to_be_focused()
        page.locator("#unable").check()
        page.locator("#no-safe-action").fill("Only the task lead can stop work here.")
        page.get_by_role("button", name="Submit report", exact=True).click()
        page.wait_for_url(re.compile(r"/hazards/\d+\?created=1$"))
        page.goto(url)
        expect(page.get_by_text("Photo finding confirmed by reporter", exact=True)).to_be_visible()
        expect(page.locator("[data-confirm-photo]")).to_have_count(0)
    finally:
        page.close()


def _check_native(browser: Browser, base: str) -> None:
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        _open_draft(page, base)
        page.locator("#cat").select_option("floor_liquid")
        _assess(page)
        page.locator("#unfixed").check()
        page.locator("#immediate-action").fill("Abandoned temporary control entry.")
        page.locator("#unable").check()
        page.locator("#no-safe-action").fill("Restricted access requires the area owner's permit.")
        page.get_by_role("button", name="Submit report", exact=True).click()
        page.wait_for_url(re.compile(r"/hazards/\d+\?created=1$"))
        expect(page.get_by_text("Report submitted.", exact=False)).to_be_visible()
    finally:
        context.close()


def _check_photo_fit(browser: Browser, base: str) -> None:
    """Exercise both aspect-ratio limits before and after an ordinary upload."""
    for width, size in [(1366, (180, 2000)), (390, (2000, 180))]:
        page = browser.new_page(viewport={"width": width, "height": 844})
        try:
            sign_in(page, base, "ahmed")
            page.goto(base + "/report?asset=DIG-TK110")
            buffer = io.BytesIO()
            Image.new("RGB", size, "#aec7be").save(buffer, "JPEG")
            page.locator("#photo").set_input_files(
                {"name": "empty_clean.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()}
            )
            preview = page.locator("#photo-preview")
            expect(preview).to_be_visible()
            preview.evaluate("img => img.decode()")
            selected = preview.bounding_box()
            assert selected and selected["height"] <= 145 and selected["width"] <= min(448, width)
            page.locator("#time-unknown").check()
            page.get_by_role("button", name="Confirm location and time, then review").click()
            page.wait_for_url("**/confirm")
            photo = page.locator(".ppe-evidence .ppe-picture img")
            photo.evaluate("img => img.decode()")
            shown = photo.bounding_box()
            assert shown and shown["height"] <= 224 and shown["width"] <= min(448, width)
            assert abs(shown["height"] - shown["width"] * size[1] / size[0]) < 1
            enlarge = page.get_by_role("link", name="Enlarge observation photo")
            enlarge.click()
            dialog = page.get_by_role("dialog", name="Enlarged photo")
            enlarged = dialog.locator("img")
            expect(enlarged).to_be_visible()
            enlarged.evaluate("img => img.decode()")
            fitted = enlarged.bounding_box()
            dialog.get_by_role("button", name="Zoom in").click()
            zoomed = enlarged.bounding_box()
            assert fitted and zoomed and zoomed["width"] >= fitted["width"] * 2 - 1
            dialog.get_by_role("button", name="Fit photo").click()
            assert abs(enlarged.bounding_box()["width"] - fitted["width"]) < 1
            page.keyboard.press("Escape")
            expect(enlarge).to_be_focused()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            page.close()


def verify_confirmation(browser: Browser, base: str, db_path: Path) -> None:
    _check_recovery(browser, base, db_path)
    _check_glove_confirmation(browser, base)
    _check_native(browser, base)
    _check_photo_fit(browser, base)
