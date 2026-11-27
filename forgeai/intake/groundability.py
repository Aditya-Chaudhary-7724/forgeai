"""Groundability guard: can the documents actually support each must-answer topic?

Decision per topic (LLM verdict + deterministic similarity threshold):
  * max dense similarity < low  -> UNSUPPORTED (similarity veto; the LLM is not trusted to say otherwise)
  * otherwise the LLM verdict, downgraded deterministically:
      SUPPORTED with no valid evidence ids  -> PARTIAL
      SUPPORTED but similarity < high       -> PARTIAL
  * LLM failure -> similarity-only fallback
UNSUPPORTED topics are never silently kept: they become flagged_gaps and
explicit refusal topics, and are removed from must_answer_topics.
"""

from __future__ import annotations

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.rag.index import HybridIndex
from forgeai.schemas import (CorpusProfile, FlaggedGap, GroundabilityItem, GroundabilityLLMVerdict, GroundabilityReport,
                             Requirements, RetrievalConfig)
from forgeai.textutil import tokens
from forgeai.tools.registry import REGISTRY

# Calibrated per embedder family (see docs/ai-usage.md A3). The hash embedder is lexical, so lower.
THRESHOLDS: dict[str, tuple[float, float]] = {"hash": (0.12, 0.25), "default": (0.45, 0.6)}
# LLM says UNSUPPORTED but similarity is this high -> conflicting signals -> PARTIAL (never silently SUPPORTED).
# Tuned on the three demo corpora (true gaps 0.55-0.60, false gaps 0.63-0.70); see docs/ai-usage.md A7.
CONFLICT_SIM = {"hash": 0.5, "default": 0.68}
EVIDENCE_K = 5
# words too generic to prove a topic<->column match
GENERIC = {"information", "info", "details", "data", "policy", "policies", "questions", "general", "about", "list",
           "lists", "rules", "values", "items", "item", "number", "numbers", "name", "names", "type", "types"}


class _Thresholds(BaseModel):
    low: float
    high: float


def thresholds_for(index: HybridIndex) -> _Thresholds:
    low, high = THRESHOLDS.get(index.embedder.name, THRESHOLDS["default"])
    return _Thresholds(low=low, high=high)


def _column_match(topic: str, profile: CorpusProfile | None) -> str | None:
    """A topic naming a CSV column (e.g. 'supplier details' vs column 'supplier') is groundable by schema."""
    if profile is None:
        return None
    t = {w for w in tokens(topic.replace("_", " "), drop_stopwords=True) if w not in GENERIC}
    t |= {w.rstrip("s") for w in t}
    for d in profile.docs:
        for col in d.columns:
            if col == d.id_column:  # an id column ("part_no") names the entity, not an answerable attribute
                continue
            ct = {w for w in tokens(col.replace("_", " "), drop_stopwords=True) if w not in GENERIC}
            ct |= {w.rstrip("s") for w in ct}
            if t & ct:
                return f"{d.file}:{col}"
    return None


def _tool_match(topic: str, tools: list[str], profile: CorpusProfile | None) -> str | None:
    """A computational/live topic is groundable when an attached tool provides it (and its inputs exist)."""
    import re

    from forgeai.generator.tool_filter import INTENT_PATTERNS

    for t in tools:
        pat = INTENT_PATTERNS.get(t)
        if not pat or not re.search(pat, topic.lower()):
            continue
        if t == "calculator" and not (profile and any(d.numeric_columns for d in profile.docs)):
            continue  # nothing numeric in the documents to calculate with
        return t
    return None


def _tools_note(tools: list[str]) -> str:
    if not tools:
        return "(none - documents only)"
    return "; ".join(f"{t}: {REGISTRY[t].description}" for t in tools if t in REGISTRY)


def core_topic(topic: str) -> str:
    """'membership questions' -> 'membership': generic words make the LLM look for literal Q&A."""
    words = [w for w in topic.split() if w.lower().strip(",.") not in GENERIC]
    return " ".join(words) or topic


