"""
Central configuration for JARVIS.

All secrets come from environment variables (loaded from a local .env file
via python-dotenv, if installed). Nothing is ever hardcoded.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()
except ImportError:
    # python-dotenv not installed: still works if real environment
    # variables are set directly (e.g. in a deployment environment).
    pass


def _bool_env(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # --- LLM backend ---
    llm_provider: str = field(default_factory=lambda: os.getenv("JARVIS_LLM_PROVIDER", "gemini"))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.0-flash"))

    # --- API server ---
    api_host: str = field(default_factory=lambda: os.getenv("JARVIS_API_HOST", "127.0.0.1"))
    api_port: int = field(default_factory=lambda: int(os.getenv("JARVIS_API_PORT", "8777")))
    api_key: str = field(default_factory=lambda: os.getenv("JARVIS_API_KEY", ""))
    allow_remote: bool = field(default_factory=lambda: _bool_env("JARVIS_ALLOW_REMOTE", False))
    rate_limit_per_minute: int = field(default_factory=lambda: int(os.getenv("JARVIS_RATE_LIMIT", "60")))

    # --- Paths ---
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("JARVIS_DATA_DIR", str(Path.home() / ".jarvis"))))

    # --- Voice ---
    wake_word: str = field(default_factory=lambda: os.getenv("JARVIS_WAKE_WORD", "hey jarvis"))
    voice_language: str = field(default_factory=lambda: os.getenv("JARVIS_VOICE_LANG", "en-IN"))

    # --- Safety ---
    require_confirmation: bool = field(default_factory=lambda: _bool_env("JARVIS_REQUIRE_CONFIRMATION", True))

    def __post_init__(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "logs").mkdir(exist_ok=True)

    def validate_for_server(self) -> list[str]:
        """Return a list of human-readable problems with the current config
        that matter before exposing the API server. Empty list == OK."""
        problems = []
        if self.allow_remote and not self.api_key:
            problems.append(
                "JARVIS_ALLOW_REMOTE is on but JARVIS_API_KEY is empty. "
                "Set JARVIS_API_KEY before binding to anything other than localhost."
            )
        if self.allow_remote and self.api_host in ("127.0.0.1", "localhost"):
            # Not actually a problem, just means the flag has no effect yet.
            pass
        return problems


settings = Settings()
