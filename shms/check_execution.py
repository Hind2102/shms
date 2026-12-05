"""Immutable, per-category provenance for feedback on a report photo."""

from __future__ import annotations

import json
import re
from dataclasses import asdict

from . import taxonomy
from .detection import DetectorResult
from .detection.conditions_vlm import FROZEN_PROMPT, ConditionCheck
from .models import Hazard, Status

CONDITION_FIELDS = {
    "floor_liquid": ("floor_liquid_visible",),
    "walkway_obstruction": ("walkway_visible", "walkway_obstructed"),
}


def _record(
    status: str,
    details: str,
    model: str | None = None,
    version: str | None = None,
    prediction: str | None = None,
    output: dict | None = None,
) -> dict:
    return dict(status=status, details=details, model=model, version=version, prediction=prediction, output=output)


def _model_name(value: str | None) -> str | None:
    # Accept local model identifiers, never paths, URLs, arbitrary exception text or userinfo.
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}", value) else None


def _number(value: object) -> bool:
    return type(value) in (float, int) and 0 <= value <= 1


def _suggestion_output(rows: list, code: str, model: str | None) -> dict | None:
    for row in rows:
        if not isinstance(row, dict) or row.get("code") != code:
            continue
        item = {"code": code}
        # The older optional-condition observations used a 0.0 UI placeholder.
        if code not in CONDITION_FIELDS and not (model or "").startswith("ollama") and _number(row.get("confidence")):
            item["confidence"] = row["confidence"]
        if code not in CONDITION_FIELDS and isinstance(row.get("evidence"), list):
            coordinates = ("confidence", "x1", "y1", "x2", "y2")
            item["evidence"] = [
                {"label": box["label"], **{k: box[k] for k in coordinates}}
                for box in row["evidence"]
                if isinstance(box, dict)
                and box.get("label") in ("head", "face", "hand", "hands")
                and all(_number(box.get(k)) for k in coordinates)
            ]
        return {"suggestion": item}
    return None


def _ppe(result: DetectorResult, code: str, suggestions: list[dict]) -> dict:
    model = _model_name(result.model)
    digest = result.weights_sha256
    version = f"sha256:{digest}" if digest and re.fullmatch("[a-f0-9]{64}", digest) else None
    output = _suggestion_output(suggestions, code, model)
    if result.error:
        return _record("failed", "The PPE detector could not analyse the photo.", model, version)
    if model == "mock":
        return _record("mock", "Artificial demonstration output.", model, output=output)
    if code in result.category_answers:
        answer = result.category_answers[code]
        if not answer.complete:
            return _record(
                "failed", "The PPE model returned incomplete or invalid fields.", model, output=answer.fields
            )
        return _record(
            "ran",
            "The PPE model returned a structured answer.",
            model,
            prediction=answer.prediction,
            output=answer.fields,
        )
    if code not in result.visible_parts:
        return _record(
            "unknown", "Category-level execution was not recorded by this detector.", model, version, output=output
        )
    if output:
        return _record("ran", "The detector suggested this category.", model, version, "yes", output)
    parts = [asdict(b) for b in result.visible_parts[code]]
    if parts:
        return _record(
            "ran",
            "The detector found a relevant body part and did not suggest this category.",
            model,
            version,
            "no",
            {"body_parts": parts},
        )
    return _record("ran", "The detector found no qualifying body part for this check.", model, version)


def _condition(run: ConditionCheck, code: str) -> dict:
    if run.status == "disabled":
        return _record("disabled", "The optional check was off or unconfigured.")
    model = _model_name(run.model)
    model = f"ollama:{model}" if model else None
    if run.status == "failed":
        return _record("failed", "The optional model call failed.", model)
    keys = CONDITION_FIELDS[code]
    fields = {k: run.fields[k] for k in keys if isinstance(run.fields.get(k), bool)}
    if len(fields) != len(keys):
        return _record(
            "failed", "The model returned incomplete or invalid fields for this category.", model, output=fields or None
        )
    if fields.get("walkway_visible") is False:
        return _record("ran", "The model reported that the walkway was not visible.", model, output=fields)
    prediction = "yes" if fields[keys[-1]] else "no"
    return _record(
        "ran",
        f"The model returned a visual check using prompt {FROZEN_PROMPT}.",
        model,
        prediction=prediction,
        output=fields,
    )


