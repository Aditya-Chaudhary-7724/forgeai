"""ForgeAI on Streamlit Community Cloud: entrypoint `deploy/streamlit-cloud/app.py`.

One process with no Docker and no open port:
  * secrets come from st.secrets (falling back to the environment) and are copied into os.environ;
  * hosted defaults: Groq (openai/gpt-oss-20b), fastembed/ONNX embeddings, SQLite in a temp dir,
    forced fast profile, one build at a time;
  * the FastAPI app runs in-process (forgeai.api.inprocess), and the UI talks to it through an ASGI client;
  * the three committed demo agents are registered and their indexes built once per process.
See deploy/streamlit-cloud/DEPLOY.md.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import streamlit as st

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:  # Streamlit puts the entrypoint's folder on sys.path, not the repo root
    sys.path.insert(0, str(REPO))

from forgeai.api.inprocess import InProcessAPI, apply_secrets, hosted_defaults  # noqa: E402
from forgeai.webui import render, setup_page  # noqa: E402

# Leak-free fast-profile builds committed in the repo (see README "Demo results").
DEMO_RUNS = {"demo-hr-policy": "hr-policy", "demo-ship-spares": "procurement", "demo-garden": "greenfield"}


def _secrets() -> dict:
    try:
        return dict(st.secrets)
    except Exception:  # no secrets.toml locally: env vars only
        return {}


@st.cache_resource(show_spinner="Starting ForgeAI: loading the embedding model and the three demo agents…")
def boot() -> InProcessAPI:
    applied = apply_secrets(_secrets())
    hosted_defaults(Path(os.environ.get("FORGEAI_DATA_DIR", Path(tempfile.gettempdir()) / "forgeai-cloud")))
    api = InProcessAPI()
    runs = REPO / "runs" / "fast_profile_7b"
    api.seed({bid: next(runs.glob(f"*{pattern}*")) for bid, pattern in DEMO_RUNS.items()})
    n = api.preload()
    print(f"forgeai: secrets applied={applied} model={api.settings.model} "
          f"embed={api.settings.embed_backend} agents preloaded={n}", flush=True)
    return api


setup_page()
api = boot()
render(lambda key: api.client(key), server_key=api.settings.api_key, api_label="in-process")
