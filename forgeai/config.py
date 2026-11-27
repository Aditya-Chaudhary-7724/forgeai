"""Central configuration, read from environment variables (and an optional .env).

Every knob lives here so CLI, API and tests share one source of truth.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env", override=False)


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


@dataclass(frozen=True)
class Settings:
    llm_backend: str = field(default_factory=lambda: _env("FORGEAI_LLM_BACKEND", "ollama"))
    model: str = field(default_factory=lambda: _env("FORGEAI_MODEL", "qwen2.5:7b"))
    judge_model: str = field(
        default_factory=lambda: _env("FORGEAI_JUDGE_MODEL", _env("FORGEAI_MODEL", "qwen2.5:7b"))
    )
    ollama_host: str = field(default_factory=lambda: _env("OLLAMA_HOST", "http://localhost:11434"))
    num_ctx: int = field(default_factory=lambda: int(_env("FORGEAI_NUM_CTX", "8192")))
    openai_base_url: str = field(
        default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
    )
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY", ""))
    llm_timeout: float = field(default_factory=lambda: float(_env("FORGEAI_LLM_TIMEOUT", "180")))
    llm_cache: bool = field(default_factory=lambda: _env("FORGEAI_LLM_CACHE", "1") == "1")

    embed_backend: str = field(
        default_factory=lambda: _env("FORGEAI_EMBED_BACKEND", "sentence-transformers")
    )
    embed_model: str = field(
        default_factory=lambda: _env("FORGEAI_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    )

    runs_dir: Path = field(default_factory=lambda: Path(_env("FORGEAI_RUNS_DIR", "runs")))
    cache_dir: Path = field(default_factory=lambda: Path(_env("FORGEAI_CACHE_DIR", ".cache")))
    prompts_dir: Path = field(
        default_factory=lambda: Path(_env("FORGEAI_PROMPTS_DIR", str(REPO_ROOT / "prompts")))
    )

    api_key: str = field(default_factory=lambda: _env("FORGEAI_API_KEY", ""))
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL", "sqlite:///./forgeai.db")
    )
    max_upload_mb: int = field(default_factory=lambda: int(_env("FORGEAI_MAX_UPLOAD_MB", "10")))
    max_upload_files: int = field(
        default_factory=lambda: int(_env("FORGEAI_MAX_UPLOAD_FILES", "30"))
    )
    http_timeout: float = field(default_factory=lambda: float(_env("FORGEAI_HTTP_TIMEOUT", "8")))

    def with_overrides(self, **kwargs: object) -> "Settings":
        clean = {k: v for k, v in kwargs.items() if v is not None}
        return replace(self, **clean)


def get_settings() -> Settings:
    """Fresh settings object (re-reads env so tests can monkeypatch)."""
    return Settings()
