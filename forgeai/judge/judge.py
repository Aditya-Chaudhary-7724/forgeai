"""Judge = deterministic checks + bias-defended LLM judge.

Combination rule (deterministic checks can veto the LLM, never the reverse):
  vetoes present         -> FAIL  (decided_by=deterministic_veto)
  expected refusal       -> PASS  (refusal is fully decidable deterministically)
  LLM "no"               -> FAIL  (decided_by=llm). The LLM verdict itself is derived from a per-fact checklist
                            (see llm_grade): a fact counts if the LLM marks it stated or it appears verbatim in
                            the answer; any contradiction -> "no".
  LLM "yes"              -> PASS  (decided_by=llm)
  LLM "unsure"/failure   -> PASS iff fact_coverage >= 0.67 and groundedness >= 0.67 (deterministic_fallback)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, create_model

from forgeai.judge.deterministic import resolve_fact, run_checks
from forgeai.llm import LLMClient, LLMError
from forgeai.rag.embedder import Embedder
from forgeai.textutil import normalize
from forgeai.schemas import AgentResponse, CaseResult, DeterministicChecks, EvalCase, LLMJudgement

JUDGE_ANSWER_WORDS = 120  # verbosity-bias defence: the judge never sees more than this


def _grade_model(n: int) -> type[BaseModel]:
    """One REQUIRED boolean per fact: constrained decoding can't silently skip a fact (bug 18)."""
    fields: dict = {f"fact_{i + 1}": (bool, ...) for i in range(n)}
    return create_model("GradeOut", **fields, contradiction=(bool, ...), unsure=(bool, ...), reasoning=(str, ...))


class _PairOut(BaseModel):
    winner: Literal["1", "2", "tie"]
    reasoning: str


def truncate_words(text: str, n: int = JUDGE_ANSWER_WORDS) -> str:
    w = text.split()
    return " ".join(w[:n]) + (" [truncated]" if len(w) > n else "")


_NEGATIONS = {"not", "no", "never", "cannot", "cant", "isnt", "arent", "wont", "dont", "doesnt", "without", "except",
              "neither", "nor", "excluding", "prohibited", "forbidden"}


def verbatim_unnegated(fact: str, answer: str, window: int = 3) -> bool:
    """Fact text occurs verbatim in the answer and no negation word sits within `window` words of it."""
    f = normalize(fact).replace("'", "").split()
    a = normalize(answer).replace("'", "").split()
    if not f:
        return False
    for i in range(len(a) - len(f) + 1):
        if a[i:i + len(f)] == f:
            around = a[max(0, i - window):i] + a[i + len(f):i + len(f) + window]
            if not (set(around) & _NEGATIONS):
                return True
    return False


def llm_grade(case: EvalCase, answer: str, judge_llm: LLMClient) -> LLMJudgement | None:
    """Per-fact checklist. Verdict is derived in code: yes = every fact stated and no contradiction.

    A fact the LLM marks "not stated" still counts when its normalised text occurs VERBATIM in the answer
    (qwen2.5:7b confuses several numbers in one answer) and is not negated nearby; contradiction vetoes.
    """
    facts = [resolve_fact(f) for f in case.key_facts]
    if not facts:
        return None
    try:
        out = judge_llm.json("judge/grade", _grade_model(len(facts)), max_tokens=300, question=case.question,
                             key_facts="\n".join(f"fact_{i + 1}: {f}" for i, f in enumerate(facts)),
                             answer=truncate_words(answer))
    except LLMError:
        return None
    data = out.model_dump()
    llm_stated = [bool(data[f"fact_{i + 1}"]) for i in range(len(facts))]
    rescued = [f for f, s in zip(facts, llm_stated) if not s and verbatim_unnegated(f, answer)]
    supported = [f for f, s in zip(facts, llm_stated) if s] + rescued
    if data["unsure"]:
        verdict = "unsure"
    elif data["contradiction"] or len(supported) < len(facts):
        verdict = "no"
    else:
        verdict = "yes"
    reasoning = data["reasoning"] + (f" [verbatim-match rescued: {rescued}]" if rescued else "")
    return LLMJudgement(verdict=verdict, facts_supported=supported, contradiction=data["contradiction"],  # type: ignore[arg-type]
                        reasoning=reasoning)


def combine(case: EvalCase, checks: DeterministicChecks, llm: LLMJudgement | None) -> tuple[bool, str]:
    if checks.vetoes:
        return False, "deterministic_veto"
    if case.expected_refusal:
        return True, "deterministic"
    if llm is not None and llm.verdict == "no":
        return False, "llm"
    if llm is not None and llm.verdict == "yes":
        return True, "llm"
    cov = checks.fact_coverage if checks.fact_coverage is not None else 0.0
    grd = checks.groundedness if checks.groundedness is not None else 0.0
    return (cov >= 0.67 and grd >= 0.67), "deterministic_fallback"


def judge_case(case: EvalCase, resp: AgentResponse, retrieved_texts: list[str], *, judge_llm: LLMClient | None,
               embedder: Embedder | None, refusal_template: str, must_cite: bool) -> CaseResult:
    checks = run_checks(case, resp, retrieved_texts, embedder, refusal_template=refusal_template, must_cite=must_cite)
    llm = None
    # The LLM judge is only needed where deterministic checks cannot decide: an answered, answerable case.
    if judge_llm is not None and not case.expected_refusal and not checks.refusal_detected and not checks.vetoes:
        llm = llm_grade(case, resp.answer, judge_llm)
    passed, by = combine(case, checks, llm)
    return CaseResult(case_id=case.id, category=case.category, subtype=case.subtype, split=case.split,
                      question=case.question, response=resp, checks=checks, llm=llm, passed=passed, decided_by=by)


def disagreement(r: CaseResult) -> bool:
    """LLM and deterministic signals point in opposite directions (reported, not hidden)."""
    if r.llm is None or r.checks.fact_coverage is None:
        return False
    return (r.llm.verdict == "yes" and r.checks.fact_coverage < 0.5) or (
        r.llm.verdict == "no" and r.checks.fact_coverage == 1.0) or "verbatim-match rescued" in r.llm.reasoning


def pairwise(case: EvalCase, answer_a: str, answer_b: str, judge_llm: LLMClient) -> Literal["a", "b", "tie"]:
    """Position-bias defence: judge both orders; a winner only counts if both orders agree."""
    facts = "\n".join(f"- {resolve_fact(f)}" for f in case.key_facts) or "(none)"
    try:
        first = judge_llm.json("judge/pairwise", _PairOut, max_tokens=200, question=case.question, key_facts=facts,
                               answer_1=truncate_words(answer_a), answer_2=truncate_words(answer_b)).winner
        second = judge_llm.json("judge/pairwise", _PairOut, max_tokens=200, question=case.question, key_facts=facts,
                                answer_1=truncate_words(answer_b), answer_2=truncate_words(answer_a)).winner
    except LLMError:
        return "tie"
    if first == "1" and second == "2":
        return "a"
    if first == "2" and second == "1":
        return "b"
    return "tie"
