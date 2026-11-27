from __future__ import annotations

import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def offline_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Every test runs offline: fake LLM, hash embedder, isolated cache/runs/db."""
    monkeypatch.setenv("FORGEAI_LLM_BACKEND", "fake")
    monkeypatch.setenv("FORGEAI_EMBED_BACKEND", "hash")
    monkeypatch.setenv("FORGEAI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FORGEAI_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("FORGEAI_API_KEY", "test-key")
    monkeypatch.setenv("FORGEAI_MODEL", "fake-model")
    monkeypatch.setenv("FORGEAI_JUDGE_MODEL", "fake-judge")


@pytest.fixture
def docs_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "docs"
    shutil.copytree(FIXTURES / "docs", dst)
    return dst
