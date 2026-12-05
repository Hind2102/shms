"""Exercise the field workflow in password-authenticated desktop and mobile Chromium.

Run from the project root after installing the project dependencies in .venv:
    uv run --no-project --with playwright==1.55.0 --with pypdf --with pillow python scripts/verify_field_workflow.py
Install Chromium once with: uv run --no-project --with playwright==1.55.0 playwright install chromium
Optional --evidence-dir saves viewport screenshots and the two synthetic case packages.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw
from playwright.sync_api import Page, expect, sync_playwright
from pypdf import PdfReader
from verify_photo_feedback import ROOT, server, sign_in

PUMP = "HYD-PU210"
INITIAL_BASIS = "Synthetic frequent route use; barrier limits approach."
RESIDUAL_BASIS = "Synthetic post-repair checks found a dry walking route."
WORK = "Synthetic work order P210-B: site-authorized maintenance repaired the inspected flange."
FINDING = "The synthetic inspection located the leak at the flange."
CHECK = "Two simulated follow-up rounds recorded a dry route and no fresh liquid."


def photo(after: bool) -> dict:
    image = Image.new("RGB", (320, 180), "#d9e1e3")
    draw = ImageDraw.Draw(image)
    draw.text((12, 12), "SYNTHETIC PUMP 210 - AFTER" if after else "SYNTHETIC PUMP 210 - BEFORE", fill="black")
    if not after:
        draw.ellipse((80, 115, 173, 146), fill="#60829c")
    data = io.BytesIO()
    exif = Image.Exif()
    exif[315] = "Synthetic test metadata to remove"
    image.save(data, format="JPEG", exif=exif)
    return dict(
        name=f"synthetic-pump-{'after' if after else 'before'}.jpg", mimeType="image/jpeg", buffer=data.getvalue()
    )


def snapshot(page: Page, directory: Path | None, label: str) -> None:
    width = page.viewport_size["width"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"{label} overflows at {width}px"
    if directory:
        page.screenshot(path=directory / f"{width}-{label}.png", animations="disabled")


def report(page: Page, base: str, evidence: Path | None) -> int:
    sign_in(page, base, "ahmed")
    page.goto(base + f"/report?asset={PUMP}")
    page.locator("#photo").set_input_files(photo(False))
    expect(page.locator("#photo-context")).to_contain_text("Photo details")
    expect(page.locator("#equipment-id")).to_have_value(PUMP)
    page.locator("#report-now").press("Enter")
    expect(page.locator("#report-observed-at")).not_to_have_value("")
    snapshot(page, evidence, "report")
    page.get_by_role("button", name="Confirm location and time, then review", exact=True).press("Enter")
    page.wait_for_url("**/confirm")
    if page.locator("#change-suggestion").is_visible():
        page.locator("#change-suggestion").click()
    page.locator("#cat").select_option("floor_liquid")
    page.locator("input[name=consequence][value='4']").check()
    page.locator("#likelihood").select_option("2")
    note = page.locator("#assessment-note")
    assert note.evaluate("field => field.required && !field.checkValidity()")
    note.fill(INITIAL_BASIS)
    expect(page.locator("#risk-preview")).to_contain_text("High")
    page.locator("#continue-action").press("Enter")
    page.locator("#unfixed").check()
    page.locator("#immediate-action").fill("Synthetic team restricted the affected access route.")
    form = page.locator("#confirm-form")
    form.locator("[name=implemented_by]").fill("Synthetic area team")
    site_now = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=4)
    form.get_by_text("Set a later expiry (optional)", exact=True).press("Enter")
    for name, delta in [("implemented_at", -1), ("review_at", 60), ("expires_at", 120)]:
        form.locator(f"[name={name}]").fill((site_now + timedelta(minutes=delta)).isoformat(timespec="minutes"))
    form.locator("[name=temporary_consequence]").select_option("4")
    form.locator("[name=temporary_likelihood]").select_option("1")
    snapshot(page, evidence, "assess")
    page.get_by_role("button", name="Submit report", exact=True).press("Enter")
    expect(page.get_by_text("Report submitted.", exact=False)).to_be_visible()
    return int(re.search(r"/hazards/(\d+)", page.url)[1])


def control_and_investigation(page: Page, base: str, case_id: int, prior: int, evidence: Path | None) -> int:
    sign_in(page, base, "sara")
    page.goto(f"{base}/hazards/{case_id}")
    review = page.locator("#temporary-controls")
    review.get_by_text("Record supervisor decision", exact=True).press("Enter")
    review.locator("select[name=decision]").select_option("accepted_with_conditions")
    review.locator("[name=reason]").fill("Synthetic on-site review confirmed access restriction.")
    review.locator("[name=conditions]").fill("Retain restriction until inspected by authorized maintenance.")
    review.get_by_role("button", name="Save supervisor decision").press("Enter")
    expect(review.locator("dd").filter(has_text="Accepted with conditions").first).to_be_visible()
    page.get_by_role("link", name="Compare related reports and verified closures").press("Enter")
    expect(page.get_by_role("heading", name="Verified closures before this observation")).to_be_visible()
    candidate = page.locator("article").filter(has=page.get_by_role("link", name=f"Case #{prior}", exact=True))
    candidate.locator("summary").press("Enter")
    candidate.locator("[name=decision]").select_option("repeat")
    candidate.locator("[name=reason]").fill(
        "Fresh synthetic spill after separately timed independent sign-off and a dry interval."
    )
    candidate.get_by_role("button", name="Record decision").press("Enter")
    page.get_by_role("link", name=re.compile(r"Investigation #\d+ · Open$")).press("Enter")
    inv_id = int(page.url.split("/")[-1])
    expect(page.get_by_text("Why it opened", exact=True)).to_be_visible()
    page.locator("[name=suspected_cause]").fill("A flange leak is suspected from the spill location.")
    page.get_by_role("button", name="Save investigation").press("Enter")
    page.locator("[name=established_cause]").fill(FINDING)
    page.locator("[name=evidence]").fill("Synthetic inspection P210-B and the maintenance record.")
    page.locator("[name=corrective_action]").fill(WORK)
    page.locator("[name=preventive_action]").fill("Schedule follow-up inspection of the repaired connection.")
    page.locator("[name=effectiveness_plan]").fill("Compare two independent follow-up shift inspections.")
    page.locator("[name=status]").select_option("monitoring")
    page.get_by_role("button", name="Save investigation").press("Enter")
    expect(page.get_by_role("heading", name="Monitoring investigation")).to_be_visible()
    snapshot(page, evidence, "investigation")
    return inv_id


def repair_and_verify(page: Page, base: str, case_id: int, inv_id: int) -> None:
    sign_in(page, base, "omar")
    page.goto(f"{base}/hazards/{case_id}")
    actions = page.locator("#permanent-actions")
    actions.get_by_text("Assign a permanent action", exact=True).press("Enter")
    actions.locator("[name=description]").fill("Inspect the suspected source and arrange an authorized repair.")
    deadline = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1, hours=4)
    actions.locator("[name=due_at]").fill(deadline.isoformat(timespec="minutes"))
    actions.get_by_role("button", name="Assign action", exact=True).press("Enter")
    page.locator("#permanent-actions").get_by_role("button", name="Mark in progress").press("Enter")
    page.locator("#permanent-actions [name=evidence]").fill(WORK)
    page.get_by_role("button", name="Record completion", exact=True).press("Enter")
    form = page.locator("#close-form")
    form.locator("[name=action]").fill(WORK)
    form.locator("[name=control_type][value=engineering]").check()
    form.locator("[name=residual_consequence]").select_option("4")
    form.locator("[name=residual_likelihood]").select_option("1")
    form.locator("[name=residual_assessment_note]").fill(RESIDUAL_BASIS)
    form.locator("[name=cause_note]").fill(FINDING)
    form.locator("[name=source_action]").fill(WORK)
    form.locator("[name=closure_evidence_note]").fill("Synthetic completed work order P210-B and restart inspection.")
    form.locator("[name=photo]").set_input_files(photo(True))
    form.get_by_role("button", name="Close hazard").press("Enter")
    expect(page.locator("#close-form")).to_have_count(0)
    sign_in(page, base, "sara")
    page.goto(f"{base}/hazards/{case_id}")
    page.locator("#verify-form [name=note]").fill(
        "Independently checked the synthetic completion photo, work order and dry route."
    )
    page.locator("#verify-form button[type=submit]").press("Enter")
    expect(page.locator("#verify-form")).to_have_count(0)
    page.goto(f"{base}/investigations/{inv_id}")
    page.locator("[name=effectiveness]").fill(CHECK)
    page.locator("[name=status]").select_option("closed")
    page.get_by_role("button", name="Save investigation").press("Enter")
    expect(page.get_by_role("heading", name="Closed investigation")).to_be_visible()


def audit(page: Page, base: str, case_id: int, inv_id: int, dest: Path) -> list[int]:
    page.goto(f"{base}/hazards/{case_id}")
    with page.expect_download() as download:
        page.get_by_role("link", name="Download audit package").press("Enter")
    download.value.save_as(dest)
    with ZipFile(dest) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["case_ids"] == [case_id] and set(manifest["sha256"]) == set(archive.namelist()) - {
            "manifest.json"
        }
        for name, checksum in manifest["sha256"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == checksum, name
        (record,) = json.loads(archive.read("records.json"))
        assert (
            record["equipment"] == PUMP
            and record["status"] == "closed"
            and record["verified_by_id"] != record["closed_by_id"]
        )
        assert record["risk"]["note"] == INITIAL_BASIS and record["risk"]["score"] == 8
        assert record["residual_risk"]["reason"] == RESIDUAL_BASIS and record["residual_risk"]["score"] == 4
        assert record["temporary_controls"][0]["decision"] == "accepted_with_conditions"
        assert record["permanent_actions"][0]["evidence"] == WORK
        linked = next(i for i in record["investigations"] if i["id"] == inv_id)
        assert linked["history"][-1]["record"]["findings"]["effectiveness"] == CHECK
        pdf = PdfReader(io.BytesIO(archive.read("summary.pdf")))
        pdf_text = " ".join(p.extract_text() or "" for p in pdf.pages)
        assert f"Case {case_id}" in pdf_text and PUMP in pdf_text and "P210-B" in pdf_text
        images = {e["file"] for e in record["evidence"] if e["file"]}
        assert len(images) == 2
        for name in images:
            with Image.open(io.BytesIO(archive.read(name))) as image:
                image.load()
                assert image.format == "JPEG" and image.size == (320, 180) and not image.getexif()
    return [len(pdf.pages), len(images)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-python", type=Path, default=ROOT / ".venv" / "bin" / "python")
    parser.add_argument("--evidence-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.evidence_dir:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
    os.environ["SHMS_SITE_UTC_OFFSET_H"] = "4"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width, height in [(1366, 900), (390, 844)]:
                with tempfile.TemporaryDirectory(prefix="shms-field-browser-") as temp:
                    folder = Path(temp)
                    start = (datetime.now(UTC) - timedelta(days=40)).date().isoformat()
                    cmd = [
                        str(args.app_python),
                        str(ROOT / "scripts" / "demo_pump_recurrence.py"),
                        "--database",
                        str(folder / "fixture.db"),
                        "--start-day",
                        start,
                    ]
                    fixture = json.loads(subprocess.check_output(cmd, cwd=ROOT, text=True))
                    with socket.socket() as sock:
                        sock.bind(("127.0.0.1", 0))
                        port = sock.getsockname()[1]
                    context = browser.new_context(
                        viewport={"width": width, "height": height},
                        is_mobile=width < 600,
                        has_touch=width < 600,
                        timezone_id="Asia/Dubai",
                    )
                    page = context.new_page()
                    page.set_default_timeout(10000)
                    errors = []
                    page.on(
                        "console", lambda msg, errors=errors: errors.append(msg.text) if msg.type == "error" else None
                    )
                    page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                    page.on(
                        "response",
                        lambda response, errors=errors: (
                            errors.append(f"{response.status} {response.url}") if response.status >= 400 else None
                        ),
                    )
                    with server(args.app_python, folder, port, secrets.token_urlsafe(32)) as base:
                        case_id = report(page, base, args.evidence_dir)
                        inv_id = control_and_investigation(page, base, case_id, fixture["cases"][-1], args.evidence_dir)
                        repair_and_verify(page, base, case_id, inv_id)
                        snapshot(page, args.evidence_dir, "closed")
                        pages, images = audit(
                            page, base, case_id, inv_id, (args.evidence_dir or folder) / f"{width}-case-audit.zip"
                        )
                    context.close()
                    assert not errors, errors
                    print(
                        f"Chromium {browser.version} {width}x{height}: case #{case_id}, investigation #{inv_id}, "
                        f"keyboard submission and review, independent closure, audit checksums, {pages} PDF page(s), "
                        f"{images} decoded metadata-free JPEGs. No console, page or HTTP errors.",
                        flush=True,
                    )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
