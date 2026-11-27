import json
from pathlib import Path

from forgeai.llm.backends import FakeBackend
from forgeai.llm.client import LLMClient
from forgeai.optimizer.classifier import classify_failure
from forgeai.optimizer.patches import add_rule, current_rules, propose_patch
from forgeai.schemas import (AgentDefinition, AgentResponse, CaseResult, DeterministicChecks, EvalCase, RetrievalTrace,
                             ToolCall)


def _case(**kw) -> EvalCase:
    base = dict(id="ans-01", question="How many sick days?", category="answerable", subtype="single_doc",
                expected_refusal=False, expected_sources=["leave.md"], key_facts=["10 days"])
    base.update(kw)
    return EvalCase(**base)


def _res(case: EvalCase, answer: str = "x", refused: bool = False, tools=None, **checks) -> CaseResult:
    c = dict(refusal_detected=refused, refusal_correct=refused == case.expected_refusal)
    c.update(checks)
    return CaseResult(case_id=case.id, category=case.category, subtype=case.subtype, split="train",
                      question=case.question, passed=False, decided_by="x",
                      response=AgentResponse(answer=answer, refused=refused, tool_calls=tools or [],
                                             trace=RetrievalTrace(queries=["q"], retrieved=[])),
                      checks=DeterministicChecks(**c))


class _RT:  # minimal runtime stand-in: classifier only touches .index for the LLM tiebreak
    index = type("I", (), {"by_id": {}})()


def cls(case, res, llm=None):
    return classify_failure(case, res, _RT(), llm).failure_class


def test_classifier_rules() -> None:
    a = _case()
    # refused, facts not retrieved -> retrieval miss
    assert cls(a, _res(a, refused=True, facts_in_context=0.0, expected_source_retrieved=False)) == "RETRIEVAL_MISS"
    # refused although facts were in context -> wrong refusal (over-refusal)
    assert cls(a, _res(a, refused=True, facts_in_context=1.0)) == "WRONG_REFUSAL"
    # answered an out-of-scope question -> wrong refusal (under-refusal)
    o = _case(id="oos-01", category="out_of_scope", expected_refusal=True, key_facts=[], expected_sources=[])
    assert cls(o, _res(o, refused=False)) == "WRONG_REFUSAL"
    # facts retrieved, answer ungrounded -> hallucination
    assert cls(a, _res(a, facts_in_context=1.0, fact_coverage=0.0, groundedness=0.2)) == "HALLUCINATION"
    # facts not retrieved, answer grounded in what was retrieved -> retrieval miss
    assert cls(a, _res(a, facts_in_context=0.0, fact_coverage=0.0, groundedness=1.0)) == "RETRIEVAL_MISS"
    # right context, grounded, wrong/incomplete answer -> prompt defect
    assert cls(a, _res(a, facts_in_context=1.0, fact_coverage=0.0, groundedness=1.0)) == "PROMPT_DEFECT"
    # required tool not called -> prompt defect
    t = _case(id="edge-01", category="edge", subtype="tool", requires_tools=["calculator"])
    assert cls(t, _res(t, facts_in_context=0.0, groundedness=1.0)) == "PROMPT_DEFECT"


def test_llm_only_used_as_tiebreaker() -> None:
    calls = []

    def responder(messages, meta):
        calls.append(meta["prompt"])
        return json.dumps({"failure_class": "HALLUCINATION", "reason": "made up"})

    llm = LLMClient(FakeBackend(responder), "m")
    a = _case()
    # clear-cut case: no LLM call
    assert cls(a, _res(a, facts_in_context=1.0, fact_coverage=0.0, groundedness=1.0), llm) == "PROMPT_DEFECT"
    assert calls == []
    # borderline groundedness: LLM breaks the tie
    assert cls(a, _res(a, facts_in_context=1.0, fact_coverage=0.0, groundedness=0.7), llm) == "HALLUCINATION"
    assert calls == ["critic/classify"]


def _defn() -> AgentDefinition:
    return AgentDefinition(id="a", name="a", system_prompt="You are X.\n\n### Rules\n- Use only context.")


def test_retrieval_patches_are_targeted_and_escalate() -> None:
    d = _defn()
    a = _case(question="What is the price of AB-1003?")
    failing = [(a, _res(a, refused=True, facts_in_context=0.0))]
    history: list[str] = []
    kinds = []
    for _ in range(4):
        p = propose_patch("RETRIEVAL_MISS", failing, d, history, None)
        assert p is not None
        patch, new = p
        history.append(patch.kind)
        kinds.append(patch.kind)
        assert new.system_prompt == d.system_prompt  # retrieval patches never touch the prompt
    assert kinds[0] == "retrieval.hybrid_weights"  # identifier in question -> BM25 first
    assert len(set(kinds)) == 4


def test_prompt_patch_rejects_leaky_critic_rule() -> None:
    leaky = LLMClient(FakeBackend(lambda m, meta: json.dumps(
        {"rule": "Always say employees get 10 days of sick leave.", "rationale": "r"})), "m")
    a = _case()
    failing = [(a, _res(a, facts_in_context=1.0, fact_coverage=0.0, groundedness=1.0))]
    failing[0][1].failure_reason = "facts were retrieved but missed"
    # mechanical options first: with no passing examples, bullets format is proposed before any prompt rule
    assert propose_patch("PROMPT_DEFECT", failing, _defn(), [], leaky)[0].kind == "contract.format"
    patch, new = propose_patch("PROMPT_DEFECT", failing, _defn(), ["contract.format"], leaky)
    assert "leaks eval answer" in patch.description
    assert "10 days" not in new.system_prompt
    assert len(current_rules(new)) == 2


