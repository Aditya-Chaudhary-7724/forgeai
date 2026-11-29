"""Central configuration, read from environment variables (and an optional .env).

Every knob lives here so CLI, API and tests share one source of truth.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env", override=False)


# Live-demo profile shared by `forgeai build --fast` and the API's FORGEAI_FORCE_FAST (hosted demo).
FAST_PROFILE = {"model": "qwen2.5:3b", "n_evals": 20, "max_iters": 1}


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
    # GROQ_API_KEY is accepted as an alias so a Groq key can be set under its usual name (e.g. a HF Space secret)
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY", _env("GROQ_API_KEY", "")))
    # json_object (portable) | json_schema (provider-side best-effort schema; only some models support it)
    openai_json_mode: str = field(default_factory=lambda: _env("FORGEAI_OPENAI_JSON_MODE", "json_object"))
    # extra JSON merged into every /chat/completions body, e.g. {"reasoning_effort": "low"} for gpt-oss models
    openai_extra_body: dict = field(default_factory=lambda: json.loads(_env("FORGEAI_OPENAI_EXTRA_BODY", "{}")))
    rate_limit_retries: int = field(default_factory=lambda: int(_env("FORGEAI_RATE_LIMIT_RETRIES", "5")))
    rate_limit_max_wait: float = field(default_factory=lambda: float(_env("FORGEAI_RATE_LIMIT_MAX_WAIT", "60")))
    llm_timeout: float = field(default_factory=lambda: float(_env("FORGEAI_LLM_TIMEOUT", "180")))
    llm_cache: bool = field(default_factory=lambda: _env("FORGEAI_LLM_CACHE", "1") == "1")

    embed_backend: str = field(
        default_factory=lambda: _env("FORGEAI_EMBED_BACKEND", "sentence-transformers")
    )
    embed_model: str = field(
        default_factory=lambda: _env("FORGEAI_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    )

    # passages per embedding batch; empty = backend default (32 torch, 4 fastembed). On ONNX, activation memory
    # grows with batch x 512 tokens: 32 peaked at 944 MB vs 307 MB for 4, at the same speed (docs/ai-usage.md bug 24)
    embed_batch_size: int | None = field(
        default_factory=lambda: int(v) if (v := _env("FORGEAI_EMBED_BATCH", "")) else None)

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
    # Hosted-demo guards (0 = off). force_fast pins every API build to the fast profile.
    force_fast: bool = field(default_factory=lambda: _env("FORGEAI_FORCE_FAST", "0") == "1")
    max_active_builds: int = field(default_factory=lambda: int(_env("FORGEAI_MAX_ACTIVE_BUILDS", "0")))
    max_builds_per_day: int = field(default_factory=lambda: int(_env("FORGEAI_MAX_BUILDS_PER_DAY", "0")))
    preload_agents: bool = field(default_factory=lambda: _env("FORGEAI_PRELOAD_AGENTS", "0") == "1")
    http_timeout: float = field(default_factory=lambda: float(_env("FORGEAI_HTTP_TIMEOUT", "8")))

    def with_overrides(self, **kwargs: object) -> "Settings":
        clean = {k: v for k, v in kwargs.items() if v is not None}
        return replace(self, **clean)


def get_settings() -> Settings:
    """Fresh settings object (re-reads env so tests can monkeypatch)."""
    return Settings()
