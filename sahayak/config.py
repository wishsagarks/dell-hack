"""Settings from environment variables. Everything defaults to local-only."""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
REPO_DIR = PACKAGE_DIR.parent
WEB_DIR = REPO_DIR / "web"


def _bool(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.environ.get("SAHAYAK_DB", str(REPO_DIR / "var" / "sahayak.db")))
    # Optional local model endpoints (OpenAI-compatible chat for LLM/VLM; simple POST for STT).
    llm_url: str | None = field(default_factory=lambda: os.environ.get("SAHAYAK_LLM_URL"))
    llm_model: str = field(default_factory=lambda: os.environ.get("SAHAYAK_LLM_MODEL", "sarvam-30b"))
    vlm_url: str | None = field(default_factory=lambda: os.environ.get("SAHAYAK_VLM_URL"))
    vlm_model: str = field(default_factory=lambda: os.environ.get("SAHAYAK_VLM_MODEL", "local-vlm"))
    stt_url: str | None = field(default_factory=lambda: os.environ.get("SAHAYAK_STT_URL"))
    # Refuse model endpoints outside loopback/LAN unless explicitly allowed.
    allow_remote: bool = field(default_factory=lambda: _bool("SAHAYAK_ALLOW_REMOTE"))
    # When set, every API call must carry this token (use when serving the LAN from a GB10).
    api_token: str | None = field(default_factory=lambda: os.environ.get("SAHAYAK_TOKEN") or None)
    session_ttl_s: int = field(default_factory=lambda: int(os.environ.get("SAHAYAK_SESSION_TTL", "1800")))
    seed_samples: bool = field(default_factory=lambda: _bool("SAHAYAK_SEED_SAMPLES", True))
    # Fixed "today" for reproducible demos and tests (YYYY-MM-DD).
    today_override: str | None = field(default_factory=lambda: os.environ.get("SAHAYAK_TODAY"))

    def today(self) -> dt.date:
        if self.today_override:
            return dt.date.fromisoformat(self.today_override)
        return dt.date.today()
