"""Hazard category list (loaded from ``config/taxonomy.json``)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .settings import PACKAGE_DIR


@dataclass(frozen=True)
class Category:
    code: str
    name: str
    group: str
    ai: bool
    default_consequence: int
    why: str = ""
    ppe: str = ""
    # Eligible for an optional experimental observation as well as manual reporting.
    experimental: bool = False


@lru_cache(maxsize=1)
def categories() -> dict[str, Category]:
    data = json.loads((PACKAGE_DIR / "config" / "taxonomy.json").read_text())
    return {c["code"]: Category(**c) for c in data["categories"]}


def get(code: str) -> Category:
    try:
        return categories()[code]
    except KeyError as exc:
        raise ValueError(f"Unknown hazard category: {code!r}") from exc


def name(code: str | None) -> str:
    """Display name. A code that is no longer in the taxonomy (a retired check, kept in old AI output) is shown as
    retired instead of failing the page."""
    if not code:
        return "Not classified"
    c = categories().get(code)
    return c.name if c else "Retired hazard type"


def ai_codes() -> list[str]:
    """Categories the AI is allowed to suggest (the evaluated subset)."""
    return [c.code for c in categories().values() if c.ai]


def release() -> dict | None:
    """The release-gate decision (written by `python -m evaluation.release_gate`), or None if absent."""
    from .settings import get_settings

    path = get_settings().ai_release_file
    try:
        value = json.loads(path.read_text()) if path.is_file() else None
        return value if isinstance(value, dict) and isinstance(value.get("approved"), list) else None
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=8)
def _digest(path: str, size: int, modified: int) -> str:
    del size, modified  # part of the cache key, so replacement invalidates the fingerprint
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def file_digest(path: Path) -> str | None:
    try:
        stat = path.stat()
        return _digest(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return None


def evidence_matches_runtime(r: dict) -> bool:
    from .settings import get_settings

    s = get_settings()
    contract = r.get("runtime_contract") or {}
    if s.detector != "yolo" or contract.get("detector") != f"yolo:{Path(s.yolo_weights).stem}":
        return False
    return bool(
        contract.get("weights_sha256")
        and file_digest(Path(s.yolo_weights)) == contract["weights_sha256"]
        and s.yolo_conf == contract.get("confidence")
        and file_digest(PACKAGE_DIR / "detection" / "rules.py") == contract.get("rules_sha256")
    )


def enabled_codes() -> list[str]:
    """Experimental suggestions with matching benchmark evidence. Missing evidence fails closed.
    Mock mode is explicitly artificial and is retained for offline software tests only.
    Manual categories are independent of this gate."""
    from .settings import get_settings

    r = release()
    if get_settings().detector == "mock":
        approved = set(r.get("approved", [])) if r else set(ai_codes())
    elif not r or not evidence_matches_runtime(r):
        return []
    else:
        approved = set(r.get("approved", []))
    return [c for c in ai_codes() if c in approved]


def grouped() -> dict[str, list[Category]]:
    out: dict[str, list[Category]] = {}
    for c in categories().values():
        out.setdefault(c.group, []).append(c)
    return out


def manual_codes() -> list[str]:
    """Physical conditions a reporter can select regardless of model availability."""
    return [c.code for c in categories().values() if not c.ai]


def release_note(code: str) -> str | None:
    """Caveat attached to a released hazard type in the release file (e.g. failed external validation)."""
    r = release() or {}
    note = (r.get("notes") or {}).get(code)
    return note.get("label") if isinstance(note, dict) else None