def snapshot(result: DetectorResult, required: set[str], conditions: ConditionCheck) -> str:
    """Write the upload-time area/release decision and outputs from both independent calls."""
    suggestions = [s.to_dict() for s in result.suggestions]
    checks = {}
    for code in taxonomy.ai_codes():
        run = _ppe(result, code, suggestions)
        if code not in required:
            run = {
                **run,
                "backend_status": run["status"],
                "status": "disabled",
                "prediction": None,
                "details": "Outside the area or release settings for this report. " + run["details"],
            }
        checks[code] = run
    checks.update({code: _condition(conditions, code) for code in CONDITION_FIELDS})
    return json.dumps(checks, allow_nan=False)


def for_category(hazard: Hazard, category: str) -> dict:
    """Read a frozen record. A historical suggestion alone cannot establish how a check ran."""
    try:
        checks = json.loads(hazard.feedback_execution or "null")
    except (TypeError, ValueError):
        checks = None
    if isinstance(checks, dict):
        if isinstance(checks.get(category), dict):
            return checks[category]
        if category not in taxonomy.ai_codes() and category not in CONDITION_FIELDS:
            return _record("disabled", "This category has no configured photo check.")
    try:
        rows = json.loads(hazard.ai_suggestions or "[]")
    except (TypeError, ValueError):
        rows = []
    model = _model_name(hazard.ai_model) if category in taxonomy.ai_codes() else None
    output = _suggestion_output(rows, category, model) if isinstance(rows, list) else None
    return _record("unknown", "Historical check execution was not recorded.", model, output=output)


def offered_ppe(hazard: Hazard) -> list[str]:
    """PPE findings available to the reporter in the original area, in display order."""
    original = hazard.initial_suggestion or {}
    top = original.get("code")
    if (
        hazard.status != Status.DRAFT
        or not hazard.photo_path
        or hazard.ai_error
        or not top
        or original.get("area") != hazard.area.code
    ):
        return []
    offered = []
    for code in hazard.area.check_codes:
        check = for_category(hazard, code)
        positive = check.get("status") == "ran" and check.get("prediction") == "yes"
        output = check.get("output")
        suggestion = output.get("suggestion") if isinstance(output, dict) else None
        simulated = check.get("status") == "mock" and isinstance(suggestion, dict) and suggestion.get("code") == code
        if positive or simulated:
            offered.append(code)
    return sorted(offered, key=lambda code: code != top)


def ppe_regions(hazard: Hazard) -> list[dict]:
    """Project only positive, eligible checks with recorded matching body-part coordinates."""
    checks = (
        ("no_hard_hat", {"head"}, "Check head protection"),
        ("no_eye_protection", {"face"}, "Check eye protection"),
        ("no_gloves", {"hand", "hands"}, "Possible missing gloves"),
    )
    regions = []
    for code, parts, caption in checks:
        check = for_category(hazard, code)
        if check.get("status") != "ran" or check.get("prediction") != "yes":
            continue
        output = check.get("output")
        suggestion = output.get("suggestion") if isinstance(output, dict) else None
        if not isinstance(suggestion, dict) or suggestion.get("code") != code:
            continue
        boxes = suggestion.get("evidence")
        if not isinstance(boxes, list):
            continue
        for box in boxes:
            if not isinstance(box, dict) or not isinstance(box.get("label"), str) or box["label"] not in parts:
                continue
            if not all(_number(box.get(k)) for k in ("x1", "x2", "y1", "y2")):
                continue
            if box["x2"] <= box["x1"] or box["y2"] <= box["y1"]:
                continue
            regions.append({**box, "part": "hand" if box["label"] == "hands" else box["label"], "caption": caption})
    return regions
