"""EXPERIMENTAL: unsafe-condition check (liquid on the floor, object obstructing a walkway) with a local VLM.

Not part of the release gate. See docs/unsafe_conditions_plan.md and docs/external_floor_liquid.md for evaluation scope. The
model is never asked what a liquid is, and "obstructed" only counts when a walkway is visible in the photo.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .ollama_vlm import encode_image

PROMPTS = {
    "c1": """You are checking one photo of an industrial site for two housekeeping conditions. Look at the floor.

- floor_liquid_visible: is there liquid, a puddle, a wet patch or a fluid trail on the floor (any colour)?
- walkway_visible: can you see a walkway, aisle or passage that people or vehicles use?
- walkway_obstructed: is an object (boxes, pallet, equipment, debris) lying in that walkway so that it blocks or
  narrows the way through? Objects stored properly on racks or beside the walkway do not count.

Do not guess what the liquid is. Answer each question with true or false, then one short sentence about what you saw.""",
    # c2 (after dev run of c1: fallen boxes and debris were called "clear walkway"): ask about anything lying on the
    # walkway floor that should not be there, whether or not people could still get past.
    "c2": """You are checking one photo of an industrial site for two housekeeping conditions. Look carefully at the
whole floor area, including the far end of aisles.

- floor_liquid_visible: is there liquid, a puddle, a wet patch or a fluid trail on the floor (any colour)?
- walkway_visible: can you see a walkway, aisle or passage that people or vehicles use?
- walkway_obstructed: is anything lying on the floor of that walkway that should not be there – fallen or dropped
  boxes, a broken pallet, scattered debris or packaging, tools, or equipment left standing in the aisle? Count it even
  if people could still walk around it. Goods stored neatly on racks or in marked storage spaces beside the walkway do
  not count.

Do not guess what the liquid is. Answer each question with true or false, then one short sentence about what you saw.""",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "floor_liquid_visible": {"type": "boolean"},
        "walkway_visible": {"type": "boolean"},
        "walkway_obstructed": {"type": "boolean"},
        "explanation": {"type": "string"},
    },
    "required": ["floor_liquid_visible", "walkway_visible", "walkway_obstructed", "explanation"],
}


def parse_answer(content: str, include_fields: bool = False) -> dict:
    d = json.loads(content)
    answer = {
        "spill": d.get("floor_liquid_visible") is True,
        "obstruction": d.get("walkway_visible") is True and d.get("walkway_obstructed") is True,
        "explanation": str(d.get("explanation", ""))[:300],
    }
    if include_fields:
        # The original Boolean fields distinguish a clear aisle from an invisible aisle.
        answer["fields"] = {
            k: d[k] for k in ("floor_liquid_visible", "walkway_visible", "walkway_obstructed") if type(d.get(k)) is bool
        }
    return answer


def ask(
    image: Path,
    prompt: str = "c1",
    model: str = "qwen2.5vl:7b",
    url: str = "http://localhost:11434",
    include_fields: bool = False,
) -> dict:
    payload = {
        "model": model,
        "stream": False,
        "format": SCHEMA,
        "options": {"temperature": 0, "seed": 42},
        "messages": [{"role": "user", "content": PROMPTS[prompt], "images": [encode_image(image, 1024)]}],
    }
    r = httpx.post(f"{url}/api/chat", json=payload, timeout=180)
    r.raise_for_status()
    return parse_answer(r.json()["message"]["content"], include_fields)


FROZEN_PROMPT = "c2"  # frozen after dev tuning, evaluated once on the test split (docs/unsafe_conditions_plan.md)


@dataclass
class ConditionCheck:
    status: str
    model: str | None = None
    fields: dict[str, bool] = field(default_factory=dict)
    suggestions: list[dict] = field(default_factory=list)


def run(image: Path) -> ConditionCheck:
    """Keep the outcome and original boolean fields from this photo's optional model call."""
    from ..settings import get_settings

    s = get_settings()
    if not s.ollama_model or not s.ollama_url:
        return ConditionCheck("disabled")
    try:
        a = ask(image, FROZEN_PROMPT, s.ollama_model, s.ollama_url, True)
    except Exception:  # noqa: BLE001
        logging.getLogger("shms").warning("Experimental conditions check failed", exc_info=True)
        return ConditionCheck("failed", s.ollama_model)
    out = []
    for code, key in (("floor_liquid", "spill"), ("walkway_obstruction", "obstruction")):
        if a.get(key):
            out.append(
                {
                    "code": code,
                    "confidence": 0.0,
                    "evidence": [],
                    "explanation": "",
                    "required": False,
                    "experimental": True,
                }
            )
    return ConditionCheck("ran", s.ollama_model, a.get("fields", {}), out)


def observe(image: Path) -> list[dict]:
    """Return only the legacy positive observations."""
    return run(image).suggestions
