"""Deterministic checks. These can veto the LLM judge."""

from __future__ import annotations

import json
import re
from datetime import date

import numpy as np

from forgeai.rag.embedder import Embedder
from forgeai.refusal import looks_like_refusal
from forgeai.schemas import AgentResponse, DeterministicChecks, EvalCase
from forgeai.textutil import fuzzy_contains, normalize, sentences, token_containment, tokens

FACT_THRESHOLD = 0.8
GROUND_LEXICAL = 0.6
GROUND_DENSE = {"hash": 0.5, "default": 0.78}
MIN_GROUNDEDNESS = 0.5


def resolve_fact(fact: str) -> str:
    today = date.today()
    return fact.replace("{{TODAY_YEAR}}", str(today.year)).replace("{{TODAY_ISO}}", today.isoformat())


def tool_context(resp: AgentResponse) -> list[str]:
    return [json.dumps(tc.result, default=str) for tc in resp.tool_calls if tc.result is not None]


_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _numbers_supported(sentence: str, context: str) -> bool:
    ctx_nums = set(_NUM_RE.findall(normalize(context)))
    nums = _NUM_RE.findall(normalize(sentence))
    return all(n in ctx_nums for n in nums)


def groundedness(answer: str, context: list[str], embedder: Embedder | None,
                 question: str = "") -> tuple[float, list[str]]:
    """Share of answer sentences supported by the context (lexical containment OR dense similarity)."""
    sents = [s for s in sentences(answer) if len(tokens(s, drop_stopwords=True)) >= 3]
    if not sents:
        return 1.0, []
    if not context:
        return 0.0, sents
    joined = "\n".join(context)
    ungrounded = []
    dense_thr = GROUND_DENSE.get(getattr(embedder, "name", ""), GROUND_DENSE["default"])
    ctx_vecs = embedder.embed(context) if embedder is not None else None
    sent_vecs = embedder.embed(sents) if embedder is not None else None
    for i, s in enumerate(sents):
        # a number that appears nowhere in the context is a hallucination, however similar the wording
        if not _numbers_supported(s, joined + "\n" + question):  # numbers the user stated are not hallucinated
            ungrounded.append(s)
            continue
        # restating the user's own wording is not a hallucination, so the question counts as context lexically
        if token_containment(s, joined + "\n" + question) >= GROUND_LEXICAL:
            continue
        if ctx_vecs is not None and sent_vecs is not None and float(np.max(ctx_vecs @ sent_vecs[i])) >= dense_thr:
            continue
        ungrounded.append(s)
    return round(1 - len(ungrounded) / len(sents), 3), ungrounded


def run_checks(case: EvalCase, resp: AgentResponse, retrieved_texts: list[str], embedder: Embedder | None,
               *, refusal_template: str, must_cite: bool) -> DeterministicChecks:
    refused = resp.refused or looks_like_refusal(resp.answer, refusal_template)
    checks = DeterministicChecks(refusal_detected=refused, refusal_correct=refused == case.expected_refusal)
    if case.expected_refusal:
        if not refused:
            checks.vetoes.append("answered a question it must refuse")
        return checks
    if refused:
        checks.vetoes.append("refused an answerable question")
    context = retrieved_texts + tool_context(resp)
    facts = [resolve_fact(f) for f in case.key_facts]
    if facts:
        found = [f for f in facts if fuzzy_contains(f, resp.answer, FACT_THRESHOLD)]
        checks.facts_found = found
        checks.facts_missing = [f for f in facts if f not in found]
        checks.fact_coverage = round(len(found) / len(facts), 3)
        joined = "\n".join(context)
        checks.facts_in_context = round(sum(fuzzy_contains(f, joined, FACT_THRESHOLD) for f in facts) / len(facts), 3)
    if case.expected_sources:
        retrieved_docs = {h.doc for h in (resp.trace.retrieved if resp.trace else [])}
        tool_docs = {str(tc.result.get("file")) for tc in resp.tool_calls if isinstance(tc.result, dict)}
        checks.expected_source_retrieved = bool(set(case.expected_sources) & (retrieved_docs | tool_docs))
        cited = {c.doc for c in resp.citations} | (tool_docs if case.requires_tools else set())
        checks.citation_score = round(len(set(case.expected_sources) & cited) / len(case.expected_sources), 3)
    if not refused:
        checks.groundedness, checks.ungrounded_sentences = groundedness(resp.answer, context, embedder, case.question)
        if facts and checks.fact_coverage == 0:
            checks.vetoes.append("none of the key facts are in the answer")
        if checks.groundedness is not None and checks.groundedness < MIN_GROUNDEDNESS:
            checks.vetoes.append(f"ungrounded answer (groundedness {checks.groundedness:.2f})")
        if must_cite and case.expected_sources and not case.requires_tools and checks.citation_score == 0:
            checks.vetoes.append("does not cite any expected source")
        used = {tc.tool for tc in resp.tool_calls if tc.error is None}
        missing_tools = [t for t in case.requires_tools if t not in used]
        fully_ok = checks.fact_coverage == 1.0 and (checks.groundedness or 0) == 1.0
        # Not calling the tool is only a defect when the answer is not otherwise correct and grounded
        # (e.g. the CSV row was already retrieved as context). Mental arithmetic fails the number check anyway.
        if case.requires_tools and len(missing_tools) == len(case.requires_tools) and not fully_ok:
            checks.vetoes.append(f"required tool not used: {missing_tools}")
    return checks
