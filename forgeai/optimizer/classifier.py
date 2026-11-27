"""Failure classification, primarily deterministic from the retrieval trace.

RETRIEVAL_MISS  - the facts needed were not in the retrieved context
HALLUCINATION   - the answer makes claims that are not in the context
WRONG_REFUSAL   - refused an answerable question (facts were retrieved) or answered an out-of-scope one
PROMPT_DEFECT   - right context, but wrong / incomplete / uncited answer, or a needed tool not called
The LLM (critic/classify) is consulted only when groundedness is borderline.
"""

from __future__ import annotations

from pydantic import BaseModel
from typing import Literal

from forgeai.llm import LLMClient, LLMError
from forgeai.runner.agent import AgentRuntime
from forgeai.schemas import CaseResult, EvalCase

BORDERLINE = (0.5, 0.85)


class _TieOut(BaseModel):
    failure_class: Literal["HALLUCINATION", "PROMPT_DEFECT"]
    reason: str


def classify_failure(case: EvalCase, res: CaseResult, runtime: AgentRuntime,
                     tiebreak_llm: LLMClient | None = None) -> CaseResult:
    c = res.checks
    in_ctx = c.facts_in_context if c.facts_in_context is not None else 0.0
    grd = c.groundedness if c.groundedness is not None else 1.0
    tools_used = {tc.tool for tc in res.response.tool_calls if tc.error is None}
    tool_missing = bool(case.requires_tools) and not (set(case.requires_tools) & tools_used)

    def out(cls: str, why: str) -> CaseResult:
        return res.model_copy(update={"failure_class": cls, "failure_reason": why})

    if case.expected_refusal and not c.refusal_detected:
        return out("WRONG_REFUSAL", "under-refusal: answered a question that must be refused")
    if not case.expected_refusal and c.refusal_detected:
        if tool_missing:
            return out("PROMPT_DEFECT", f"refused instead of calling required tool(s) {case.requires_tools}")
        if in_ctx >= 0.5:
            return out("WRONG_REFUSAL", f"over-refusal: {in_ctx:.0%} of key facts were in the retrieved context")
        return out("RETRIEVAL_MISS", "refused because the key facts were not retrieved"
                   + ("" if c.expected_source_retrieved else " (expected source not retrieved)"))
    if tool_missing:
        return out("PROMPT_DEFECT", f"did not call required tool(s) {case.requires_tools}")
    if in_ctx < 0.5:
        if grd < 0.5:
            return out("HALLUCINATION", f"key facts not retrieved and answer is ungrounded (groundedness {grd:.2f})")
        return out("RETRIEVAL_MISS", "key facts not in retrieved context"
                   + ("" if c.expected_source_retrieved else " (expected source not retrieved)"))
    if grd < BORDERLINE[0]:
        return out("HALLUCINATION", f"facts were retrieved but answer is ungrounded (groundedness {grd:.2f})")
    if "does not cite any expected source" in c.vetoes and (c.fact_coverage or 0) > 0:
        return out("PROMPT_DEFECT", "correct content but missing/incorrect citations")
    if grd < BORDERLINE[1] and tiebreak_llm is not None:
        try:
            ctx = "\n\n".join(runtime.index.by_id[h.chunk_id].text[:800] for h in
                              (res.response.trace.retrieved if res.response.trace else []) if h.chunk_id in runtime.index.by_id)
            t = tiebreak_llm.json("critic/classify", _TieOut, max_tokens=200, question=case.question,
                                  key_facts="; ".join(case.key_facts), context=ctx, answer=res.response.answer)
            return out(t.failure_class, f"LLM tiebreak (groundedness {grd:.2f}): {t.reason}")
        except LLMError:
            pass
    return out("PROMPT_DEFECT", f"facts were retrieved ({in_ctx:.0%}) but the answer missed them "
               f"(coverage {c.fact_coverage or 0:.0%})")
