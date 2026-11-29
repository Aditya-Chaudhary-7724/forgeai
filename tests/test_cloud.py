"""Streamlit Community Cloud profile: secrets → env, hosted defaults, in-process API, the real entrypoint."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from forgeai.api.inprocess import InProcessAPI, apply_secrets, hosted_defaults

REPO = Path(__file__).resolve().parent.parent
ENTRY = REPO / "deploy" / "streamlit-cloud" / "app.py"
CLOUD_REQS = REPO / "deploy" / "streamlit-cloud" / "requirements.txt"
AUTH_HDR = {"Authorization": "Bearer test-key"}


@pytest.fixture(autouse=True)
def restore_environ():
    """apply_secrets/hosted_defaults write os.environ directly; undo it after every test."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


def test_secrets_win_over_env_and_only_known_scalars_are_applied(monkeypatch) -> None:
    monkeypatch.setenv("FORGEAI_MODEL", "from-env")
    applied = apply_secrets({"GROQ_API_KEY": "gsk_x", "FORGEAI_MODEL": "from-secrets", "random": "no",
                             "FORGEAI_TABLE": {"nested": 1}})
    assert applied == ["FORGEAI_MODEL", "GROQ_API_KEY"]
    assert os.environ["FORGEAI_MODEL"] == "from-secrets" and os.environ["GROQ_API_KEY"] == "gsk_x"
    assert "random" not in os.environ and "FORGEAI_TABLE" not in os.environ


def test_hosted_defaults_fill_only_unset(monkeypatch, tmp_path) -> None:
    for k in ("FORGEAI_LLM_BACKEND", "FORGEAI_MODEL", "FORGEAI_EMBED_BACKEND", "FORGEAI_API_KEY",
              "FORGEAI_OPENAI_EXTRA_BODY", "FORGEAI_FORCE_FAST"):
        monkeypatch.delenv(k, raising=False)
    hosted_defaults(tmp_path / "d")
    assert os.environ["FORGEAI_LLM_BACKEND"] == "openai" and os.environ["FORGEAI_MODEL"] == "openai/gpt-oss-20b"
    assert os.environ["FORGEAI_EMBED_BACKEND"] == "fastembed" and os.environ["FORGEAI_FORCE_FAST"] == "1"
    assert "reasoning_effort" in os.environ["FORGEAI_OPENAI_EXTRA_BODY"]
    assert len(os.environ["FORGEAI_API_KEY"]) >= 32  # random per boot
    monkeypatch.setenv("FORGEAI_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.delenv("FORGEAI_OPENAI_EXTRA_BODY")
    hosted_defaults(tmp_path / "d")
    assert "FORGEAI_OPENAI_EXTRA_BODY" not in os.environ  # gpt-oss-only parameter is not forced on other models


def test_in_process_api_keeps_http_contract() -> None:
    api = InProcessAPI()
    with api.client() as c:
        assert c.get("/health").status_code == 200
        assert c.get("/config").json()["llm_backend"] == "fake"
    with api.client(api_key="wrong") as c:
        assert c.get("/builds").status_code == 401
    run = next((REPO / "runs" / "fast_profile_7b").glob("*hr-policy*"))
    api.seed({"demo-hr": run})
    assert api.preload() == 1
    with api.client() as c:  # a fresh client still works after the previous one was closed
        r = c.post("/agents/demo-hr/chat", json={"message": "How many days of annual leave?"})
    assert r.status_code == 200 and r.json()["answer"]


def test_cloud_entrypoint_boots_with_three_ready_agents_and_answers() -> None:
    from streamlit.testing.v1 import AppTest

    import streamlit as st

    st.cache_resource.clear()
    at = AppTest.from_file(str(ENTRY), default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    agents = [s for s in at.selectbox if s.label == "Agent"][0]
    assert sorted(agents.options) == ["succeeded · demo-garden", "succeeded · demo-hr-policy",
                                      "succeeded · demo-ship-spares"]
    assert any("fast profile" in i.value for i in at.info)  # Build tab shows the forced profile
    agents.set_value("demo-hr-policy")
    [t for t in at.text_input if t.label == "Question"][0].set_value("How many days of annual leave?")
    at.run()
    [b for b in at.button if b.label == "Ask"][0].click().run()
    assert not at.exception and not at.error
    assert [x.value for x in list(at.success) + list(at.warning) if "fast profile" not in x.value]
    st.cache_resource.clear()


def test_cloud_requirements_are_torch_free_and_pinned() -> None:
    lines = [ln.strip() for ln in CLOUD_REQS.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    names = {ln.split("==")[0].lower() for ln in lines}
    assert all("==" in ln for ln in lines)
    assert {"fastembed", "onnxruntime", "streamlit", "fastapi", "faiss-cpu"} <= names
    assert not names & {"torch", "sentence-transformers", "transformers"}
