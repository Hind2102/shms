"""Photo-level provenance distinguishes a negative prediction from an inapplicable or unavailable check."""

import json
from types import SimpleNamespace

import httpx
import pytest

from shms import db as dbmod
from shms.check_execution import for_category
from shms.detection import Box, conditions_vlm
from shms.detection.rules import DEFAULT_RULES
from shms.detection.yolo import YoloDetector
from shms.models import Hazard
from shms.settings import override_settings
from tests.conftest import jpeg_bytes, login
from tests.test_api import REPORTER, h


def upload(client, path="/api/hazards"):
    photo = {"photo": ("site_no_hard_hat.jpg", jpeg_bytes(), "image/jpeg")}
    if path == "/report":
        login(client, REPORTER)
        response = client.post(path, data={"time_unknown": True, "area_id": 3}, files=photo, follow_redirects=False)
        assert response.status_code == 303
        report_id = int(response.headers["location"].split("/")[2])
    else:
        response = client.post(path, data={"time_unknown": True, "area_code": "DIG"}, files=photo, headers=h(REPORTER))
        assert response.status_code == 201
        report_id = response.json()["id"]
    with dbmod.new_session() as session:
        return session.get(Hazard, report_id)


def ollama_response(monkeypatch, **answer):
    def post(*args, **kwargs):
        return httpx.Response(
            200, request=httpx.Request("POST", "http://localhost"), json={"message": {"content": json.dumps(answer)}}
        )

    monkeypatch.setattr(conditions_vlm.httpx, "post", post)


@pytest.mark.parametrize("path", ["/report", "/api/hazards"])
def test_both_upload_routes_record_independent_condition_and_mock_ppe_runs(client, monkeypatch, path):
    override_settings(experimental_conditions=True)
    ollama_response(
        monkeypatch,
        floor_liquid_visible=False,
        walkway_visible=True,
        walkway_obstructed=True,
        explanation="Private narrative /Users/person/image",
    )
    hazard = upload(client, path)
    override_settings(experimental_conditions=False)
    liquid = for_category(hazard, "floor_liquid")
    assert (liquid["status"], liquid["prediction"], liquid["output"]) == ("ran", "no", {"floor_liquid_visible": False})
    assert liquid["model"] and liquid["version"] is None
    obstruction = for_category(hazard, "walkway_obstruction")
    assert obstruction["prediction"] == "yes" and obstruction["output"] == {
        "walkway_visible": True,
        "walkway_obstructed": True,
    }
    mock = for_category(hazard, "no_hard_hat")
    assert (mock["status"], mock["prediction"], mock["output"]["suggestion"]["code"]) == ("mock", None, "no_hard_hat")
    assert "Private narrative" not in hazard.feedback_execution
    assert for_category(hazard, "open_panel")["status"] == "disabled"


def test_invisible_walkway_malformed_response_and_disabled_are_distinct(client, monkeypatch):
    assert for_category(upload(client), "floor_liquid")["status"] == "disabled"
    override_settings(experimental_conditions=True)
    ollama_response(monkeypatch, floor_liquid_visible="unsure", walkway_visible=False, walkway_obstructed=False)
    report = upload(client)
    walkway = for_category(report, "walkway_obstruction")
    assert (walkway["status"], walkway["prediction"]) == ("ran", None)
    floor = for_category(report, "floor_liquid")
    assert (floor["status"], floor["prediction"]) == ("failed", None)


def test_condition_service_failure_keeps_report_and_excludes_private_diagnostics(client, monkeypatch):
    override_settings(experimental_conditions=True)

    def fail(*args, **kwargs):
        raise RuntimeError("private /Users/sensitive/file.jpg?api_key=secret")

    monkeypatch.setattr(conditions_vlm, "ask", fail)
    report = upload(client)
    assert for_category(report, "floor_liquid")["status"] == "failed"
    assert for_category(report, "walkway_obstruction")["prediction"] is None
    assert "sensitive" not in report.feedback_execution


def test_yolo_uses_relevant_visible_parts_and_original_evidence(client, monkeypatch):
    # Stub the image model's expensive box extraction; run the deployed rule engine and report path.
    detector = object.__new__(YoloDetector)
    detector.name = "yolo:sh17_yolo9e"
    detector.weights_sha256 = "a" * 64
    detector.rules = DEFAULT_RULES
    boxes = [
        Box("head", 0.9, 0.1, 0.1, 0.3, 0.3),
        Box("helmet", 0.8, 0.12, 0.1, 0.27, 0.2),
        Box("hand", 0.75, 0.4, 0.4, 0.6, 0.6),
        Box("face", 0.55, 0.7, 0.7, 0.701, 0.701),
    ]
    monkeypatch.setattr(detector, "boxes", lambda path: boxes)
    monkeypatch.setattr("shms.web.pages.get_detector", lambda: detector)
    override_settings(detector="yolo")
    monkeypatch.setattr("shms.taxonomy.enabled_codes", lambda: ["no_hard_hat", "no_gloves", "no_eye_protection"])
    report = upload(client)
    head = for_category(report, "no_hard_hat")
    assert (head["status"], head["prediction"]) == ("ran", "no")
    assert "a" * 64 in head["version"] and head["output"]["body_parts"][0]["label"] == "head"
    assert for_category(report, "no_gloves")["output"]["suggestion"]["confidence"] == 0.75
    assert for_category(report, "no_gloves")["prediction"] == "yes"
    assert for_category(report, "no_eye_protection")["prediction"] is None


