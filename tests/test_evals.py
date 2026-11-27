from pathlib import Path

from forgeai.evals.generator import _Gen, dedup, generate_evalset, verify_hash
from forgeai.evals.harness import evaluate_set
from forgeai.generator.generator import generate_agent
from forgeai.intake.interviewer import build_requirements
from forgeai.intake.profiler import profile_corpus
from forgeai.judge.calibration import calibrate
from forgeai.llm import build_client
from forgeai.runner.agent import AgentRuntime
from forgeai.schemas import EvalCase

BRIEF = """Assistant for office staff about leave, travel, expenses, conduct and spare parts. It must answer:
- annual leave entitlement
- expense claim deadlines
- unit prices of spare parts
- employee pension fund contributions
It should calculate order totals from the parts catalogue. Never give legal advice."""


def _setup(docs_dir: Path):
    llm = build_client()
    prof, docs = profile_corpus(docs_dir, llm)
    req = build_requirements(BRIEF, prof, [], llm)
    req.flagged_gaps = []
    defn, sel, _ = generate_agent(req, prof, docs, llm, agent_id="a", brief=BRIEF, model="fake")
    rt = AgentRuntime(defn, docs_dir, llm=llm)
    return llm, prof, docs, req, rt


def test_generate_evalset_mix_split_and_hash(docs_dir: Path) -> None:
    llm, prof, docs, req, rt = _setup(docs_dir)
    es = generate_evalset(req, prof, docs, rt.index, rt.definition.tools, llm, total=24)
    assert len(es.cases) >= 20
    cats = {c: sum(1 for x in es.cases if x.category == c) for c in ("answerable", "out_of_scope", "edge")}
    assert cats["answerable"] >= 8 and cats["out_of_scope"] >= 4 and cats["edge"] >= 4
    assert len({c.id for c in es.cases}) == len(es.cases)
    test = [c for c in es.cases if c.split == "test"]
    assert 0.15 <= len(test) / len(es.cases) <= 0.4  # ceil per category: slightly above 27% on small sets
    assert {c.category for c in test} == {"answerable", "out_of_scope", "edge"}  # stratified
    assert verify_hash(es)
    es.cases[0].question += " tampered"
    assert not verify_hash(es)
    # tool cases are present with computed expected values since calculator + csv_lookup are attached
    assert any(c.subtype == "tool" and "calculator" in c.requires_tools for c in es.cases)
    # every answerable key fact is present in the chunk it was generated from
    for c in es.cases:
        if c.category == "answerable":
            text = " ".join(rt.index.by_id[i].text for i in c.evidence_chunk_ids)
            from forgeai.textutil import fuzzy_contains
            assert all(fuzzy_contains(f, text, 0.85) for f in c.key_facts)


def test_key_fact_validation_drops_hallucinated_facts(docs_dir: Path) -> None:
    llm, prof, docs, req, rt = _setup(docs_dir)
    g = _Gen(req, prof, docs, rt.index, [], llm)
    ok, bad = g.validate_facts(["10 days of paid sick leave", "45 days of paid sick leave", "unicorn allowance"],
                               "Employees may take up to 10 days of paid sick leave per year.", "How long?")
    assert ok == ["10 days of paid sick leave"] and len(bad) == 2


def test_dedup(docs_dir: Path) -> None:
    *_, rt = _setup(docs_dir)
    mk = lambda q: EvalCase(id="", question=q, category="answerable", subtype="s", expected_refusal=False)  # noqa: E731
    kept, dropped = dedup([mk("How many sick days do I get per year?"), mk("How many sick days do I get per year"),
                           mk("What is the hotel cap per night?")], rt.index)
    assert len(kept) == 2 and len(dropped) == 1


def test_harness_and_calibration(docs_dir: Path) -> None:
    llm, prof, docs, req, rt = _setup(docs_dir)
    es = generate_evalset(req, prof, docs, rt.index, rt.definition.tools, llm, total=20)
    run = evaluate_set(rt, es, judge_llm=llm.with_model("fake-judge"), label="baseline")
    sc = run.scorecard
    assert sc.n == len(es.cases) and set(sc.by_split) == {"train", "test"}
    assert 0.0 < sc.overall < 1.0  # the fake agent is imperfect - a 100% score would be suspicious
    cal = calibrate(rt, es, llm.with_model("fake-judge"))
    assert cal.catch_rate["wrong_refusal"] == 1.0
    assert cal.catch_rate["hallucinated_fact"] == 1.0
    assert cal.known_good_pass_rate is not None and cal.known_good_pass_rate >= 0.5


def test_split_gives_at_least_10_heldout_at_38_cases() -> None:
    from forgeai.evals.generator import assign_ids_and_split

    mk = lambda cat, i: EvalCase(id="", question=f"{cat} question {i}", category=cat, subtype="s",  # noqa: E731
                                 expected_refusal=cat == "out_of_scope")
    cases = [mk("answerable", i) for i in range(19)] + [mk("out_of_scope", i) for i in range(10)] + \
            [mk("edge", i) for i in range(9)]
    out = assign_ids_and_split(cases)
    test = [c for c in out if c.split == "test"]
    assert len(test) >= 10 and len(out) - len(test) >= 25


def test_ambiguous_rephrasing_must_preserve_meaning(docs_dir: Path) -> None:
    import json as _json

    from forgeai.llm.backends import FakeBackend
    from forgeai.llm.client import LLMClient

    llm, prof, docs, req, rt = _setup(docs_dir)
    base = EvalCase(id="", question="How many days of paid sick leave can employees take per year?",
                    category="answerable", subtype="single_doc", expected_refusal=False,
                    expected_sources=["leave_policy.md"], key_facts=["10 days"],
                    evidence_chunk_ids=[next(c.id for c in rt.index.chunks if "sick leave" in c.text.lower())])
    drift = LLMClient(FakeBackend(lambda m, meta: _json.dumps({"question": "Is the office canteen any good?"})), "m")
    g = _Gen(req, prof, docs, rt.index, [], drift)
    assert g.ambiguous(1, [base]) == []
    assert any("meaning drift" in d.reason or "evidence" in d.reason for d in g.dropped)
    keep = LLMClient(FakeBackend(lambda m, meta: _json.dumps(
        {"question": "how many paid sick leave days do employees get per year??"})), "m")
    g2 = _Gen(req, prof, docs, rt.index, [], keep)
    assert len(g2.ambiguous(1, [base])) == 1
