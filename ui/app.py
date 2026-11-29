"""ForgeAI Streamlit UI over HTTP (local / Docker).

    FORGEAI_API_URL=http://localhost:8000 FORGEAI_API_KEY=... streamlit run ui/app.py

If FORGEAI_API_KEY is set in the UI's environment, it is used server-side and never sent to the browser.
Otherwise the sidebar asks for it. The UI itself lives in forgeai/webui.py.
"""

from __future__ import annotations

import os

import httpx

from forgeai.webui import render, setup_page

API = os.environ.get("FORGEAI_API_URL", "http://localhost:8000").rstrip("/")


def make_client(api_key: str) -> httpx.Client:
    return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {api_key}"}, timeout=600)


setup_page()
render(make_client, server_key=os.environ.get("FORGEAI_API_KEY", ""), api_label=API)
