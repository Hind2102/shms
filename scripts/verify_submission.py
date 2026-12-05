"""Exercise a private, temporary localhost SHMS instance through real HTTP requests."""

import argparse
import io
import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
ASSET = "HYD-PU210"
FORM = {"time_unknown": True, "area_code": "HYD", "equipment_id": ASSET}
OBSERVATION = {
    "category_code": "walkway_obstruction",
    "consequence": 3,
    "likelihood": 3,
    "description": "Synthetic inspection of the access route",
    "assessment_note": "The marked route is used repeatedly while the obstruction remains.",
    "immediate_action": "Restricted the route pending inspection",
    "fixed_on_spot": False,
    "implemented_by": "Synthetic reporter",
    "temporary_consequence": 3,
    "temporary_likelihood": 1,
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


def timed_real_report(client, manager, reporter, image, observation):
    """Check the proposal's two timing targets with a real upload and automated confirmation."""
    from shms.seed import DEMO_PASSWORD

    manager.get("/login").raise_for_status()
    manager.post(
        "/login", data={"username": "yousef", "password": DEMO_PASSWORD, "csrf_token": manager.cookies["shms_csrf"]}
    ).raise_for_status()
    filters = {"area": "HYD", "category": "no_hard_hat"}

    def received():
        html = manager.get("/dashboard", params=filters).raise_for_status().text
        return int(re.search(r'class="ops-kpi reported".*?<strong>(\d+)</strong>', html, re.S)[1])

    def heat():
        png = manager.get("/overview/heat.png", params=filters).raise_for_status().content
        return Image.open(io.BytesIO(png)).convert("RGB")

    before, before_heat = received(), heat()
    start = time.perf_counter()
    case = client.post("/api/hazards", headers=reporter, data=FORM, files=upload(image)).raise_for_status().json()
    suggestion_seconds = time.perf_counter() - start
    assert case["ai_model"] == "yolo:sh17_yolo9e" and case["ai_top_code"]
    confirmed_start = time.perf_counter()
    client.post(
        f"/api/hazards/{case['id']}/confirm",
        headers=reporter,
        json={**observation, "category_code": "no_hard_hat", "workflow_revision": case["workflow_revision"]},
    ).raise_for_status()
    assert received() == before + 1
    dashboard_seconds = time.perf_counter() - confirmed_start
    assert (
        f"/hazards/{case['id']}"
        in manager.get("/dashboard", params={**filters, "evidence": "reported"}).raise_for_status().text
    )
    assert ImageChops.difference(before_heat, heat()).getbbox()
    map_seconds = time.perf_counter() - confirmed_start
    print(
        f"Real warmed upload: suggestion {suggestion_seconds:.3f} s, confirmation request to dashboard {dashboard_seconds:.3f} s, changed heat map {map_seconds:.3f} s"
    )


def exercise(client, manager, env, mode):
    def token(name):
        result = subprocess.check_output(
            [sys.executable, "-m", "shms.tokens", "create", name], cwd=ROOT, env=env, text=True
        )
        return {"Authorization": f"Bearer {result.strip()}"}

    now = datetime.now(UTC)
    observation = {
        **OBSERVATION,
        "implemented_at": (now - timedelta(minutes=1)).isoformat(),
        "review_at": (now + timedelta(days=1)).isoformat(),
    }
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
        print(
            f"Host {platform.platform()}, {platform.machine()}, Python {platform.python_version()}; "
            "three warmed uploads of one labelled sample following a real detector call; cold startup excluded."
        )
        for _ in range(3):
            timed_real_report(client, manager, reporter, sample.read_bytes(), observation)
        return
    if mode == "fallback":
        draft = (
            client.post("/api/hazards", headers=reporter, data=FORM, files=upload(fixture)).raise_for_status().json()
        )
        assert not draft["ai_top_code"]
        case = client.post(f"/api/hazards/{draft['id']}/confirm", headers=reporter, json=observation)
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
    client.get("/welcome").raise_for_status()
    client.post(
        "/review/role", data={"persona": "ahmed", "password": "123", "csrf_token": client.cookies["shms_csrf"]}
    ).raise_for_status()
    page = client.get("/report?asset=HYD-PU210").raise_for_status().text
    assert ASSET in page
    csrf = {"csrf_token": client.cookies["shms_csrf"]}
    context = client.post("/report/photo-context", data=csrf, files=upload(fixture)).raise_for_status().json()
    assert context["simulated"] and context["candidates"][0]["id"] == ASSET
    assert context["equipment_id"] is None
    area_id = re.search(r'<option value="(\d+)" data-code="HYD"', page)[1]
    manager.get("/welcome").raise_for_status()
    manager.post(
        "/review/role", data={"persona": "yousef", "password": "123", "csrf_token": manager.cookies["shms_csrf"]}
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

    revision = draft["workflow_revision"]

    def action(verb, actor, fields):
        nonlocal revision
        payload = {**fields, "workflow_revision": revision}
        result = client.post(f"{path}/{verb}", headers=actor, json=payload).raise_for_status().json()
        revision = result["workflow_revision"]
        return result

    confirmed = action("confirm", reporter, observation)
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
            SHMS_REVIEW_MODE="0" if args.mode == "real" else "1",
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
            # Readiness has its own connection pool. Token creation can leave a
            # pooled startup connection idle while the functional check waits.
            with httpx.Client(**options) as readiness:
                for _ in range(300):
                    if proc.poll() is not None:
                        raise RuntimeError("Verification server exited")
                    try:
                        if readiness.get("/api/health").is_success:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError("SHMS did not become healthy before the readiness deadline")
            with httpx.Client(**options) as client, httpx.Client(**options) as manager:
                exercise(client, manager, env, args.mode)
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"{args.mode} HTTP failure at {exc.request.url.path}; server exit={proc.poll()}"
            ) from exc
        finally:
            proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
