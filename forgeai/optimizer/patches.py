"""Targeted patches, one failure class at a time. Never a full regeneration.

RETRIEVAL_MISS -> top_k / hybrid weights / min_score / chunk size / query rewriting
HALLUCINATION  -> grounding / citation constraints (prompt rule), stricter min_score, shorter answers
WRONG_REFUSAL  -> refusal examples + scope clause (under-refusal) or answer-when-in-context clause (over-refusal)
PROMPT_DEFECT  -> one specific instruction (tool use, citation, completeness) or output-contract tweak
Prompt rules come from the LLM critic (prompts/critic/patch.md) when valid, else from
prompts/critic/fallback_rules.md. Rules that leak eval answers are rejected.
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas import AgentDefinition, CaseResult, EvalCase, Patch, RefusalExample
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


def propose_patch(failure_class: str, failing: list[tuple[EvalCase, CaseResult]], defn: AgentDefinition,
                  history: list[str], llm: LLMClient | None) -> tuple[Patch, AgentDefinition] | None:
    """Return (patch, patched definition) or None if every option for this class has been tried."""
    r = defn.retrieval
    d = defn.model_copy(deep=True)
    ids = [c.id for c, _ in failing]

    if failure_class == "RETRIEVAL_MISS":
        dropped_hits = sum(1 for c, res in failing if res.response.trace and any(
            x.split("#")[0] in c.expected_sources for x in res.response.trace.dropped_below_min_score))
        has_ident = sum(1 for c, _ in failing if _IDENT_RE.search(c.question))
        options = []
        if dropped_hits and r.min_score > 0.15:
            options.append(("retrieval.min_score", f"{dropped_hits} failing case(s) had expected-source chunks "
                            f"dropped by min_score {r.min_score}", {"min_score": round(r.min_score - 0.1, 2)}))
        if has_ident and r.hybrid_weights.bm25 < 0.75:
            options.append(("retrieval.hybrid_weights", f"{has_ident} failing question(s) contain exact identifiers; "
                            "shift fusion weight to BM25", {"hybrid_weights": {
                                "dense": round(max(0.2, r.hybrid_weights.dense - 0.2), 2),
                                "bm25": round(min(0.8, r.hybrid_weights.bm25 + 0.2), 2)}}))
        if r.top_k < 10:
            options.append(("retrieval.top_k", "expected evidence ranked just outside the context window; "
                            f"raise top_k {r.top_k}->{min(10, r.top_k + 3)}", {"top_k": min(10, r.top_k + 3)}))
        if not r.query_rewrite:
            options.append(("retrieval.query_rewrite", "user phrasing does not match document vocabulary; "
                            "enable LLM query rewriting", {"query_rewrite": True}))
        if r.chunk_size > 120:
            new = max(100, int(r.chunk_size * 0.7))
            options.append(("retrieval.chunk_size", f"relevant facts diluted in large chunks; chunk_size "
                            f"{r.chunk_size}->{new}", {"chunk_size": new, "chunk_overlap": max(15, new // 6)}))
        for kind, why, changes in options:
            if _tried(history, kind):
                continue
            d.retrieval = d.retrieval.model_copy(update={k: (type(getattr(r, k))(**v) if isinstance(v, dict) else v)
                                                         for k, v in changes.items()})
            return Patch(target=failure_class, kind=kind, description=why, changes=changes), d
        return None

    if failure_class == "HALLUCINATION":
        if not _tried(history, "prompt.grounding_rule"):
            rule, src = critic_rule(failure_class, "answers contain claims that are not in the retrieved context",
                                    failing, defn, llm, "grounding")
            return Patch(target=failure_class, kind="prompt.grounding_rule", description=f"add grounding rule ({src})",
                         changes={"add_rule": rule}), add_rule(d, rule)
        if not _tried(history, "retrieval.min_score_up") and r.min_score < 0.5:
            d.retrieval.min_score = round(r.min_score + 0.05, 2)
            return Patch(target=failure_class, kind="retrieval.min_score_up",
                         description="drop weakly related chunks that invite unsupported claims",
                         changes={"min_score": d.retrieval.min_score}), d
        if not _tried(history, "contract.max_length") and defn.output_contract.max_length > 90:
            d.output_contract.max_length = 90
            return Patch(target=failure_class, kind="contract.max_length",
                         description="shorter answers leave less room for unsupported elaboration",
                         changes={"max_length": 90}), d
        return None

    if failure_class == "WRONG_REFUSAL":
        under = [(c, res) for c, res in failing if c.expected_refusal]
        over = [(c, res) for c, res in failing if not c.expected_refusal]
        if len(under) >= len(over) and under and not _tried(history, "refusal.examples"):
            existing = {e.question for e in d.refusal_policy.examples}
            new = [RefusalExample(question=c.question, response=defn.output_contract.refusal_template)
                   for c, _ in under if c.question not in existing][:4]
            d.refusal_policy.examples += new
            rule = fallback_rule("scope_refusal")
            d = add_rule(d, rule)
            return Patch(target=failure_class, kind="refusal.examples",
                         description=f"under-refusal on {len(under)} case(s): add {len(new)} refusal example(s) and a "
                                     "scope clause", changes={"add_examples": [e.question for e in new],
                                                              "add_rule": rule}), d
        if over and not _tried(history, "prompt.answer_when_in_context"):
            rule, src = critic_rule(failure_class, "the assistant refused although the retrieved context contained "
                                    "the answer", over, defn, llm, "answer_when_in_context")
            d = add_rule(d, rule)
            changes: dict = {"add_rule": rule}
            if r.min_score > 0.2:
                d.retrieval.min_score = round(r.min_score - 0.05, 2)
                changes["min_score"] = d.retrieval.min_score
            return Patch(target=failure_class, kind="prompt.answer_when_in_context",
                         description=f"over-refusal on {len(over)} case(s) ({src})", changes=changes), d
        if under and not _tried(history, "refusal.topics"):
            rule = fallback_rule("strict_scope")
            return Patch(target=failure_class, kind="refusal.topics", description="tighten scope wording",
                         changes={"add_rule": rule}), add_rule(d, rule)
        return None

    if failure_class == "PROMPT_DEFECT":
        reasons = Counter()
        for c, res in failing:
            if "tool" in res.failure_reason:
                reasons["tool"] += 1
            elif "citation" in res.failure_reason:
                reasons["citation"] += 1
            else:
                reasons["completeness"] += 1
        for sub, _ in reasons.most_common():
            kind = f"prompt.{sub}_rule"
            if _tried(history, kind):
                continue
            key = {"tool": "tool_use", "citation": "citation", "completeness": "completeness"}[sub]
            subset = [(c, res) for c, res in failing if sub in res.failure_reason or sub == "completeness"]
            if sub == "tool":  # deterministic, tool-specific text beats a vague LLM rule here
                rule, src = fallback_rule(key), "fallback (tool rule is deterministic)"
            else:
                rule, src = critic_rule(failure_class, f"right context but {sub} problem in the answer",
                                        subset or failing, defn, llm, key)
            return Patch(target=failure_class, kind=kind, description=f"{sub} defect on {reasons[sub]} case(s) ({src})",
                         changes={"add_rule": rule}), add_rule(d, rule)
        if not _tried(history, "contract.format") and defn.output_contract.format == "plain":
            d.output_contract.format = "bullets"
            return Patch(target=failure_class, kind="contract.format",
                         description="bullet format makes multi-fact answers more complete", changes={"format": "bullets"}), d
        return None
    return None
