"""Runtime configuration, read from environment variables (or a .env file).

All variables are prefixed with ``SHMS_``. See ``.env.example`` for the full list.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import HttpUrl

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, existing environment wins."""
    if not path.is_file():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(name: str, default: str) -> str:
    return os.environ.get(f"SHMS_{name}", default)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", f"sqlite:///{PROJECT_DIR / 'shms.db'}"))
    upload_dir: Path = field(default_factory=lambda: Path(_env("UPLOAD_DIR", str(PROJECT_DIR / "uploads"))))
    # Which AI detector the app uses: "yolo", "ollama" or "mock".
    detector: str = field(default_factory=lambda: _env("DETECTOR", "mock"))
    yolo_weights: str = field(
        default_factory=lambda: _env("YOLO_WEIGHTS", str(PROJECT_DIR / "models" / "sh17_yolo9e.pt"))
    )
    yolo_conf: float = field(default_factory=lambda: float(_env("YOLO_CONF", "0.35")))
    yolo_device: str = field(default_factory=lambda: _env("YOLO_DEVICE", ""))  # "", "cpu", "mps", "cuda:0"
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "qwen2.5vl:7b"))
    ollama_prompt: str = field(default_factory=lambda: _env("OLLAMA_PROMPT", "v2"))
    ollama_timeout_s: float = field(default_factory=lambda: float(_env("OLLAMA_TIMEOUT_S", "120")))
    # Release-gate decision: which hazard types passed held-out evaluation (see evaluation/release_gate.py).
    ai_release_file: Path = field(
        default_factory=lambda: Path(_env("AI_RELEASE_FILE", str(PACKAGE_DIR / "config" / "ai_release.json")))
    )
    # Key that signs session cookies and CSRF tokens. If unset, a random key is created once in instance/secret_key
    # (git-ignored). Set SHMS_SECRET_KEY in production.
    secret_key: str = field(default_factory=lambda: _env("SECRET_KEY", ""))
    # Folder for generated local state (the secret key file). Docker points it at the /data volume.
    instance_dir: Path = field(default_factory=lambda: Path(_env("INSTANCE_DIR", str(PROJECT_DIR / "instance"))))
    site_photo: Path = field(
        default_factory=lambda: Path(_env("SITE_PHOTO", str(PROJECT_DIR / "instance" / "refinery-aerial.jpg")))
    )
    # Accept the X-User-Id header on the JSON API instead of a token. ONLY for tests and local scripts.
    demo_header_auth: bool = field(default_factory=lambda: _env("DEMO_HEADER_AUTH", "0") == "1")
    # EXPERIMENTAL unsafe-condition suggestions (liquid on the floor, obstructed walkway); off by default.
    experimental_conditions: bool = field(default_factory=lambda: _env("EXPERIMENTAL_CONDITIONS", "0") == "1")
    # Test mail backend: every notification is also written as an .eml file here (no e-mail is sent).
    mail_outbox: Path = field(default_factory=lambda: Path(_env("MAIL_OUTBOX", str(PROJECT_DIR / "outbox"))))
    # Minimum AI confidence for a suggestion to be pre-selected in the report form.
    suggest_threshold: float = field(default_factory=lambda: float(_env("SUGGEST_THRESHOLD", "0.35")))
    # Project setting for "since start of shift": 12-hour shifts, day shift starting at this local hour
    # (night shift starts 12 h later), and the site's offset from UTC (the database stores naive UTC).
    shift_start_hour: int = field(default_factory=lambda: int(_env("SHIFT_START_HOUR", "6")))
    site_utc_offset_h: float = field(default_factory=lambda: float(_env("SITE_UTC_OFFSET_H", "4")))
    # Public demo (Hugging Face Space): warning banner on every page, fresh seeded data on every start, a secret key
    # and a real detector are required. Off for local and graded use.
    demo_mode: bool = field(default_factory=lambda: _env("DEMO_MODE", "0") == "1")
    # Local, isolated walkthrough with switchable synthetic personas and a displayed practice password.
    review_mode: bool = field(default_factory=lambda: _env("REVIEW_MODE", "0") == "1")
    # Canonical origin printed on equipment labels. Unset and review-mode labels use loopback.
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", ""))
    # Form and API submissions (POST/PUT/PATCH/DELETE) allowed per client IP per minute; 0 = no limit.
    rate_limit_per_min: int = field(default_factory=lambda: int(_env("RATE_LIMIT_PER_MIN", "0")))

    def __post_init__(self) -> None:
        if not self.public_base_url:
            return
        message = "SHMS_PUBLIC_BASE_URL must be an HTTP(S) origin, for example https://shms.example.org"
        if not re.fullmatch(r"https?://[^\s\\/?#@]+/?", self.public_base_url, flags=re.IGNORECASE):
            raise ValueError(message)
        try:
            origin = HttpUrl(self.public_base_url)
        except ValueError as exc:
            raise ValueError(message) from exc
        object.__setattr__(self, "public_base_url", str(origin).rstrip("/"))


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _load_dotenv(PROJECT_DIR / ".env")
        _settings = Settings()
    return _settings


def override_settings(**kwargs) -> Settings:
    """Replace the cached settings (used by tests and scripts)."""
    global _settings
    base = get_settings()
    _settings = Settings(**{**base.__dict__, **kwargs})
    return _settings
