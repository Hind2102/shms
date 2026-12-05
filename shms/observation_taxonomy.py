"""Versioned reporting vocabulary, separate from the frozen photo-detector codebook."""

from __future__ import annotations

import json
from functools import lru_cache

from .settings import PACKAGE_DIR

VERSION = "shms-observations-v2.0"
GROUP_NAMES = {"act": "Unsafe Act", "condition": "Unsafe Condition"}


@lru_cache(maxsize=1)
def _config() -> dict:
    data = json.loads((PACKAGE_DIR / "config" / "observation_taxonomy_v2.json").read_text())
    if data["version"] != VERSION or data["groups"] != GROUP_NAMES:
        raise RuntimeError("Incompatible observation taxonomy configuration.")
    return data


def catalog() -> list[dict]:
    return _config()["categories"]


@lru_cache(maxsize=1)
def by_id() -> dict[str, dict]:
    return {row["id"]: row for row in catalog()}


def validate_choice(group: str, category: str, subtype: str | None) -> None:
    row = by_id().get(category)
    if row is None or group != row["group"]:
        raise ValueError("Choose a category in the selected group.")
    allowed = {s["id"] for s in row["subtypes"]} or {None}
    if subtype not in allowed:
        raise ValueError("Choose an applicable subtype.")


@lru_cache(maxsize=1)
def _codes() -> dict[tuple[str, str | None], str]:
    legacy = {tuple(value): key for key, value in _config()["legacy_mapping"].items()}
    result = {}
    for row in catalog():
        for option in row["subtypes"] or [None]:
            category = row["id"]
            subtype = option["id"] if option else None
            fresh_code = f"v2_{category}_{subtype}" if subtype else f"v2_{category}"
            result[category, subtype] = legacy.get((category, subtype), fresh_code)
    return result


@lru_cache(maxsize=1)
def _reverse_codes() -> dict[str, tuple[str, str | None]]:
    return {v: k for k, v in _codes().items()}


def storage_code(group: str, category: str, subtype: str | None) -> str:
    """Reuse a historic leaf only where its meaning is equivalent."""
    validate_choice(group, category, subtype)
    return _codes()[category, subtype]


def display_choice(category: str, subtype: str | None = None) -> str:
    row = by_id()[category]
    name = next((s["name"] for s in row["subtypes"] if s["id"] == subtype), None)
    return f"{row['name']} · {name}" if name else row["name"]


def project_legacy(code: str | None) -> dict:
    """Read projection only. No database row or evaluated photo label is changed."""
    category, subtype = _reverse_codes().get(code, (None, None))
    reason = "" if category else _config()["legacy_review"].get(code, "No explicit mapping for this historical code.")
    return {
        "original_code": code,
        "group": by_id()[category]["group"] if category else None,
        "category": category,
        "subtype": subtype,
        "needs_review": bool(reason),
        "reason": reason,
    }


def storage_choices() -> dict[str, tuple[str, str | None]]:
    return _reverse_codes().copy()


def category_filter_options() -> dict[str, list[tuple[str, str]]]:
    """Prefixed parent values keep saved links to exact original categories unambiguous."""
    return {
        label: [(f"category/{row['id']}", row["name"]) for row in catalog() if row["group"] == group]
        for group, label in GROUP_NAMES.items()
    }


def parent_filter(value: str) -> str | None:
    if value.startswith("category/"):
        category = value.removeprefix("category/")
        if category in by_id():
            return category
    return None
