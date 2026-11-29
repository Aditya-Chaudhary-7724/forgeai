"""Compare retrieval with sentence-transformers vs fastembed (ONNX) on the committed demo agents.

    python scripts/compare_embedders.py [--k 5] [--chunk-size 60] [--runs runs/fast_profile_7b] [--out f.json]

For every eval question of every demo run, it retrieves with each embedder using the agent's own retrieval
config and reports:
  dense overlap@k   |top-k(ST) ∩ top-k(FE)| / k on dense retrieval alone
  hybrid overlap@k  the same on the agent's real hybrid retrieval (RRF with BM25, min_score filter)
  top-1 agreement   the same first hit
  evidence recall   share of answerable cases whose evidence chunk is retrieved (for each embedder)
  chunk cosine      cos(ST vector, FE vector) of the same chunk (mean / min)
Needs both backends installed (the local venv plus `pip install fastembed`).
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

import numpy as np

from forgeai.config import get_settings
from forgeai.rag.chunker import chunk_corpus
from forgeai.rag.embedder import get_embedder
from forgeai.rag.index import HybridIndex
from forgeai.rag.loaders import load_corpus
from forgeai.runner.agent import load_definition
from forgeai.schemas import EvalSet


def _overlap(a: list[str], b: list[str], k: int) -> float:
    return len(set(a[:k]) & set(b[:k])) / k


def compare_run(run: Path, k: int, chunk_size: int | None = None) -> dict:
    defn = load_definition(run / "agent_definition.yaml")
    upd: dict = {"top_k": k}
    if chunk_size:  # stress test: smaller chunks -> many more near-neighbours to disagree on
        upd |= {"chunk_size": chunk_size, "chunk_overlap": min(defn.retrieval.chunk_overlap, chunk_size // 4),
                "table_rows_per_chunk": 1}
    cfg = defn.retrieval.model_copy(update=upd)
    docs, _ = load_corpus(run / defn.knowledge.docs_dir)
    chunks = chunk_corpus(docs, cfg)
    cases = EvalSet.model_validate_json((run / "evalset.json").read_text()).cases
    base = get_settings()
    idx = {name: HybridIndex(chunks, get_embedder(base.with_overrides(embed_backend=name)))
           for name in ("sentence-transformers", "fastembed")}
    st, fe = idx["sentence-transformers"], idx["fastembed"]
    chunk_cos = np.sum(st.vectors * fe.vectors, axis=1)
    dense, hybrid, top1 = [], [], []
    recall = {name: [] for name in idx}
    for c in cases:
        d = {n: [i.chunks[j].id for j, _ in i.dense_rank(c.question, k)] for n, i in idx.items()}
        h = {n: [x.chunk_id for x in i.search([c.question], cfg).hits] for n, i in idx.items()}
        dense.append(_overlap(d["sentence-transformers"], d["fastembed"], k))
        hybrid.append(_overlap(h["sentence-transformers"], h["fastembed"], k))
        top1.append(h["sentence-transformers"][:1] == h["fastembed"][:1])
        if c.category == "answerable" and c.evidence_chunk_ids:
            for n in idx:
                recall[n].append(any(e in h[n] for e in c.evidence_chunk_ids))
    return {"run": run.name, "chunks": len(chunks), "cases": len(cases), "k": k,
            "dense_overlap": round(statistics.mean(dense), 3), "hybrid_overlap": round(statistics.mean(hybrid), 3),
            "top1_agreement": round(sum(top1) / len(top1), 3),
            "evidence_recall_st": round(sum(recall["sentence-transformers"]) / max(1, len(recall["fastembed"])), 3),
            "evidence_recall_fe": round(sum(recall["fastembed"]) / max(1, len(recall["fastembed"])), 3),
            "answerable_with_evidence": len(recall["fastembed"]),
            "chunk_cosine_mean": round(float(chunk_cos.mean()), 5), "chunk_cosine_min": round(float(chunk_cos.min()), 5)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--runs", type=Path, default=Path("runs/fast_profile_7b"))
    ap.add_argument("--chunk-size", type=int, help="override chunk size (stress test with many small chunks)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    rows = [compare_run(r, args.k, args.chunk_size) for r in sorted(p for p in args.runs.iterdir() if (p / "evalset.json").exists())]
    cols = ["run", "chunks", "cases", "dense_overlap", "hybrid_overlap", "top1_agreement", "evidence_recall_st",
            "evidence_recall_fe", "chunk_cosine_mean", "chunk_cosine_min"]
    print(" | ".join(cols))
    for r in rows:
        print(" | ".join(str(r[c])[:40] for c in cols))
    if args.out:
        args.out.write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