def check_topic(topic: str, index: HybridIndex, llm: LLMClient, th: _Thresholds,
                profile: CorpusProfile | None = None, tools: list[str] | None = None) -> GroundabilityItem:
    cfg = RetrievalConfig(top_k=EVIDENCE_K, min_score=0.0)
    query = core_topic(topic)
    hits = index.search([query], cfg).hits
    max_sim = max((h.dense_score for h in hits), default=0.0)
    ids = [h.chunk_id for h in hits]
    col = _column_match(topic, profile)
    if col and max_sim >= th.low:
        table_ids = [h.chunk_id for h in hits if h.doc == col.split(":")[0]][:2]
        return GroundabilityItem(topic=topic, verdict="SUPPORTED", max_similarity=round(max_sim, 4),
                                 evidence_chunk_ids=table_ids, decided_by="column_match",
                                 reason=f"topic matches table column {col}")
    tool = _tool_match(topic, tools or [], profile)
    if tool:
        return GroundabilityItem(topic=topic, verdict="SUPPORTED", max_similarity=round(max_sim, 4),
                                 evidence_chunk_ids=ids[:2], decided_by="tool_match",
                                 reason=f"answerable with the attached '{tool}' tool over document values")
    if max_sim < th.low:
        return GroundabilityItem(topic=topic, verdict="UNSUPPORTED", max_similarity=round(max_sim, 4),
                                 evidence_chunk_ids=[], decided_by="similarity_veto",
                                 reason=f"best evidence similarity {max_sim:.2f} < {th.low} threshold")
    evidence = "\n\n".join(f"[chunk id: {cid}]\n{index.by_id[cid].text[:1200]}" for cid in ids)
    try:
        v = llm.json("intake/groundability", GroundabilityLLMVerdict, max_tokens=300, topic=query, evidence=evidence,
                     tools=_tools_note(tools or []))
    except LLMError as exc:
        verdict = "SUPPORTED" if max_sim >= th.high else "PARTIAL"
        return GroundabilityItem(topic=topic, verdict=verdict, max_similarity=round(max_sim, 4), evidence_chunk_ids=ids[:2],
                                 decided_by="fallback", reason=f"LLM verdict unavailable ({exc}); similarity only")
    valid = [i for i in v.evidence_chunk_ids if i in ids]
    verdict = v.verdict
    reason = v.reason
    if verdict == "SUPPORTED" and not valid:
        verdict, reason = "PARTIAL", f"{reason} [downgraded: LLM cited no retrieved chunk]"
    elif verdict == "SUPPORTED" and max_sim < th.high:
        verdict, reason = "PARTIAL", f"{reason} [downgraded: similarity {max_sim:.2f} < {th.high}]"
    elif verdict == "UNSUPPORTED" and max_sim >= CONFLICT_SIM.get(index.embedder.name, CONFLICT_SIM["default"]):
        verdict, reason = "PARTIAL", f"{reason} [conflict: LLM says unsupported but similarity {max_sim:.2f} is high]"
    return GroundabilityItem(topic=topic, verdict=verdict, llm_verdict=v.verdict, max_similarity=round(max_sim, 4),
                             evidence_chunk_ids=valid, decided_by="llm", reason=reason)


def apply_groundability(req: Requirements, index: HybridIndex, llm: LLMClient, *, profile: CorpusProfile | None = None,
                        tools: list[str] | None = None) -> tuple[Requirements, GroundabilityReport]:
    th = thresholds_for(index)
    items = [check_topic(t, index, llm, th, profile, tools) for t in req.must_answer_topics]
    req = req.model_copy(deep=True)
    kept: list[str] = []
    for it in items:
        if it.verdict == "UNSUPPORTED":
            req.flagged_gaps.append(FlaggedGap(topic=it.topic, reason=it.reason, max_similarity=it.max_similarity))
            if it.topic.lower() not in {t.lower() for t in req.must_refuse_topics}:
                req.must_refuse_topics.append(it.topic)
        else:
            kept.append(it.topic)
            if it.verdict == "PARTIAL":
                req.partial_topics.append(it.topic)
    req.must_answer_topics = kept
    if req.flagged_gaps:
        req.assumptions.append(
            "Unsupported topics were converted to refusal topics: " + "; ".join(g.topic for g in req.flagged_gaps))
    return req, GroundabilityReport(thresholds={"low": th.low, "high": th.high}, items=items)