def _ctx(docs_dir, cases):
    from forgeai.optimizer.patches import PatchContext
    from forgeai.rag import HybridIndex, chunk_corpus, get_embedder, load_corpus
    from forgeai.schemas import RetrievalConfig

    docs, _ = load_corpus(docs_dir)
    return PatchContext(cases=cases, index=HybridIndex(chunk_corpus(docs, RetrievalConfig()), get_embedder()),
                        scope="office staff assistant")


def test_wrong_refusal_adds_fresh_examples_for_under_refusal(docs_dir) -> None:
    from forgeai.llm import build_client

    o = _case(id="oos-01", question="What will the share price be tomorrow?", category="out_of_scope",
              expected_refusal=True, key_facts=[], expected_sources=[])
    d = _defn()
    d.refusal_policy.refuse_topics = ["stock market predictions", "legal advice"]
    patch, new = propose_patch("WRONG_REFUSAL", [(o, _res(o))], d, [], None)
    assert patch.kind == "retrieval.min_score_up" and new.retrieval.min_score > d.retrieval.min_score
    patch, new = propose_patch("WRONG_REFUSAL", [(o, _res(o))], d, ["retrieval.min_score_up"], build_client(),
                               ctx=_ctx(docs_dir, [o]))
    assert patch.kind == "refusal.examples" and new.refusal_policy.examples
    assert all(e.question != o.question for e in new.refusal_policy.examples)  # never the eval question


def test_add_rule_appends_under_rules() -> None:
    d = add_rule(_defn(), "Cite sources.")
    assert d.system_prompt.endswith("- Cite sources.") and current_rules(d) == ["Use only context.", "Cite sources."]


def test_full_pipeline_offline(docs_dir: Path, tmp_path: Path) -> None:
    from forgeai.config import get_settings
    from forgeai.pipeline import BuildConfig, run_build

    brief = ("Assistant for office staff about leave, travel, expenses and conduct, plus spare parts prices. "
             "It must answer:\n- annual leave entitlement\n- expense claim deadlines\n- unit prices of spare parts\n"
             "- employee pension fund contributions\nIt should calculate order totals. Never give legal advice.")
    stages = []
    res = run_build(BuildConfig(brief=brief, docs_dir=docs_dir, unattended=True, max_iters=2, n_evals=20,
                                run_id="test-run", settings=get_settings()),
                    hooks=__import__("forgeai.pipeline", fromlist=["BuildHooks"]).BuildHooks(stage=stages.append))
    d = res.run_dir
    for name in ["requirements.json", "groundability.json", "tool_selection.json", "agent_definition.yaml",
                 "agent_definition.v1.yaml", "evalset.json", "eval_results_baseline.json", "eval_results_final.json",
                 "judge_calibration.json", "iteration_log.json", "report.md", "usage.json", "build_summary.json",
                 "doc_profile.json", "intake_transcript.json"]:
        assert (d / name).exists(), name
    assert stages[0] == "profile" and stages[-1] == "report"
    assert "employee pension fund contributions" in res.flagged_gaps
    assert "weather" not in res.tools
    report = (d / "report.md").read_text()
    assert "Flagged gaps" in report and "held-out" in report
    log = json.loads((d / "iteration_log.json").read_text())
    assert log["stop_reason"]
    for it in log["iterations"]:
        assert it["score_before"] is not None and "kept" in it


def test_report_rerender_is_identical(docs_dir: Path) -> None:
    from forgeai.config import get_settings
    from forgeai.pipeline import BuildConfig, run_build
    from forgeai.report.report import render_from_run

    res = run_build(BuildConfig(brief="Staff assistant. It must answer:\n- sick leave\n- expense claims",
                                docs_dir=docs_dir, max_iters=1, n_evals=20, run_id="rr", settings=get_settings()))
    original = (res.run_dir / "report.md").read_text()
    again = render_from_run(res.run_dir)
    # wall time is rounded in build_summary; everything else must match exactly
    strip = lambda t: "\n".join(x for x in t.splitlines() if "Wall time" not in x)  # noqa: E731
    assert strip(again) == strip(original)


def test_mechanical_patches_preferred(docs_dir) -> None:
    d = _defn()
    d.tools = ["csv_lookup", "calculator"]
    t = _case(id="edge-01", category="edge", subtype="tool", question="Lead time of AB-1003?",
              requires_tools=["csv_lookup"])
    res = _res(t, refused=True, facts_in_context=0.0)
    res.failure_reason = "refused instead of calling required tool(s)"
    patch, new = propose_patch("PROMPT_DEFECT", [(t, res)], d, [], None)
    assert patch.kind == "tool.pre_route" and new.tool_policy.pre_route_lookup
    patch, new = propose_patch("HALLUCINATION", [(_case(), _res(_case()))], d, [], None)
    assert patch.kind == "contract.strip_ungrounded" and new.output_contract.strip_ungrounded
    from forgeai.llm import build_client

    patch, new = propose_patch("PROMPT_DEFECT", [(_case(), _res(_case()))], d, [], build_client(),
                               ctx=_ctx(docs_dir, [_case()]))
    assert patch.kind == "prompt.few_shot" and new.few_shot
    assert all(x.question != _case().question for x in new.few_shot)


def test_wilson_interval() -> None:
    from forgeai.report.report import _ci, wilson

    lo, hi = wilson(19, 23)
    assert 0.62 < lo < 0.65 and 0.93 < hi < 0.95
    assert wilson(10, 10)[1] == 1.0 and wilson(10, 10)[0] < 0.75  # 100% on 10 cases is still uncertain
    assert _ci(0.5, 10).startswith("50.0% [") and _ci(None, 5) == "n/a"
