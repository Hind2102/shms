"""Exercise a private, temporary localhost SHMS instance through real HTTP requests."""

import argparse
import io
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSET = "HYD-PU210"
FORM = {"area_code": "HYD", "equipment_id": ASSET}
OBSERVATION = {
    "category_code": "walkway_obstruction",
    "consequence": 3,
    "likelihood": 3,
    "description": "Synthetic inspection of the access route",
    "immediate_action": "Restricted the route pending inspection",
}
EVIDENCE = {
    "action": "Relocated the test obstruction",
    "cause_note": "Inspection identified unsuitable storage",
    "source_action": "Allocated a separate storage position",
    "control_type": "engineering",
    "residual_consequence": 2,
    "residual_likelihood": 1,
    "closure_evidence_note": "Independent inspection requested after a clearance check",
}


def upload(data, name="fixture_no_hard_hat.jpg"):
    return {"photo": (name, data, "image/jpeg")}


def exercise(client, manager, env, mode):
    def token(name):
        result = subprocess.check_output(
            [sys.executable, "-m", "shms.tokens", "create", name], cwd=ROOT, env=env, text=True
        )
        return {"Authorization": f"Bearer {result.strip()}"}

    reporter = token("ahmed")
    owner = token("omar")
    supervisor = token("sara")
    assert client.get("/api/dashboard").status_code == 401
    fixture = (ROOT / "shms/static/location_demo.jpg").read_bytes()
    if mode == "real":
        sample = next((ROOT / "data/samples").glob("*no_hard_hat*"))
        result = (
            client.post("/api/detect", headers=reporter, files=upload(sample.read_bytes())).raise_for_status().json()
        )
        assert not result["artificial_demo"] and not result["error"] and result["model"].startswith("yolo:")
        print(f"Real inference: {result['model']}, {result['latency_ms']} ms, {len(result['suggestions'])} suggestions")
        return
    if mode == "fallback":
        draft = (
            client.post("/api/hazards", headers=reporter, data=FORM, files=upload(fixture)).raise_for_status().json()
        )
        assert not draft["ai_top_code"]
        case = client.post(f"/api/hazards/{draft['id']}/confirm", headers=reporter, json=OBSERVATION)
        assert case.raise_for_status().json()["status"] == "open"
        print("Missing weights: report manually confirmed")
        return
    assert client.post("/api/hazards", data=FORM, headers=reporter, files=upload(b"invalid")).status_code == 422
    sample = Image.new("RGB", (64, 64))
    gif = io.BytesIO()
    sample.save(gif, format="GIF")
    rejected = client.post("/api/hazards", headers=reporter, data=FORM, files=upload(gif.getvalue()))
    assert rejected.status_code == 422 and "GIF" in rejected.text
    jpeg = io.BytesIO()
    sample.save(jpeg, format="JPEG")
    plain = (
        client.post("/api/hazards", headers=reporter, data=FORM, files=upload(jpeg.getvalue()))
        .raise_for_status()
        .json()
    )
    assert plain["photo_captured_at"] is None and plain["observed_at"] is None and plain["photo_latitude"] is None
    page = client.get("/report?asset=HYD-PU210").raise_for_status().text
    assert ASSET in page
    csrf = {"csrf_token": client.cookies["shms_csrf"]}
    context = client.post("/report/photo-context", data=csrf, files=upload(fixture)).raise_for_status().json()
    assert context["simulated"] and context["candidates"][0]["id"] == ASSET
    assert context["equipment_id"] is None
    client.post("/review/role", data={**csrf, "persona": "ahmed"}).raise_for_status()
    csrf = {"csrf_token": client.cookies["shms_csrf"]}
    area_id = re.search(r'<option value="(\d+)" data-code="HYD"', page)[1]
    manager.get("/welcome").raise_for_status()
    manager.post(
        "/review/role", data={"persona": "yousef", "csrf_token": manager.cookies["shms_csrf"]}
    ).raise_for_status()
    dashboard = "/dashboard?area=HYD&category=walkway_obstruction"

    def received():
        html = manager.get(dashboard).raise_for_status().text
        return int(re.search(r'class="ops-kpi reported".*?<strong>(\d+)</strong>', html, re.S)[1])

    before = received()
    started = time.perf_counter()
    r = client.post(
        "/report",
        follow_redirects=False,
        files=upload(fixture),
        data={
            **csrf,
            "area_id": area_id,
            "equipment_id": ASSET,
            "observed_at": "2026-12-03T11:00:00+04:00",
            "device_lat": "24.5",
            "device_lon": "54.5",
            "device_accuracy": "12",
        },
    )
    assert r.status_code == 303, r.text
    hid = int(r.headers["location"].split("/")[2])
    path = f"/api/hazards/{hid}"
    draft = client.get(path, headers=reporter).raise_for_status().json()
    assert draft["equipment_id"] == ASSET and draft["photo_captured_at"] == "2026-12-03T10:00:00+04:00"
    assert draft["observed_at"] == "2026-12-03T11:00:00+04:00"
    assert (
        draft["location"]["source"] == "photo" and draft["location"]["latitude"] == draft["location"]["longitude"] == 0
    )
    assert draft["ai_top_code"] == "no_hard_hat"

    def action(verb, actor, fields):
        return client.post(f"{path}/{verb}", headers=actor, json=fields).raise_for_status().json()

    confirmed = action("confirm", reporter, OBSERVATION)
    assert confirmed["ai_accepted"] is False and confirmed["immediate_action"] == OBSERVATION["immediate_action"]
    assert received() == before + 1
    elapsed = time.perf_counter() - started
    print(f"Upload start to filtered management dashboard update (one local mock run): {elapsed:.3f} seconds")
    assert f"/hazards/{hid}" in client.get(f"/equipment/{ASSET}").text
    assert f'"id": {hid}' in manager.get(dashboard).raise_for_status().text
    planned = action("plan", owner, {"action": "Inspect route and provide dedicated storage"})
    assert planned["status"] == "planned" and planned["action_owner_id"] == confirmed["assignee_id"]
    assert action("close", owner, EVIDENCE)["status"] == "pending_verification"
    assert client.post(path + "/verify", headers=owner, json={"note": "self"}).status_code == 403
    assert action("reject", supervisor, {"reason": "Additional inspection evidence required"})["status"] == "open"
    assert (
        action("close", owner, {**EVIDENCE, "closure_evidence_note": "Clearance checked against inspection record"})[
            "status"
        ]
        == "pending_verification"
    )
    assert action("verify", supervisor, {"note": "Independently checked clearance"})["status"] == "closed"

    def listed():
        return (
            f'href="/hazards/{hid}"'
            in client.get("/closures", params={"q": "Synthetic inspection of the access route"}).raise_for_status().text
        )

    assert listed()
    assert action("reopen", supervisor, {"reason": "Obstruction recurred"})["status"] == "open"
    assert not listed()
    print("Live workflow, GPS fixture, inspection evidence, role restrictions and library lifecycle passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["workflow", "real", "fallback"])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shms-verify-") as tmp:
        folder = Path(tmp) / "review-instance"
        folder.mkdir()
        env = dict(
            os.environ,
            SHMS_DATABASE_URL=f"sqlite:///{folder}/shms_review.db",
            SHMS_UPLOAD_DIR=str(folder / "uploads"),
            SHMS_INSTANCE_DIR=str(folder / "instance"),
            SHMS_MAIL_OUTBOX=str(folder / "outbox"),
            SHMS_REVIEW_MODE="1",
            SHMS_DEMO_MODE="0",
            SHMS_DEMO_HEADER_AUTH="0",
            SHMS_EXPERIMENTAL_CONDITIONS="0",
            SHMS_DETECTOR="mock" if args.mode == "workflow" else "yolo",
            SHMS_YOLO_WEIGHTS=str(folder / "missing.pt" if args.mode == "fallback" else ROOT / "models/sh17_yolo9e.pt"),
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "shms.asgi:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-proxy-headers",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
        )
        try:
            options = dict(base_url=f"http://127.0.0.1:{port}", follow_redirects=True, timeout=90, trust_env=False)
            with httpx.Client(**options) as client, httpx.Client(**options) as manager:
                for _ in range(300):
                    if proc.poll() is not None:
                        raise RuntimeError("Verification server exited")
                    try:
                        if client.get("/api/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.2)
                exercise(client, manager, env, args.mode)
        finally:
            proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
