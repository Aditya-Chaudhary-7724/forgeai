"""Embeddings: sentence-transformers (BAAI/bge-small-en-v1.5) or an offline hash embedder.

Embeddings are cached on disk keyed by sha256(text) so re-chunking during
optimisation only embeds new chunks.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Protocol

import numpy as np

from forgeai.config import Settings, get_settings
from forgeai.textutil import tokens

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str], *, is_query: bool = False) -> np.ndarray: ...


class HashEmbedder:
    """Deterministic bag-of-words + bigram hashing embedder (tests / offline)."""

    name = "hash"

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def embed(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = tokens(t, drop_stopwords=True)
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest()[:8], 16)
                out[i, h % self.dim] += 1.0
            n = np.linalg.norm(out[i])
            if n > 0:
                out[i] /= n
        return out


class SentenceTransformerEmbedder:
    _models: dict[str, object] = {}
    _lock = threading.Lock()

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        import torch  # noqa: F401  - must be loaded before faiss (docs/ai-usage.md, bug #1)

        self.name = model_name
        self.cache_path = cache_dir / "emb" / (model_name.replace("/", "__") + ".npz")
        self._cache: dict[str, np.ndarray] | None = None
        self.dim = 0

    def _model(self):  # type: ignore[no-untyped-def]
        with self._lock:
            if self.name not in self._models:
                from sentence_transformers import SentenceTransformer

                self._models[self.name] = SentenceTransformer(self.name, device="cpu")
            return self._models[self.name]

    def _load_cache(self) -> dict[str, np.ndarray]:
        if self._cache is None:
            self._cache = {}
            if self.cache_path.exists():
                try:
                    with np.load(self.cache_path) as z:
                        self._cache = {k: z[k] for k in z.files}
                except Exception:
                    self._cache = {}
        return self._cache

    def embed(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        if is_query:
            texts = [BGE_QUERY_PREFIX + t for t in texts] if "bge" in self.name.lower() else texts
            vecs = self._model().encode(texts, normalize_embeddings=True, show_progress_bar=False)  # type: ignore[attr-defined]
            arr = np.asarray(vecs, dtype=np.float32)
            self.dim = arr.shape[1]
            return arr
        with self._lock:
            cache = self._load_cache()
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in cache]
        if missing:
            vecs = self._model().encode([texts[i] for i in missing], normalize_embeddings=True,  # type: ignore[attr-defined]
                                        batch_size=32, show_progress_bar=False)
            with self._lock:
                for i, v in zip(missing, vecs):
                    cache[keys[i]] = np.asarray(v, dtype=np.float32)
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.cache_path.with_suffix(".tmp.npz")
                np.savez(tmp, **cache)
                tmp.replace(self.cache_path)
        arr = np.stack([cache[k] for k in keys]) if keys else np.zeros((0, 384), dtype=np.float32)
        self.dim = arr.shape[1] if arr.size else 384
        return arr


_EMBEDDERS: dict[tuple[str, str], Embedder] = {}


def get_embedder(settings: Settings | None = None) -> Embedder:
    settings = settings or get_settings()
    key = (settings.embed_backend, settings.embed_model)
    if key not in _EMBEDDERS:
        if settings.embed_backend == "hash":
            _EMBEDDERS[key] = HashEmbedder()
        else:
            _EMBEDDERS[key] = SentenceTransformerEmbedder(settings.embed_model, settings.cache_dir)
    return _EMBEDDERS[key]


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if a.size == 0 or b.size == 0:
        return np.zeros((a.shape[0], b.shape[0] if b.ndim == 2 else 0), dtype=np.float32)
    return a @ b.T
