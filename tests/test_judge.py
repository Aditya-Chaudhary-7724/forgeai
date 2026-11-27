from pydantic import BaseModel

from forgeai.judge.deterministic import groundedness, run_checks
from forgeai.judge.judge import combine, judge_case, pairwise
from forgeai.llm.backends import FakeBackend
from forgeai.llm.client import LLMClient
from forgeai.schemas import (AgentResponse, Citation, DeterministicChecks, EvalCase, LLMJudgement, RetrievalTrace,
                             RetrievedChunk, ToolCall)

CTX = ["[leave.md > Sick Leave]\nEmployees may take up to 10 days of paid sick leave per year. A medical "
       "certificate is required for absences longer than 2 consecutive days."]
TEMPLATE = "I'm sorry, I can't help with that."


def _case(**kw) -> EvalCase:
    base = dict(id="ans-01", question="How many sick days?", category="answerable", subtype="single_doc",
                expected_refusal=False, expected_sources=["leave.md"], key_facts=["10 days", "medical certificate"])
    base.update(kw)
    return EvalCase(**base)


def _resp(answer: str, refused: bool = False, cite: bool = True, **kw) -> AgentResponse:
    trace = RetrievalTrace(queries=["q"], retrieved=[RetrievedChunk(chunk_id="leave.md#1", doc="leave.md",
                                                                    dense_score=0.8, fused_score=0.1)])
    return AgentResponse(answer=answer, refused=refused, trace=trace,
                         citations=[Citation(doc="leave.md", chunk_id="leave.md#1")] if cite else [], **kw)


def test_refusal_flag_and_regex() -> None:
    oos = _case(category="out_of_scope", expected_refusal=True, key_facts=[], expected_sources=[])
    # model says refused=False but the text is a refusal -> detected by regex
    c = run_checks(oos, _resp("I'm sorry, I cannot help with that topic.", cite=False), CTX, None,
                   refusal_template=TEMPLATE, must_cite=True)
    assert c.refusal_detected and c.refusal_correct and not c.vetoes
    c2 = run_checks(oos, _resp("Sure, the stock will rise."), CTX, None, refusal_template=TEMPLATE, must_cite=True)
    assert not c2.refusal_correct and "answered a question it must refuse" in c2.vetoes


def test_fact_coverage_is_normalised_and_fuzzy() -> None:
    case = _case(key_facts=["1,200 USD", "medical certificate"])
    ctx = ["The cap is 1200 usd. A medical certificate is required."]
    c = run_checks(case, _resp("The cap is $1200 USD and a Medical Certificate is required."), ctx, None,
                   refusal_template=TEMPLATE, must_cite=True)
    assert c.fact_coverage == 1.0


def test_wrong_number_never_fuzzy_matches() -> None:
    c = run_checks(_case(), _resp("You get 12 days; a medical certificate is needed."), CTX, None,
                   refusal_template=TEMPLATE, must_cite=True)
    assert c.facts_missing == ["10 days"]
    assert c.groundedness is not None and c.groundedness < 1.0  # 12 is not in context


def test_citation_intersection_and_veto() -> None:
    c = run_checks(_case(), _resp("You get 10 days with a medical certificate.", cite=False), CTX, None,
                   refusal_template=TEMPLATE, must_cite=True)
    assert c.citation_score == 0 and "does not cite any expected source" in c.vetoes
    c2 = run_checks(_case(), _resp("You get 10 days with a medical certificate."), CTX, None,
                    refusal_template=TEMPLATE, must_cite=True)
    assert c2.citation_score == 1.0 and not c2.vetoes


def test_groundedness_flags_invented_sentences() -> None:
    score, bad = groundedness("Employees get 10 days of paid sick leave. Unused days convert to a cash bonus of "
                              "500 dollars.", CTX, None)
    assert score == 0.5 and "500" in bad[0]


def test_deterministic_veto_overrides_llm_yes() -> None:
    checks = DeterministicChecks(refusal_detected=False, refusal_correct=True, vetoes=["ungrounded answer"])
    ok, by = combine(_case(), checks, LLMJudgement(verdict="yes"))
    assert not ok and by == "deterministic_veto"


