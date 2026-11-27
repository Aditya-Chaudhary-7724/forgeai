"""Leak-free prompt examples for optimizer patches + the leakage check.

Refusal examples and few-shot exemplars are written FRESH (from the requirements' refusal topics and from
document chunks), never copied from eval cases. Every candidate example is compared with every eval case
question (train AND held-out) by embedding cosine; anything >= LEAK_COSINE is dropped. The same check runs on
the final definition and is written to leakage_check.json.
"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel

from forgeai.judge.deterministic import groundedness
from forgeai.llm import LLMClient, LLMError
from forgeai.rag.index import HybridIndex
from forgeai.schemas import AgentDefinition, EvalCase, FewShotExample, RefusalExample

LEAK_COSINE = 0.85


class _RQ(BaseModel):
    topic: str
    question: str


class _RefusalOut(BaseModel):
    questions: list[_RQ]


class _ShotOut(BaseModel):
    question: str
    answer: str


class Leak(BaseModel):
    kind: str  # refusal_example | few_shot
    example: str
    case_id: str
    case_question: str
    cosine: float


class LeakageReport(BaseModel):
    threshold: float
    n_examples: int
    n_cases: int
    max_cosine: float
    leaks: list[Leak]

    @property
    def ok(self) -> bool:
        return not self.leaks


def _sims(texts: list[str], cases: list[EvalCase], index: HybridIndex) -> np.ndarray:
    if not texts or not cases:
        return np.zeros((len(texts), len(cases)))
    a = index.embedder.embed(texts)
    b = index.embedder.embed([c.question for c in cases])
    return a @ b.T


def leakage_check(defn: AgentDefinition, cases: list[EvalCase], index: HybridIndex,
                  threshold: float = LEAK_COSINE) -> LeakageReport:
    items = [("refusal_example", e.question) for e in defn.refusal_policy.examples] + \
            [("few_shot", e.question) for e in defn.few_shot]
    sims = _sims([t for _, t in items], cases, index)
    leaks = []
    for i, (kind, text) in enumerate(items):
        for j, c in enumerate(cases):
            exact = text.strip().lower() == c.question.strip().lower()
            if exact or sims[i, j] >= threshold:
                leaks.append(Leak(kind=kind, example=text, case_id=c.id, case_question=c.question,
                                  cosine=round(float(sims[i, j]), 3)))
    return LeakageReport(threshold=threshold, n_examples=len(items), n_cases=len(cases),
                         max_cosine=round(float(sims.max()), 3) if sims.size else 0.0, leaks=leaks)


def _not_leaky(texts: list[str], cases: list[EvalCase], index: HybridIndex) -> list[bool]:
    sims = _sims(texts, cases, index)
    lows = {c.question.strip().lower() for c in cases}
    return [t.strip().lower() not in lows and (sims.shape[1] == 0 or float(sims[i].max()) < LEAK_COSINE)
            for i, t in enumerate(texts)]


def refusal_examples(defn: AgentDefinition, scope: str, cases: list[EvalCase], index: HybridIndex,
                     llm: LLMClient | None, k: int = 4) -> tuple[list[RefusalExample], list[str]]:
    topics = [t for t in defn.refusal_policy.refuse_topics if t][:6]
    log: list[str] = []
    if not topics:
        return [], ["no refusal topics to write examples for"]
    qs: list[str] = []
    if llm is not None:
        try:
            out = llm.json("critic/refusal_examples", _RefusalOut, max_tokens=500, temperature=0.4, scope=scope,
                           topics="\n".join(f"- {t}" for t in topics))
            qs = [q.question.strip() for q in out.questions if len(q.question.split()) >= 4]
        except LLMError as exc:
            log.append(f"refusal example LLM failed: {exc}"[:200])
    if not qs:
        qs = [f"Could you help me with {t}?" for t in topics]
        log.append("refusal examples from deterministic template")
    keep = _not_leaky(qs, cases, index)
    log += [f"dropped leaky refusal example: {q!r}" for q, ok in zip(qs, keep) if not ok]
    template = defn.output_contract.refusal_template
    return [RefusalExample(question=q, response=template) for q, ok in zip(qs, keep) if ok][:k], log


def few_shot_examples(cases: list[EvalCase], index: HybridIndex, llm: LLMClient | None,
                      k: int = 2) -> tuple[list[FewShotExample], list[str]]:
    """Fresh Q/A from document chunks, preferring chunks that no eval case uses as evidence."""
    log: list[str] = []
    if llm is None:
        return [], ["no LLM for few-shot generation"]
    used = {cid for c in cases for cid in c.evidence_chunk_ids}
    pool = [c for c in index.chunks if c.kind == "prose" and len(c.text.split()) >= 30]
    pool = sorted(pool, key=lambda c: (c.id in used, c.doc, c.id))  # evidence-free chunks first
    shots: list[FewShotExample] = []
    docs_done: set[str] = set()
    for ch in pool:
        if len(shots) >= k:
            break
        if ch.doc in docs_done and len({c.doc for c in pool}) > 1:
            continue
        try:
            out = llm.json("critic/few_shot_example", _ShotOut, max_tokens=250, chunk_id=ch.id, chunk_text=ch.text)
        except LLMError:
            continue
        g, bad = groundedness(out.answer, [ch.text], index.embedder, out.question)
        if g < 1.0 or len(out.answer.split()) > 60:
            log.append(f"dropped ungrounded/long few-shot from {ch.id}")
            continue
        if not _not_leaky([out.question], cases, index)[0]:
            log.append(f"dropped leaky few-shot question: {out.question!r}")
            continue
        shots.append(FewShotExample(question=out.question.strip(), answer=out.answer.strip()))
        docs_done.add(ch.doc)
        if ch.id in used:
            log.append(f"few-shot from {ch.id} which is also eval evidence (no evidence-free chunk left)")
    return shots, log
