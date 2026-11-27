"""Prompt examples (refusal examples, few-shot) must never be eval questions or near-paraphrases (cos >= 0.85)."""

import json
from pathlib import Path

from forgeai.llm.backends import FakeBackend
from forgeai.llm.client import LLMClient
from forgeai.optimizer.examples import LEAK_COSINE, few_shot_examples, leakage_check, refusal_examples
from forgeai.rag import HybridIndex, chunk_corpus, get_embedder, load_corpus
from forgeai.schemas import AgentDefinition, EvalCase, FewShotExample, RefusalExample, RetrievalConfig


def _index(docs_dir: Path) -> HybridIndex:
    docs, _ = load_corpus(docs_dir)
    return HybridIndex(chunk_corpus(docs, RetrievalConfig()), get_embedder())


def _cases() -> list[EvalCase]:
    return [
        EvalCase(id="oos-01", question="Can you give me legal advice about my employment contract?",
                 category="out_of_scope", subtype="refuse_topic", expected_refusal=True, split="train"),
        EvalCase(id="ans-01", question="How many days of paid sick leave can employees take per year?",
                 category="answerable", subtype="single_doc", expected_refusal=False, split="test",
                 key_facts=["10 days"]),
    ]


def _echo(reply: dict) -> LLMClient:  # an adversarial "LLM" that returns eval questions verbatim
    return LLMClient(FakeBackend(lambda m, meta: json.dumps(reply)), "m")


def test_leakage_check_flags_exact_and_paraphrase(docs_dir: Path) -> None:
    idx, cases = _index(docs_dir), _cases()
    d = AgentDefinition(id="a", name="a", system_prompt="x")
    assert leakage_check(d, cases, idx).ok
    d.refusal_policy.examples = [RefusalExample(question=cases[0].question, response="no")]  # train case
    d.few_shot = [FewShotExample(question="how many days of paid sick leave can employees take per year",
                                 answer="10 days.")]  # held-out case, near-paraphrase
    rep = leakage_check(d, cases, idx)
    assert not rep.ok and {x.case_id for x in rep.leaks} == {"oos-01", "ans-01"}
    assert rep.threshold == LEAK_COSINE == 0.85


def test_generated_refusal_examples_drop_eval_lookalikes(docs_dir: Path) -> None:
    idx, cases = _index(docs_dir), _cases()
    d = AgentDefinition(id="a", name="a", system_prompt="x")
    d.refusal_policy.refuse_topics = ["legal advice", "stock tips"]
    llm = _echo({"questions": [{"topic": "legal advice", "question": cases[0].question},
                               {"topic": "stock tips", "question": "Which shares should I buy for my pension?"}]})
    ex, log = refusal_examples(d, "hr", cases, idx, llm)
    assert [e.question for e in ex] == ["Which shares should I buy for my pension?"]
    assert any("dropped leaky" in x for x in log)


def test_generated_few_shot_drops_eval_lookalikes(docs_dir: Path) -> None:
    idx, cases = _index(docs_dir), _cases()
    leaky = _echo({"question": cases[1].question, "answer": "Employees may take up to 10 days of paid sick leave per year."})
    shots, log = few_shot_examples(cases, idx, leaky)
    assert shots == [] and any("leaky" in x for x in log)


def test_pipeline_final_definition_passes_leakage_check(docs_dir: Path) -> None:
    from forgeai.config import get_settings
    from forgeai.pipeline import BuildConfig, run_build

    res = run_build(BuildConfig(brief="Staff assistant. It must answer:\n- sick leave\n- expense claims\n"
                                      "Never give legal advice.", docs_dir=docs_dir, max_iters=3, patience=3,
                                n_evals=20, run_id="leak", settings=get_settings()))
    rep = json.loads((res.run_dir / "leakage_check.json").read_text())
    assert rep["ok"] and rep["leaks"] == []
    assert "Prompt-example leakage check" in (res.run_dir / "report.md").read_text()
