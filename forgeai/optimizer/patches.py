"""Targeted patches, one failure class at a time. Never a full regeneration.

Mechanical patches (config or deterministic runtime behaviour) come first; prompt text is the last resort.
RETRIEVAL_MISS -> min_score / BM25 weight / top_k / multi-query rewriting / smaller chunks
HALLUCINATION  -> post-hoc ungrounded-sentence stripping, shorter answers, stricter min_score, grounding rule
WRONG_REFUSAL  -> tool pre-router (refused tool questions), higher min_score + FRESH refusal examples written from
                  the refusal topics (under-refusal), fresh doc-grounded few-shot or a clause (over-refusal)
PROMPT_DEFECT  -> tool pre-router, fresh doc-grounded few-shot, bullet format, then a specific rule
Prompt examples are never eval questions or near-paraphrases (cosine >= 0.85): see optimizer/examples.py.
Prompt rules come from the LLM critic (prompts/critic/patch.md) when valid, else from
prompts/critic/fallback_rules.md. Rules that leak eval answers are rejected.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas import (AgentDefinition, CaseResult, EvalCase, FewShotExample, HybridWeights, Patch, RefusalExample,
                             RetrievalConfig)
from forgeai.textutil import fuzzy_contains, token_containment

MAX_RULE_WORDS = 45
_IDENT_RE = re.compile(r"\b[A-Z]{1,6}[-_ ]?\d{2,}\b|\b\d{3,}\b")


class _RuleOut(BaseModel):
    rule: str
    rationale: str


def fallback_rule(key: str) -> str:
    """Deterministic rule texts live in a versioned prompt file, one '- key: text' per line."""
    text = load_prompt("critic/fallback_rules").render()[-1]["content"]
    for line in text.splitlines():
        m = re.match(r"-\s*([a-z_]+):\s*(.+)", line.strip())
        if m and m.group(1) == key:
            return m.group(2).strip()
    raise KeyError(key)


def current_rules(defn: AgentDefinition) -> list[str]:
    part = defn.system_prompt.split("### Rules", 1)
    return [ln[2:].strip() for ln in part[1].splitlines() if ln.startswith("- ")] if len(part) > 1 else []


def add_rule(defn: AgentDefinition, rule: str) -> AgentDefinition:
    d = defn.model_copy(deep=True)
    if "### Rules" not in d.system_prompt:
        d.system_prompt += "\n\n### Rules"
    d.system_prompt = d.system_prompt.rstrip() + f"\n- {rule.strip()}"
    return d


def _leaks(rule: str, cases: list[EvalCase]) -> str | None:
    for c in cases:
        for f in c.key_facts:
            if len(f) >= 3 and fuzzy_contains(f, rule, 0.9):
                return f
    return None


def critic_rule(failure_class: str, diagnosis: str, failing: list[tuple[EvalCase, CaseResult]],
                defn: AgentDefinition, llm: LLMClient | None, fallback_key: str) -> tuple[str, str]:
    """LLM proposes a general rule; deterministic validation; fallback on any problem. Returns (rule, source)."""
    rules = current_rules(defn)
    if llm is not None:
        examples = "\n".join(f"- Q: {c.question}\n  expected: {'; '.join(c.key_facts) or '(refusal)'}\n"
                             f"  answer: {r.response.answer[:300]}" for c, r in failing[:4])
        try:
            out = llm.json("critic/patch", _RuleOut, max_tokens=250, failure_class=failure_class, diagnosis=diagnosis,
                           examples=examples, current_rules="\n".join(f"- {r}" for r in rules) or "(none)")
            rule = " ".join(out.rule.split())
            problem = None
            if not rule or len(rule.split()) > MAX_RULE_WORDS:
                problem = "empty or too long"
            elif (leak := _leaks(rule, [c for c, _ in failing])) is not None:
                problem = f"leaks eval answer {leak!r}"
            elif any(token_containment(rule, r) >= 0.8 for r in rules):
                problem = "duplicates an existing rule"
            if problem is None:
                return rule, "llm_critic"
            return fallback_rule(fallback_key), f"fallback (critic rule rejected: {problem})"
        except LLMError as exc:
            return fallback_rule(fallback_key), f"fallback (critic failed: {exc})"[:200]
    return fallback_rule(fallback_key), "fallback"


def _tried(history: list[str], kind: str) -> bool:
    return kind in history


Failing = list[tuple[EvalCase, CaseResult]]


@dataclass
class PatchContext:
    """What example-writing patches may see: ALL eval cases (only to EXCLUDE look-alikes), the index (documents
    to write fresh examples from), and the scope sentence. No eval question is ever copied into a prompt."""
    cases: list[EvalCase]
    index: Any
    scope: str = ""


def _is_tool_case(c: EvalCase, r: CaseResult) -> bool:
    return bool(c.requires_tools) or "tool" in r.failure_reason or bool(_IDENT_RE.search(c.question))


def _retrieval_options(failing: Failing, r: RetrievalConfig) -> list[tuple[str, str, dict]]:
    dropped_hits = sum(1 for c, res in failing if res.response.trace and any(
        x.split("#")[0] in c.expected_sources for x in res.response.trace.dropped_below_min_score))
    has_ident = sum(1 for c, _ in failing if _IDENT_RE.search(c.question))
    opts: list[tuple[str, str, dict]] = []
    if dropped_hits and r.min_score > 0.15:
        opts.append(("retrieval.min_score", f"{dropped_hits} failing case(s) had expected-source chunks dropped by "
                     f"min_score {r.min_score}", {"min_score": round(r.min_score - 0.1, 2)}))
    if has_ident and r.hybrid_weights.bm25 < 0.75:
        opts.append(("retrieval.hybrid_weights", f"{has_ident} failing question(s) contain exact identifiers; shift "
                     "fusion weight to BM25", {"hybrid_weights": {"dense": round(max(0.2, r.hybrid_weights.dense - 0.2), 2),
                                                                  "bm25": round(min(0.8, r.hybrid_weights.bm25 + 0.2), 2)}}))
    if r.top_k < 10:
        opts.append(("retrieval.top_k", f"expected evidence ranked just outside the context window; top_k {r.top_k}->"
                     f"{min(10, r.top_k + 3)}", {"top_k": min(10, r.top_k + 3)}))
    if not r.query_rewrite:
        opts.append(("retrieval.query_rewrite", "user phrasing does not match document vocabulary; enable LLM "
                     "multi-query rewriting (fused with the original query)", {"query_rewrite": True}))
    if r.chunk_size > 120:
        new = max(100, int(r.chunk_size * 0.7))
        opts.append(("retrieval.chunk_size", f"facts diluted in large chunks; chunk_size {r.chunk_size}->{new}",
                     {"chunk_size": new, "chunk_overlap": max(15, new // 6)}))
    return opts


def _apply_retrieval(d: AgentDefinition, changes: dict) -> AgentDefinition:
    upd = {k: (HybridWeights(**v) if k == "hybrid_weights" else v) for k, v in changes.items()}
    d.retrieval = d.retrieval.model_copy(update=upd)
    return d


def propose_patch(failure_class: str, failing: Failing, defn: AgentDefinition, history: list[str],
                  llm: LLMClient | None, ctx: PatchContext | None = None) -> tuple[Patch, AgentDefinition] | None:
    """One targeted patch for one failure class. Mechanical patches (config / deterministic runtime behaviour)
    are preferred over prompt text, because a 7B model often ignores an extra instruction (docs/ai-usage.md
    bug 21). Returns None when every option for the class has been tried."""
    r = defn.retrieval
    d = defn.model_copy(deep=True)
    oc = defn.output_contract

    def fresh_shots() -> tuple[list[FewShotExample], list[str]]:
        if ctx is None:
            return [], ["no patch context"]
        from forgeai.optimizer.examples import few_shot_examples

        return few_shot_examples(ctx.cases, ctx.index, llm)
    has_csv_tool = "csv_lookup" in defn.tools

    def P(kind: str, desc: str, changes: dict, new: AgentDefinition) -> tuple[Patch, AgentDefinition]:
        return Patch(target=failure_class, kind=kind, description=desc, changes=changes), new

    if failure_class == "RETRIEVAL_MISS":
        for kind, why, changes in _retrieval_options(failing, r):
            if not _tried(history, kind):
                return P(kind, why, changes, _apply_retrieval(d, changes))
        return None

    if failure_class == "HALLUCINATION":
        if not _tried(history, "contract.strip_ungrounded") and not oc.strip_ungrounded:
            d.output_contract.strip_ungrounded = True
            return P("contract.strip_ungrounded", "remove answer sentences that are not supported by the retrieved "
                     "context (deterministic, post-hoc)", {"strip_ungrounded": True}, d)
        if not _tried(history, "contract.max_length") and oc.max_length > 90:
            d.output_contract.max_length = 90
            return P("contract.max_length", "shorter answers leave less room for unsupported elaboration",
                     {"max_length": 90}, d)
        if not _tried(history, "retrieval.min_score_up") and r.min_score < 0.5:
            d.retrieval.min_score = round(r.min_score + 0.05, 2)
            return P("retrieval.min_score_up", "drop weakly related chunks that invite unsupported claims",
                     {"min_score": d.retrieval.min_score}, d)
        if not _tried(history, "prompt.grounding_rule"):
            rule, src = critic_rule(failure_class, "answers contain claims that are not in the retrieved context",
                                    failing, defn, llm, "grounding")
            return P("prompt.grounding_rule", f"add grounding rule ({src})", {"add_rule": rule}, add_rule(d, rule))
        return None

    if failure_class == "WRONG_REFUSAL":
        under = [(c, res) for c, res in failing if c.expected_refusal]
        over = [(c, res) for c, res in failing if not c.expected_refusal]
        tool_over = [(c, res) for c, res in over if _is_tool_case(c, res)]
        if tool_over and has_csv_tool and not defn.tool_policy.pre_route_lookup and not _tried(history, "tool.pre_route"):
            d.tool_policy.pre_route_lookup = True
            return P("tool.pre_route", f"{len(tool_over)} answerable tool question(s) refused; deterministically fetch "
                     "the named CSV row before the LLM step", {"pre_route_lookup": True}, d)
        if len(under) >= len(over) and under:
            if not _tried(history, "retrieval.min_score_up") and r.min_score < 0.5:
                d.retrieval.min_score = round(r.min_score + 0.1, 2)
                return P("retrieval.min_score_up", f"under-refusal on {len(under)} case(s): raise min_score so weakly "
                         "related context is dropped (no context -> deterministic refusal)",
                         {"min_score": d.retrieval.min_score}, d)
            if not _tried(history, "refusal.examples") and ctx is not None:
                from forgeai.optimizer.examples import refusal_examples

                new, _log = refusal_examples(d, ctx.scope, ctx.cases, ctx.index, llm)
                existing = {e.question for e in d.refusal_policy.examples}
                new = [e for e in new if e.question not in existing]
                if new:
                    d.refusal_policy.examples += new
                    rule = fallback_rule("scope_refusal")
                    return P("refusal.examples", f"under-refusal on {len(under)} case(s): add {len(new)} FRESH refusal "
                             "example(s) written from the refusal topics (eval look-alikes excluded) and a scope clause",
                             {"add_examples": [e.question for e in new], "add_rule": rule}, add_rule(d, rule))
        if over:
            if not d.few_shot and not _tried(history, "prompt.few_shot"):
                shots, _log = fresh_shots()
                if shots:
                    d.few_shot = shots
                    return P("prompt.few_shot", f"over-refusal on {len(over)} case(s): show {len(shots)} fresh, "
                             "document-grounded Q/A examples of answering from context",
                             {"few_shot": [x.question for x in shots]}, d)
            if not _tried(history, "prompt.answer_when_in_context"):
                rule, src = critic_rule(failure_class, "the assistant refused although the retrieved context "
                                        "contained the answer", over, defn, llm, "answer_when_in_context")
                return P("prompt.answer_when_in_context", f"over-refusal on {len(over)} case(s) ({src})",
                         {"add_rule": rule}, add_rule(d, rule))
        return None

    if failure_class == "PROMPT_DEFECT":
        tool_cases = [(c, res) for c, res in failing if "tool" in res.failure_reason]
        if tool_cases and has_csv_tool and not defn.tool_policy.pre_route_lookup and not _tried(history, "tool.pre_route"):
            d.tool_policy.pre_route_lookup = True
            return P("tool.pre_route", f"{len(tool_cases)} case(s) did not call the needed tool; deterministically "
                     "fetch the named CSV row first", {"pre_route_lookup": True}, d)
        if not d.few_shot and not _tried(history, "prompt.few_shot"):
            shots, _log = fresh_shots()
            if shots:
                d.few_shot = shots
                return P("prompt.few_shot", f"incomplete/uncited answers on {len(failing)} case(s): show {len(shots)} "
                         "fresh, document-grounded Q/A examples (eval look-alikes excluded)",
                         {"few_shot": [x.question for x in shots]}, d)
        if not _tried(history, "contract.format") and oc.format == "plain":
            d.output_contract.format = "bullets"
            return P("contract.format", "bullet format makes multi-fact answers more complete",
                     {"format": "bullets"}, d)
        reasons = Counter("tool" if "tool" in res.failure_reason else "citation" if "citation" in res.failure_reason
                          else "completeness" for _, res in failing)
        for sub, n in reasons.most_common():
            kind = f"prompt.{sub}_rule"
            if _tried(history, kind):
                continue
            key = {"tool": "tool_use", "citation": "citation", "completeness": "completeness"}[sub]
            if sub == "tool":
                rule, src = fallback_rule(key), "fallback (tool rule is deterministic)"
            else:
                rule, src = critic_rule(failure_class, f"right context but {sub} problem in the answer", failing, defn,
                                        llm, key)
            return P(kind, f"{sub} defect on {n} case(s) ({src})", {"add_rule": rule}, add_rule(d, rule))
        return None
    return None
