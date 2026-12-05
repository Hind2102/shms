"""Exercise the first reporting step in Chromium with an isolated database and synthetic photos.

Run with the browser environment used for scripts/verify_photo_feedback.py:
    python tests/frontend/report_intake.py --app-python .venv/bin/python
"""

from __future__ import annotations

import argparse
import io
import json
import re
import secrets
import socket
import sqlite3
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, Page, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from report_confirmation import verify_confirmation

from scripts.verify_photo_feedback import server, sign_in


def fixture_file() -> dict:
    image = Image.new("RGB", (72, 48), "#8b9da6")
    exif = Image.Exif()
    exif[36867] = "2026:12:03 10:11:12"
    exif[36881] = "+04:00"
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)
    return {"name": "intake-fixture.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()}


def submit(page: Page) -> None:
    page.get_by_role("button", name="Confirm location and time, then review", exact=True).click()


def capture_and_retry(browser: Browser, base: str, db_path: Path) -> None:
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        permissions=["geolocation"],
        geolocation={"latitude": 24.6, "longitude": 54.7, "accuracy": 8},
    )
    try:
        page = context.new_page()
        device_calls = []
        page.on(
            "request", lambda request: device_calls.append(request.url) if "/device-context" in request.url else None
        )
        sign_in(page, base, "ahmed")
        page.goto(base + "/scan/DIG-TK110")
        expect(page.locator("#equipment-id")).to_have_value("DIG-TK110")
        expect(page.locator("#equipment-search")).to_have_value(re.compile("DIG-TK110"))
        expect(page.locator("#area-hint")).to_contain_text("Digestion")
        with page.expect_file_chooser() as camera_picker:
            page.get_by_role("button", name="Take photo", exact=True).click()
        assert camera_picker.value.element.get_attribute("capture") == "environment"
        with page.expect_file_chooser() as gallery_picker:
            page.locator(".intake-file").click()
        assert gallery_picker.value.element.get_attribute("capture") is None
        gallery_picker.value.set_files({"name": "bad.jpg", "mimeType": "image/jpeg", "buffer": b"invalid image"})
        expect(page.locator("#photo-status")).to_contain_text("could not be read")
        expect(page.locator("#equipment-id")).to_have_value("DIG-TK110")
        page.locator("#photo").set_input_files(fixture_file())
        expect(page.locator("#photo-context")).to_contain_text("No GPS")
        expect(page.locator("#time-source")).to_contain_text("photo capture time")
        expect(page.locator("#report-observed-at")).to_have_value("2026-12-03T10:11:12")
        assert not device_calls
        finder = page.locator("#equipment-search")
        finder.fill("Pump 210")
        page.locator('[data-equipment="HYD-PU210"]').click()
        expect(page.locator("#area-hint")).to_contain_text("(HYD)")
        page.locator("#pin-picker > summary").click()
        expect(page.locator("#pin-status")).to_contain_text("Pin at")
        page.locator("#device-picker > summary").click()
        page.locator("#use-location").click()
        expect(page.locator("#location-status")).to_contain_text("Device GPS shared")
        assert len(device_calls) == 1
        page.locator("#clear-device").click()
        expect(page.locator("#device-lat")).to_have_value("")
        page.locator("#use-location").click()
        expect(page.locator("#location-status")).to_contain_text("Device GPS shared")
        assert len(device_calls) == 2
        key = page.locator('#hazard-report input[name="idem_key"]').input_value()

        # The request reaches the server and commits. Drop only its response.
        def lose_receipt(route):
            reply = route.fetch()
            assert reply.ok, reply.text()
            route.abort("connectionreset")

        page.route(base + "/report", lose_receipt)
        submit(page)
        expect(page.locator("#intake-error")).to_contain_text("Connection interrupted")
        assert page.locator("#photo").evaluate("input => input.files[0].name") == "intake-fixture.jpg"
        expect(finder).to_have_value(re.compile("HYD-PU210"))
        expect(page.locator("#report-observed-at")).to_have_value("2026-12-03T10:11:12")
        expect(page.locator('#hazard-report input[name="idem_key"]')).to_have_value(key)
        page.unroute(base + "/report", lose_receipt)
        submit(page)
        page.wait_for_url("**/confirm")
        with sqlite3.connect(db_path) as db:
            rows = db.execute(
                "SELECT equipment_id, photo_captured_at, observation_source, location_source, intake_context "
                "FROM hazards WHERE idem_key = ?",
                (key,),
            ).fetchall()
        assert len(rows) == 1
        asset, timestamp, time_source, gps_source, intake = rows[0]
        assert (asset, timestamp, time_source, gps_source) == (
            "HYD-PU210",
            "2026-12-03T10:11:12+04:00",
            "photo",
            "device",
        )
        assert json.loads(intake)["device"]["accuracy_m"] == 8
    finally:
        context.close()


