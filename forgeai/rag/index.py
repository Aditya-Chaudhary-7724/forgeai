"""Hybrid retrieval: FAISS (dense, cosine via inner product on normalised vectors)
+ BM25, fused with weighted Reciprocal Rank Fusion (RRF).

RRF is used instead of score-mixing because dense cosine and BM25 scores live on
incomparable scales; ranks don't. ``min_score`` is applied to the dense cosine
(which is interpretable), except that a chunk in the BM25 top-3 is kept anyway:
exact identifiers (part numbers, clause ids) are where dense embeddings fail.

faiss is imported lazily, *after* the embedder has run: on macOS/arm64 loading
faiss's OpenMP before torch's segfaults inside torch (docs/ai-usage.md, bug #1).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from forgeai.rag.embedder import Embedder
from forgeai.schemas import Chunk, RetrievalConfig, RetrievedChunk
from forgeai.textutil import tokens

RRF_K = 60


@dataclass
class SearchResult:
    hits: list[RetrievedChunk]
    dropped: list[str]


class HybridIndex:
    def __init__(self, chunks: list[Chunk], embedder: Embedder) -> None:
        if not chunks:
            raise ValueError("cannot build an index over zero chunks")
        self.chunks = chunks
        self.by_id = {c.id: c for c in chunks}
        self.embedder = embedder
        vecs = embedder.embed([c.text for c in chunks])
        import faiss  # noqa: PLC0415 - deliberate late import, see module docstring

        self.vectors = np.ascontiguousarray(vecs, dtype=np.float32)
        self.faiss = faiss.IndexFlatIP(self.vectors.shape[1])
        self.faiss.add(self.vectors)
        self.bm25 = BM25Okapi([tokens(c.text) or ["_"] for c in chunks])

    # -------------------------------------------------------------- primitives
    def dense_scores(self, query: str) -> np.ndarray:
        q = self.embedder.embed([query], is_query=True)
        return (self.vectors @ q[0]).astype(np.float32)

    def dense_rank(self, query: str, n: int) -> list[tuple[int, float]]:
        q = self.embedder.embed([query], is_query=True).astype(np.float32)
        scores, idx = self.faiss.search(q, min(n, len(self.chunks)))
        return [(int(i), float(s)) for i, s in zip(idx[0], scores[0]) if i >= 0]

    def bm25_rank(self, query: str, n: int) -> list[tuple[int, float]]:
        q = tokens(query)
        if not q:
            return []
        scores = self.bm25.get_scores(q)
        order = np.argsort(-scores)[:n]
        return [(int(i), float(scores[i])) for i in order if scores[i] > 0]

    # -------------------------------------------------------------- hybrid
    def search(self, queries: list[str], cfg: RetrievalConfig) -> SearchResult:
        pool = max(cfg.top_k * 4, 20)
        fused: dict[int, float] = {}
        dense_rank_of: dict[int, int] = {}
        bm25_rank_of: dict[int, int] = {}
        dense_score_of: dict[int, float] = {}
        w_d, w_b = cfg.hybrid_weights.dense, cfg.hybrid_weights.bm25
        for q in queries:
            dense_all = self.dense_scores(q)
            for i, s in enumerate(dense_all):
                dense_score_of[i] = max(dense_score_of.get(i, -1.0), float(s))
            for r, (i, _) in enumerate(self.dense_rank(q, pool)):
                fused[i] = fused.get(i, 0.0) + w_d / (RRF_K + r + 1)
                dense_rank_of[i] = min(dense_rank_of.get(i, 10**6), r + 1)
            for r, (i, _) in enumerate(self.bm25_rank(q, pool)):
                fused[i] = fused.get(i, 0.0) + w_b / (RRF_K + r + 1)
                bm25_rank_of[i] = min(bm25_rank_of.get(i, 10**6), r + 1)
        ordered = sorted(fused, key=lambda i: (-fused[i], i))
        hits: list[RetrievedChunk] = []
        dropped: list[str] = []
        for i in ordered:
            c = self.chunks[i]
            keep = dense_score_of.get(i, 0.0) >= cfg.min_score or bm25_rank_of.get(i, 99) <= 3
            if not keep:
                dropped.append(c.id)
                continue
            hits.append(RetrievedChunk(chunk_id=c.id, doc=c.doc, dense_score=round(dense_score_of.get(i, 0.0), 4),
                                       dense_rank=dense_rank_of.get(i), bm25_rank=bm25_rank_of.get(i),
                                       fused_score=round(fused[i], 6)))
            if len(hits) >= cfg.top_k:
                break
        return SearchResult(hits=hits, dropped=dropped[:20])

    def max_similarity(self, query: str) -> tuple[float, int]:
        s = self.dense_scores(query)
        i = int(np.argmax(s))
        return float(s[i]), i
