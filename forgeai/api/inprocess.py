"""Run the FastAPI app inside the current process, with no port and no server thread.

Used by the Streamlit Community Cloud entrypoint (deploy/streamlit-cloud/app.py). The UI keeps talking
HTTP semantics (bearer auth, 4xx/429/502, upload limits) to the *same* ASGI app, but requests go through
Starlette's in-process transport instead of a socket. See docs/decisions.md (D14) for why this is used
instead of uvicorn in a background thread.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from forgeai.config import Settings, get_settings

ENV_PREFIXES = ("FORGEAI_", "GROQ_", "OPENAI_", "DATABASE_URL", "HF_")
# gpt-oss-20b returned HTTP 400 on the hosted app with this client's requests; llama-3.3-70b is no longer served
GROQ_DEFAULT_MODEL = "qwen/qwen3.8-27b"


def apply_secrets(secrets_map: Mapping[str, Any]) -> list[str]:
    """Copy top-level scalar secrets (e.g. ``st.secrets``) into the environment. Secrets win over env.

    Returns the names applied (never the values) so callers can log them.
    """
    applied = []
    for key, value in secrets_map.items():
        if key.startswith(ENV_PREFIXES) and isinstance(value, (str, int, float, bool)):
            os.environ[key] = str(value)
            applied.append(key)
    return sorted(applied)


def hosted_defaults(data_dir: Path) -> None:
    """Defaults for a small free host. Only fills in variables that are still unset."""
    data_dir.mkdir(parents=True, exist_ok=True)
    defaults = {
        "FORGEAI_LLM_BACKEND": "openai",
        "OPENAI_BASE_URL": "https://api.groq.com/openai/v1",
        "FORGEAI_MODEL": GROQ_DEFAULT_MODEL,
        "FORGEAI_EMBED_BACKEND": "fastembed",
        "FORGEAI_LLM_TIMEOUT": "90",
        "FORGEAI_FORCE_FAST": "1",
        "FORGEAI_MAX_ACTIVE_BUILDS": "1",
        "FORGEAI_MAX_BUILDS_PER_DAY": "5",
        "FORGEAI_MAX_UPLOAD_FILES": "5",
        "FORGEAI_MAX_UPLOAD_MB": "5",
        "DATABASE_URL": f"sqlite:///{data_dir / 'forgeai.db'}",
        "FORGEAI_RUNS_DIR": str(data_dir / "runs"),
        "FORGEAI_CACHE_DIR": str(data_dir / "cache"),
    }
    for k, v in defaults.items():
        os.environ.setdefault(k, v)
    # reasoning_effort is a gpt-oss parameter; other models would reject it
    if "FORGEAI_OPENAI_EXTRA_BODY" not in os.environ and os.environ["FORGEAI_MODEL"].startswith("openai/gpt-oss"):
        os.environ["FORGEAI_OPENAI_EXTRA_BODY"] = '{"reasoning_effort": "low"}'
    if not os.environ.get("FORGEAI_API_KEY"):
        # nothing outside this process can reach the in-process API, so a per-boot random key is enough
        os.environ["FORGEAI_API_KEY"] = secrets.token_urlsafe(32)


class InProcessAPI:
    """The ForgeAI API, created once per process, with a factory for in-process HTTP clients."""

    base_url = "http://forgeai.inprocess"

    def __init__(self, settings: Settings | None = None) -> None:
        from forgeai.api.app import create_app

        self.settings = settings or get_settings()
        self.app = create_app(self.settings)
        self.state = self.app.state.forge

    def client(self, api_key: str | None = None) -> TestClient:
        """A fresh client per use: closing one (``with api.client() as c``) never affects another."""
        key = self.settings.api_key if api_key is None else api_key
        return TestClient(self.app, base_url=self.base_url, raise_server_exceptions=False,
                          headers={"Authorization": f"Bearer {key}"})

    def seed(self, demos: Mapping[str, Path]) -> list[str]:
        from forgeai.api.seed import register_run

        return [str(register_run(self.state.repo, build_id, run, self.settings)) for build_id, run in demos.items()]

    def preload(self) -> int:
        """Build every finished agent's retrieval index now (synchronously), so the first chat is instant."""
        from forgeai.api.app import _preload

        _preload(self.state)
        return len(self.state.runtimes)