def test_legacy_suggestions_have_no_inferred_execution_or_placeholder_confidence():
    hazard = SimpleNamespace(
        feedback_execution=None,
        ai_model="yolo:sh17_yolo9e",
        ai_suggestions=json.dumps(
            [
                {"code": "floor_liquid", "experimental": True, "confidence": 0.0},
                {"code": "no_hard_hat", "confidence": 0.6, "explanation": "/Users/sensitive/path"},
            ]
        ),
    )
    floor = for_category(hazard, "floor_liquid")
    assert (floor["status"], floor["model"], floor["prediction"]) == ("unknown", None, None)
    assert floor["output"] == {"suggestion": {"code": "floor_liquid"}}
    hat = for_category(hazard, "no_hard_hat")
    assert (hat["status"], hat["model"], hat["prediction"]) == ("unknown", "yolo:sh17_yolo9e", None)
    assert hat["output"] == {"suggestion": {"code": "no_hard_hat", "confidence": 0.6}}
    hazard.ai_model = "https://token@host/private/path"
    assert for_category(hazard, "no_gloves")["model"] is None


def test_an_ineligible_suggestion_retains_its_source_without_a_scored_prediction(client, monkeypatch):
    monkeypatch.setattr("shms.taxonomy.enabled_codes", lambda: ["no_gloves"])
    report = upload(client)
    head = for_category(report, "no_hard_hat")
    assert (head["status"], head["model"], head["prediction"]) == ("disabled", "mock", None)
    assert head["output"]["suggestion"]["code"] == "no_hard_hat"
    assert report.ai_top_code is None


def test_failed_ppe_run_does_not_mask_successful_optional_check(client, monkeypatch):
    def fail():
        raise RuntimeError("weights absent at /Users/private/path")

    monkeypatch.setattr("shms.web.pages.get_detector", fail)
    override_settings(experimental_conditions=True)
    ollama_response(monkeypatch, floor_liquid_visible=True, walkway_visible=True, walkway_obstructed=False)
    report = upload(client)
    head = for_category(report, "no_hard_hat")
    assert (head["status"], head["prediction"], head["output"]) == ("failed", None, None)
    assert for_category(report, "walkway_obstruction")["prediction"] == "no"
    assert "/Users/private" not in report.feedback_execution


def test_invalid_yolo_evidence_cannot_produce_a_negative_or_interrupt_upload(client, monkeypatch):
    detector = object.__new__(YoloDetector)
    detector.name, detector.weights_sha256, detector.rules = "yolo:sh17_yolo9e", None, DEFAULT_RULES
    monkeypatch.setattr(
        detector,
        "boxes",
        lambda path: [
            Box("head", float("nan"), 0.1, 0.1, 0.3, 0.3),
            Box("helmet", 0.8, 0.12, 0.1, 0.27, 0.2),
        ],
    )
    monkeypatch.setattr("shms.web.pages.get_detector", lambda: detector)
    override_settings(detector="yolo")
    monkeypatch.setattr("shms.taxonomy.enabled_codes", lambda: ["no_hard_hat"])
    head = for_category(upload(client), "no_hard_hat")
    assert (head["status"], head["prediction"]) == ("failed", None)


@pytest.mark.parametrize(
    ("prompt", "answer", "backend_status", "output"),
    [
        (
            "v1",
            {"people_visible": True, "worker_without_hard_hat": True},
            "ran",
            {"people_visible": True, "worker_without_hard_hat": True},
        ),
        (
            "v2",
            {"people": [{"head_visible": True, "hard_hat": True}]},
            "ran",
            {"people": [{"head_visible": True, "hard_hat": True}]},
        ),
        (
            "v2",
            {"people": [{"head_visible": True, "hard_hat": "unknown"}]},
            "failed",
            {"people": [{"head_visible": True}]},
        ),
    ],
)
def test_unreleased_ollama_ppe_keeps_actual_answers_and_call_outcome(
    client, monkeypatch, prompt, answer, backend_status, output
):
    from shms.detection.ollama_vlm import OllamaDetector

    def respond(request):
        return httpx.Response(200, json={"message": {"content": json.dumps(answer)}})

    detector = OllamaDetector(
        "qwen2.5vl:7b", prompt=prompt, client=httpx.Client(transport=httpx.MockTransport(respond))
    )
    monkeypatch.setattr("shms.web.pages.get_detector", lambda: detector)
    override_settings(detector="ollama")
    report = upload(client)
    head = for_category(report, "no_hard_hat")
    assert (head["status"], head["prediction"], head["version"]) == ("disabled", None, None)
    assert head["backend_status"] == backend_status
    assert head["output"] == output
    assert report.ai_top_code is None