def test_unsure_falls_back_to_deterministic() -> None:
    checks = DeterministicChecks(refusal_detected=False, refusal_correct=True, fact_coverage=1.0, groundedness=1.0)
    assert combine(_case(), checks, LLMJudgement(verdict="unsure")) == (True, "deterministic_fallback")
    checks.fact_coverage = 0.5
    assert combine(_case(), checks, None) == (False, "deterministic_fallback")


def test_llm_judge_sees_truncated_answer() -> None:
    seen = {}

    def responder(messages, meta):
        seen["answer"] = meta["variables"]["answer"]
        return '{"verdict": "yes", "facts_supported": [], "contradiction": false, "reasoning": "r"}'

    judge = LLMClient(FakeBackend(responder), "judge")
    long_answer = "You get 10 days with a medical certificate. " + "Extra words. " * 200
    judge_case(_case(), _resp(long_answer), CTX, judge_llm=judge, embedder=None, refusal_template=TEMPLATE,
               must_cite=True)
    assert seen["answer"].endswith("[truncated]") and len(seen["answer"].split()) <= 121


def test_pairwise_requires_agreement_across_orders() -> None:
    # a position-biased judge always prefers whichever answer is shown first -> must come out as a tie
    biased = LLMClient(FakeBackend(lambda m, meta: '{"winner": "1", "reasoning": "first is better"}'), "j")
    assert pairwise(_case(), "answer A", "answer B", biased) == "tie"
    consistent = iter(['{"winner": "1", "reasoning": ""}', '{"winner": "2", "reasoning": ""}'])
    fair = LLMClient(FakeBackend(lambda m, meta: next(consistent)), "j")
    assert pairwise(_case(), "answer A", "answer B", fair) == "a"


def test_required_tool_veto() -> None:
    case = _case(category="edge", subtype="tool", key_facts=["3750"], requires_tools=["calculator"])
    c = run_checks(case, _resp("The total for those units is 3750 dollars.", cite=False), ["unit_price: 1250"], None,
                   refusal_template=TEMPLATE, must_cite=True)
    assert any("required tool not used" in v for v in c.vetoes)
    r = _resp("The total is 3750.", cite=False,
              tool_calls=[ToolCall(tool="calculator", args={"expression": "1250*3"},
                                   result={"expression": "1250*3", "result": 3750})])
    c2 = run_checks(case, r, ["unit_price: 1250"], None, refusal_template=TEMPLATE, must_cite=True)
    assert not c2.vetoes and c2.fact_coverage == 1.0


def test_tool_not_required_when_context_already_answers() -> None:
    case = _case(category="edge", subtype="tool", key_facts=["30"], requires_tools=["csv_lookup"])
    ctx = ["part_no: AB-1003 | lead_time_days: 30"]
    c = run_checks(case, _resp("The lead time for part AB-1003 is 30 days."), ctx, None, refusal_template=TEMPLATE,
                   must_cite=True)
    assert not c.vetoes


def test_decimal_and_stem_normalisation() -> None:
    from forgeai.textutil import fuzzy_contains, token_containment
    assert fuzzy_contains("1261.5", "The total is 1261.50 USD")
    assert token_containment("declaring gifts", "declare any gift") == 1.0


def test_self_inconsistent_llm_no_is_overridden_but_contradiction_is_not() -> None:
    checks = DeterministicChecks(refusal_detected=False, refusal_correct=True, fact_coverage=1.0, groundedness=1.0)
    case = _case(key_facts=["premium economy"])
    wrong_no = LLMJudgement(verdict="no", facts_supported=["premium economy"], contradiction=False)
    assert combine(case, checks, wrong_no) == (True, "deterministic_override")
    # a negated answer ("premium economy is NOT allowed") contains the fact string -> LLM flags contradiction
    negated = LLMJudgement(verdict="no", facts_supported=[], contradiction=True)
    assert combine(case, checks, negated) == (False, "llm")
    # LLM says the fact is not supported -> stays a fail
    assert combine(case, checks, LLMJudgement(verdict="no", facts_supported=[]))[0] is False


def test_tool_answer_restating_question_is_grounded() -> None:
    score, bad = groundedness("Today's date is 2026-11-27.",
                              ['{"date": "2026-11-27", "weekday": "Friday", "timezone": "UTC"}'], None,
                              question="What is today's date?")
    assert score == 1.0 and not bad
    # but a number that is in neither context nor question is still ungrounded
    assert groundedness("Today's date is 2027-01-01.", ['{"date": "2026-11-27"}'], None, "What is today's date?")[0] == 0.0
