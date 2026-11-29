"""Embeddings: sentence-transformers or fastembed/ONNX (both BAAI/bge-small-en-v1.5), or an offline hash embedder.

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


class _CachedEmbedder:
    """Shared logic: BGE query prefix, L2 normalisation and a per-backend on-disk passage cache."""

    _lock = threading.Lock()
    default_batch_size = 32

    def __init__(self, model_name: str, cache_path: Path, batch_size: int | None = None) -> None:
        self.name = model_name
        self.batch_size = batch_size or self.default_batch_size
        self.cache_path = cache_path
        self._cache: dict[str, np.ndarray] | None = None
        self.dim = 0

    def _encode(self, texts: list[str]) -> np.ndarray:  # pragma: no cover - implemented by backends
        raise NotImplementedError

    def _encode_normalised(self, texts: list[str]) -> np.ndarray:
        arr = np.asarray(self._encode(texts), dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        return arr / np.where(norms == 0, 1.0, norms)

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
            arr = self._encode_normalised(texts)
            self.dim = arr.shape[1]
            return arr
        with self._lock:
            cache = self._load_cache()
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in cache]
        if missing:
            vecs = self._encode_normalised([texts[i] for i in missing])
            with self._lock:
                for i, v in zip(missing, vecs):
                    cache[keys[i]] = v
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.cache_path.with_suffix(".tmp.npz")
                np.savez(tmp, **cache)
                tmp.replace(self.cache_path)
        arr = np.stack([cache[k] for k in keys]) if keys else np.zeros((0, 384), dtype=np.float32)
        self.dim = arr.shape[1] if arr.size else 384
        return arr


class SentenceTransformerEmbedder(_CachedEmbedder):
    """PyTorch sentence-transformers (the local default)."""

    _models: dict[str, object] = {}

    def __init__(self, model_name: str, cache_dir: Path, batch_size: int | None = None) -> None:
        import torch  # noqa: F401  - must be loaded before faiss (docs/ai-usage.md, bug #1)

        super().__init__(model_name, cache_dir / "emb" / (model_name.replace("/", "__") + ".npz"), batch_size)

    def _model(self):  # type: ignore[no-untyped-def]
        with self._lock:
            if self.name not in self._models:
                from sentence_transformers import SentenceTransformer

                self._models[self.name] = SentenceTransformer(self.name, device="cpu")
            return self._models[self.name]

    def _encode(self, texts: list[str]) -> np.ndarray:
        return self._model().encode(texts, normalize_embeddings=True, batch_size=self.batch_size,  # type: ignore[attr-defined]
                                    show_progress_bar=False)


class FastEmbedEmbedder(_CachedEmbedder):
    """ONNX Runtime via fastembed: same model family, no torch (about 1/10 of the install size and RAM).

    fastembed serves BAAI/bge-small-en-v1.5 as a *quantized* ONNX export, so vectors are close to, but not
    identical to, sentence-transformers'. scripts/compare_embedders.py measures retrieval overlap@k.
    The passage cache is separate per backend, so the two kinds of vector are never mixed.
    """

    _models: dict[str, object] = {}
    default_batch_size = 4  # ONNX activation memory scales with batch x seq len; 4 is as fast as 32 on CPU

    def __init__(self, model_name: str, cache_dir: Path, batch_size: int | None = None) -> None:
        super().__init__(model_name, cache_dir / "emb" / ("fastembed__" + model_name.replace("/", "__") + ".npz"),
                         batch_size)
        self.model_dir = cache_dir / "fastembed"

    def _model(self):  # type: ignore[no-untyped-def]
        with self._lock:
            if self.name not in self._models:
                from fastembed import TextEmbedding

                self._models[self.name] = TextEmbedding(model_name=self.name, cache_dir=str(self.model_dir))
            return self._models[self.name]

    def _encode(self, texts: list[str]) -> np.ndarray:
        return np.stack(list(self._model().embed(texts, batch_size=self.batch_size)))  # type: ignore[attr-defined]


EMBED_BACKENDS = ("sentence-transformers", "fastembed", "hash")


_EMBEDDERS: dict[tuple[str, str], Embedder] = {}


def get_embedder(settings: Settings | None = None) -> Embedder:
    settings = settings or get_settings()
    key = (settings.embed_backend, settings.embed_model)
    if key not in _EMBEDDERS:
        if settings.embed_backend == "hash":
            _EMBEDDERS[key] = HashEmbedder()
        elif settings.embed_backend == "fastembed":
            _EMBEDDERS[key] = FastEmbedEmbedder(settings.embed_model, settings.cache_dir, settings.embed_batch_size)
        elif settings.embed_backend == "sentence-transformers":
            _EMBEDDERS[key] = SentenceTransformerEmbedder(settings.embed_model, settings.cache_dir,
                                                          settings.embed_batch_size)
        else:
            raise ValueError(f"unknown FORGEAI_EMBED_BACKEND={settings.embed_backend!r} (choose from {EMBED_BACKENDS})")
    return _EMBEDDERS[key]


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if a.size == 0 or b.size == 0:
        return np.zeros((a.shape[0], b.shape[0] if b.ndim == 2 else 0), dtype=np.float32)
    return a @ b.T
