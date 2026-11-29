"""Embedding backend switch: fastembed sits behind the same interface and never shares a cache with torch."""

from __future__ import annotations

import numpy as np
import pytest

from forgeai.config import get_settings
from forgeai.rag import embedder as emb


def test_backend_switch(monkeypatch) -> None:
    monkeypatch.setenv("FORGEAI_EMBED_BACKEND", "fastembed")
    e = emb.get_embedder(get_settings())
    assert isinstance(e, emb.FastEmbedEmbedder) and e.name == "BAAI/bge-small-en-v1.5"
    assert "fastembed__" in e.cache_path.name  # separate from sentence-transformers' cache
    assert e.batch_size == 4  # memory-safe ONNX default
    monkeypatch.setenv("FORGEAI_EMBED_BACKEND", "nope")
    with pytest.raises(ValueError, match="nope"):
        emb.get_embedder(get_settings())


def test_fastembed_wrapper_prefix_normalise_and_cache(monkeypatch, tmp_path) -> None:
    seen: list[list[str]] = []

    def fake_encode(self, texts):  # type: ignore[no-untyped-def]
        seen.append(list(texts))
        return np.array([[3.0, 4.0] for _ in texts])

    monkeypatch.setattr(emb.FastEmbedEmbedder, "_encode", fake_encode)
    e = emb.FastEmbedEmbedder("BAAI/bge-small-en-v1.5", tmp_path)
    v = e.embed(["a", "b"])
    assert np.allclose(v, [[0.6, 0.8], [0.6, 0.8]])  # L2-normalised
    e.embed(["a", "b"])  # served from the disk cache
    q = e.embed(["q"], is_query=True)
    assert seen == [["a", "b"], [emb.BGE_QUERY_PREFIX + "q"]] and np.isclose(np.linalg.norm(q), 1.0)
    assert e.cache_path.exists()
