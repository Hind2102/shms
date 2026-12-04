"""Exercise a direct mobile marker tap at Fit. Run with a Playwright Python and --app-python PATH."""

import argparse
import secrets
import socket
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Browser, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.verify_photo_feedback import server, sign_in


def check_tap(browser: Browser, base: str, width: int) -> None:
    context = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
    try:
        page = context.new_page()
        sign_in(page, base, "yousef")
        for path in ("/", "/dashboard"):
            page.goto(base + path)
            plan = page.locator("#ops-plan")
            plan.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
            fitted = plan.get_attribute("viewBox")
            marker = page.locator('[data-map-asset="HYD-PU210"] .asset-body')
            bounds = marker.bounding_box()
            assert bounds is not None
            x = bounds["x"] + bounds["width"] / 2
            y = bounds["y"] + bounds["height"] / 2
            hit_asset = page.evaluate(
                "([x,y]) => document.elementFromPoint(x,y)?.closest('[data-map-asset]')?.dataset.mapAsset", [x, y]
            )
            assert hit_asset == "HYD-PU210", (path, width, x, y, hit_asset)
            page.touchscreen.tap(x, y)
            expect(page.locator("#ops-asset-detail")).to_contain_text("HYD-PU210")
            page.locator('[data-ops-zoom="in"]').tap()
            expect(plan).not_to_have_attribute("viewBox", fitted)
            page.locator('[data-ops-zoom="reset"]').tap()
            expect(plan).to_have_attribute("viewBox", fitted)
            print(f"PASS {path} {width}×844 · Pump 210 center tap, selection and Fit")
    finally:
        context.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-python", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shms-map-touch-") as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (
            server(args.app_python.absolute(), Path(folder), port, secrets.token_hex(32)) as base,
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch()
            try:
                for width in (320, 390, 768):
                    check_tap(browser, base, width)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
