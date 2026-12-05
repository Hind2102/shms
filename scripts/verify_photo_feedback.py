"""Exercise photo feedback in Chromium against a disposable, password-authenticated SHMS instance.

Install Playwright's Chromium once with:
    uv run --no-project --with playwright==1.55.0 playwright install chromium
Run from the repository root with project dependencies installed in .venv:
    uv run --no-project --with playwright==1.55.0 python scripts/verify_photo_feedback.py

The browser creates a synthetic image. Both app runs use the same temporary SQLite database
and upload folder. Use --app-python to select another project Python interpreter.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from base64 import b64decode
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
QUEUE = "/monitoring/photo-feedback"


@contextmanager
def server(app_python: Path, folder: Path, port: int, secret: str) -> Iterator[str]:
    base = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ,
        SHMS_DATABASE_URL=f"sqlite:///{folder / 'fixture.db'}",
        SHMS_UPLOAD_DIR=str(folder / "uploads"),
        SHMS_MAIL_OUTBOX=str(folder / "outbox"),
        SHMS_INSTANCE_DIR=str(folder / "instance"),
        SHMS_SITE_PHOTO=str(folder / "no-site-photo.jpg"),
        SHMS_SECRET_KEY=secret,
        SHMS_DETECTOR="mock",
        SHMS_DEMO_MODE="0",
        SHMS_REVIEW_MODE="0",
        SHMS_DEMO_HEADER_AUTH="0",
        SHMS_EXPERIMENTAL_CONDITIONS="0",
        SHMS_RATE_LIMIT_PER_MIN="0",
    )
    command = [str(app_python), "-m", "uvicorn", "shms.asgi:app", "--host", "127.0.0.1", "--port", str(port)]
    with subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL) as proc:
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("The temporary SHMS server exited during startup.")
                try:
                    with urlopen(base + "/api/health", timeout=1) as health:
                        if health.status == 200:
                            break
                except URLError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("The temporary SHMS server did not become ready.")
            yield base
        finally:
            proc.terminate()


def sign_in(page: Page, base: str, username: str) -> None:
    page.goto(base + "/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill("shms-demo-2026")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url(base + "/")


def select_liquid_observation(page: Page) -> None:
    """Explicitly select and confirm the new observation on the enhanced browser form."""
    card = page.locator(".observation-card:visible").first
    expect(card).to_be_visible()
    if card.locator('[data-el="edit"]').is_visible():
        card.locator('[data-el="edit"]').click()
    card.get_by_label("Group", exact=True).select_option("condition")
    card.get_by_label("Search categories").fill("liquid")
    card.get_by_label("Category", exact=True).select_option("liquid_leak")
    card.get_by_label("Subtype", exact=True).select_option("unidentified_liquid")
    card.get_by_role("button", name="Confirm", exact=True).click()


def report(page: Page, base: str) -> int:
    sign_in(page, base, "ahmed")
    page.goto(base + "/report?asset=HYD-PU210")
    expect(page.locator("#equipment-id")).to_have_value("HYD-PU210")
    png = page.evaluate("""() => {
        const c = document.createElement('canvas'); c.width=320; c.height=180;
        const g = c.getContext('2d'); g.fillStyle='#d6dce1'; g.fillRect(0,0,320,180);
        g.fillStyle='#537b9a'; g.beginPath(); g.ellipse(177,118,53,12,0,0,2*Math.PI); g.fill();
        return c.toDataURL('image/png').split(',')[1];
    }""")
    page.locator("#photo").set_input_files(
        {"name": "fixture_no_hard_hat.png", "mimeType": "image/png", "buffer": b64decode(png)}
    )
    page.locator("#time-unknown").check()
    page.get_by_role("button", name="Confirm location and time, then review").click()
    page.wait_for_url("**/confirm")
    select_liquid_observation(page)
    page.locator("input[name=consequence][value='2']").check()
    page.locator("#likelihood").select_option("2")
    page.locator("#assessment-note").fill("Wet flooring on an access route could lead to injury.")
    page.locator("#continue-action").click()
    page.locator("#unable").check()
    page.locator("#no-safe-action").fill("The enclosure requires authorized access.")
    page.get_by_role("button", name="Submit report").click()
    page.get_by_role("link", name="Propose a photo label").click()
    case_id = int(page.url.split("/hazards/")[1].split("/")[0])
    # A description category does not answer any visual question. Propose each label explicitly.
    for category, label in (("floor_liquid", "yes"), ("no_hard_hat", "yes"), ("walkway_obstruction", "uncertain")):
        page.get_by_label("Category to label").select_option(category)
        page.get_by_label("Is this condition visible in the photo?").select_option(label)
        page.get_by_role("button", name="Submit proposal").click()
    expect(page.get_by_role("listitem").filter(has_text="Pending")).to_have_count(3)
    return case_id


def filter_queue(page: Page, area: str, category: str, status: str) -> None:
    page.get_by_label("Area", exact=True).select_option(area)
    page.get_by_label("Photo category").select_option(category)
    page.get_by_label("Review status").select_option(status)
    page.get_by_role("button", name="Apply filters").click()


def review(page: Page, base: str, case_id: int) -> None:
    sign_in(page, base, "sara")
    page.get_by_role("link", name="AI monitoring", exact=True).click()
    page.get_by_role("link", name="Photo feedback", exact=True).click()
    filter_queue(page, "CAL", "no_hard_hat", "pending")
    expect(page.get_by_role("heading", name="No matching photo labels")).to_be_visible()
    filter_queue(page, "HYD", "no_hard_hat", "pending")
    card = page.locator("article")
    expect(card).to_have_count(1)
    expect(card).to_contain_text("Mock")
    expect(card.get_by_role("link", name=f"Case #{case_id}", exact=True)).to_be_visible()
    expect(card.get_by_role("link", name="HYD-PU210")).to_be_visible()
    expect(card.locator("img")).to_be_visible()
    assert card.locator("img").evaluate("async image => { await image.decode(); return image.naturalWidth === 320; }")
    with page.expect_navigation() as full_photo:
        card.get_by_role("link", name=f"Enlarge photo for case #{case_id}").press("Enter")
    assert full_photo.value and full_photo.value.header_value("content-type") == "image/jpeg"
    page.go_back()
    card.get_by_text("Review proposal", exact=True).press("Enter")
    card.get_by_label("Reviewed label").select_option("no")
    card.get_by_label("Photo source you can verify").select_option("synthetic")
    card.get_by_label("Review notes").fill("Generated fixture contains no person.")
    card.get_by_role("button", name="Approve label").press("Enter")
    filter_queue(page, "HYD", "walkway_obstruction", "pending")
    card.get_by_text("Review proposal", exact=True).press("Enter")
    card.get_by_label("Review notes").fill("Fixture has no identifiable walkway.")
    card.get_by_role("button", name="Reject sample").press("Enter")


def verify_persisted(page: Page, base: str, case_id: int, folder: Path) -> None:
    page.goto(base + QUEUE)
    for category, status, note in (
        ("no_hard_hat", "approved", "Generated fixture contains no person."),
        ("walkway_obstruction", "rejected", "Fixture has no identifiable walkway."),
    ):
        filter_queue(page, "HYD", category, status)
        card = page.locator("article")
        expect(card).to_have_count(1)
        card.get_by_text("Review history (1)", exact=True).press("Enter")
        expect(card.get_by_text(note, exact=False)).to_be_visible()
    with page.expect_download() as saved:
        page.get_by_role("link", name="Export approved samples").click()
    dest = folder / "verified-export.zip"
    saved.value.save_as(dest)
    with ZipFile(dest) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert (
            manifest["included_labels"] == 1
            and manifest["excluded"]["pending"] == manifest["excluded"]["rejected"] == 1
        )
        (photo,) = manifest["photos"]
        (label,) = photo["labels"]
        assert label["report_id"] == case_id and label["category"] == "no_hard_hat"
        assert (label["proposed_label"], label["approved_label"], label["photo_origin"]) == ("yes", "no", "synthetic")
        assert label["execution"]["status"] == "mock" and set(archive.namelist()) == {"manifest.json", photo["image"]}
        assert hashlib.sha256(archive.read(photo["image"])).hexdigest() == photo["image_sha256"]
    page.set_viewport_size({"width": 390, "height": 844})
    sign_in(page, base, "yousef")
    page.goto(base + QUEUE)
    expect(page.locator("article")).to_have_count(3)
    expect(page.get_by_role("link", name="Export approved samples")).to_have_count(0)
    assert not page.locator("form input[name=revision]").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-python", type=Path, default=ROOT / ".venv" / "bin" / "python")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shms-feedback-") as temp, sync_playwright() as playwright:
        folder = Path(temp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        secret = secrets.token_urlsafe(32)
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.set_default_timeout(10000)
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on(
                "response",
                lambda response: (
                    errors.append(str(response.status) + " " + response.url) if response.status >= 400 else None
                ),
            )
            with server(args.app_python, folder, port, secret) as base:
                case_id = report(page, base)
                review(page, base, case_id)
            with server(args.app_python, folder, port, secret) as base:
                verify_persisted(page, base, case_id, folder)
            assert not errors, errors
            print(
                f"Chromium {browser.version}: three proposals on case #{case_id}; one corrected approval, one rejection, one pending."
            )
            print("Restart preserved decisions and notes. ZIP contained one verified JPEG and one approved label.")
            print("Keyboard review, enlarged image, filters, manager mobile view and rendered assets passed.")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
