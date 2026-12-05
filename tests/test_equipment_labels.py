import base64
import io
import re
from dataclasses import replace
from urllib.parse import urlsplit

import pytest
import zxingcpp
from fastapi.testclient import TestClient
from PIL import Image

from shms import auth
from shms import settings as settings_module
from shms.seed import DEMO_PASSWORD
from shms.settings import Settings
from tests.conftest import login


def decoded_label(html: str) -> str:
    image_data = re.search(r'src="data:image/png;base64,([^"]+)"', html)
    assert image_data, "Printable label needs an embedded QR image"
    with Image.open(io.BytesIO(base64.b64decode(image_data[1]))) as image:
        barcode = zxingcpp.read_barcode(image)
    assert barcode and barcode.format == zxingcpp.BarcodeFormat.QRCode
    return barcode.text


def assert_report_preselection(html: str) -> None:
    assert re.search(r'<option value="DIG-TK110"[^>]*\bselected\b', html)
    assert re.search(r'<option [^>]*data-code="DIG"[^>]*\bselected\b', html)


def test_label_identifies_equipment_and_decodes_to_authenticated_report(client, settings, monkeypatch):
    monkeypatch.setattr(settings_module, "_settings", replace(settings, public_base_url="https://refinery.example/"))
    login(client, 1)
    assert 'href="/equipment/DIG-TK110/label"' in client.get("/equipment/DIG-TK110").text
    response = client.get("/equipment/DIG-TK110/label")
    assert response.status_code == 200
    for label in ("Digestion vessel 110", "Tank 1", "DIG-TK110", "Digestion (DIG)"):
        assert label in response.text
    target = decoded_label(response.text)
    assert target == "https://refinery.example/scan/DIG-TK110"
    assert f'href="{target}"' in response.text and f">{target}</a>" in response.text
    report = client.get(urlsplit(target).path)
    assert report.status_code == 200
    assert_report_preselection(report.text)


def test_scanning_while_signed_out_retains_asset_through_login_retry(client):
    assert client.get("/equipment/DIG-TK110/label", follow_redirects=False).status_code == 303
    page = client.get("/scan/DIG-TK110")
    hidden = 'name="report_asset" value="DIG-TK110"'
    assert page.status_code == 200 and hidden in page.text
    wrong = client.post("/login", data={"username": "ahmed", "password": "wrong", "report_asset": "DIG-TK110"})
    assert wrong.status_code == 401 and hidden in wrong.text
    report = client.post("/login", data={"username": "ahmed", "password": DEMO_PASSWORD, "report_asset": "DIG-TK110"})
    assert_report_preselection(report.text)


def test_unknown_equipment_rejected_by_scan_print_and_login(client):
    assert client.get("/scan/DIG-UNKNOWN").status_code == 404
    login(client, 1)
    assert client.get("/equipment/DIG-UNKNOWN/label").status_code == 404
    redirected = client.post("/login", data={"username": "ahmed", "password": DEMO_PASSWORD, "report_asset": "UNKNOWN"})
    assert redirected.status_code == 404


@pytest.mark.parametrize(
    "base",
    [
        "//missing-scheme.example",
        "ftp://other.example",
        "https://user:pass@site.example",
        "https://site.example/?token=x",
        "https://site.example/#fragment",
        "https://site.example/path",
    ],
)
def test_label_base_requires_an_http_origin(base):
    with pytest.raises(ValueError, match="SHMS_PUBLIC_BASE_URL"):
        Settings(public_base_url=base)


@pytest.mark.parametrize("origin", ["http://localhost:8000", "https://127.0.0.2", "http://[::1]:8765"])
def test_configured_loopback_labels_are_marked_for_same_computer(client, settings, monkeypatch, origin):
    monkeypatch.setattr(settings_module, "_settings", replace(settings, public_base_url=origin))
    login(client, 1)
    page = client.get("/equipment/DIG-TK110/label")
    assert decoded_label(page.text) == f"{origin}/scan/DIG-TK110"
    assert "this computer" in page.text


def test_review_label_uses_local_port_and_preserves_review_access_policy(app, settings, monkeypatch):
    monkeypatch.setattr(
        settings_module, "_settings", replace(settings, review_mode=True, public_base_url="https://site.example")
    )
    local = TestClient(app, base_url="http://localhost:9876")
    label_path = "/equipment/DIG-TK110/label"
    assert local.get(label_path).url.path == "/welcome"
    page = local.post(
        "/review/role",
        data={
            "persona": "ahmed",
            "password": "123",
            "csrf_token": local.cookies[auth.CSRF_COOKIE],
            "return_to": label_path,
        },
    )
    target = decoded_label(page.text)
    assert target == "http://127.0.0.1:9876/scan/DIG-TK110"
    assert "this computer" in page.text
    local.cookies.clear()
    chooser = local.get(target)
    assert chooser.url.path == "/welcome"
    scan = local.post(
        chooser.url.copy_with(path="/review/role", query=None),
        data={
            "persona": "ahmed",
            "password": "123",
            "csrf_token": local.cookies[auth.CSRF_COOKIE],
            "return_to": chooser.url.params["return_to"],
        },
    )
    assert_report_preselection(scan.text)
    remote = TestClient(app, client=("192.0.2.10", 55000))
    assert remote.get("/equipment/DIG-TK110/label").status_code == 403
    assert remote.get("/scan/DIG-TK110").status_code == 403