def area_only_exception(browser: Browser, base: str, db_path: Path) -> None:
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    try:
        sign_in(page, base, "ahmed")
        page.goto(base + "/report?asset=HYD-PU210")
        page.locator("#photo").set_input_files(fixture_file())
        expect(page.locator("#photo-context")).to_contain_text("Photo details")
        page.locator("#photo-exception > summary").click()
        page.locator("#photo-reason").fill("Use of a camera is prohibited here.")
        page.locator("#photo-follow-up").fill("Area owner will document the inspection.")
        expect(page.locator("#report-observed-at")).to_have_value("")
        expect(page.locator("#photo")).to_be_disabled()
        page.locator("#photo-exception > summary").click()
        expect(page.locator("#report-observed-at")).to_have_value("2026-12-03T10:11:12")
        expect(page.locator("#photo-reason")).to_be_disabled()
        page.locator("#photo-exception > summary").click()
        page.locator("#time-unknown").check()
        page.locator("#manual-area > summary").click()
        page.locator("#choose-area-only").click()
        expect(page.locator("#equipment-id")).to_have_value("")
        expect(page.locator("#pin-x")).to_have_value("")
        key = page.locator('#hazard-report input[name="idem_key"]').input_value()
        submit(page)
        page.wait_for_url("**/confirm")
        with sqlite3.connect(db_path) as db:
            row = db.execute(
                "SELECT photo_path, observed_at, equipment_id, photo_follow_up, location_source "
                "FROM hazards WHERE idem_key = ?",
                (key,),
            ).fetchone()
        assert row == (None, None, None, "Area owner will document the inspection.", "none")
    finally:
        page.close()


def native_equipment_location(browser: Browser, base: str, db_path: Path) -> None:
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        sign_in(page, base, "ahmed")
        page.goto(base + "/report?asset=HYD-PU210")
        page.locator("#equipment-id").select_option("DIG-TK110")
        page.locator("#photo").set_input_files(fixture_file())
        page.locator("#time-unknown").check()
        submit(page)
        page.wait_for_url("**/confirm")
        case_id = int(page.url.split("/hazards/")[1].split("/")[0])
        with sqlite3.connect(db_path) as db:
            row = db.execute(
                "SELECT h.equipment_id, a.code FROM hazards h JOIN areas a ON a.id = h.area_id WHERE h.id = ?",
                (case_id,),
            ).fetchone()
        assert row == ("DIG-TK110", "DIG")
    finally:
        context.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-python", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shms-report-intake-") as temporary:
        folder = Path(temporary)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with server(args.app_python.absolute(), folder, port, secrets.token_hex(32)) as base, sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                capture_and_retry(browser, base, folder / "fixture.db")
                area_only_exception(browser, base, folder / "fixture.db")
                native_equipment_location(browser, base, folder / "fixture.db")
                verify_confirmation(browser, base, folder / "fixture.db")
                print("Passed intake, failed submission recovery and confirmation checks.")
            finally:
                browser.close()


if __name__ == "__main__":
    main()
