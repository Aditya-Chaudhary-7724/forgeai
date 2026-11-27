from pathlib import Path

from forgeai.rag import HybridIndex, chunk_corpus, get_embedder, load_corpus
from forgeai.runner.agent import AgentRuntime, AnswerOut
from forgeai.schemas import AgentDefinition, RetrievalConfig, RetrievalTrace


def _defn(**kw) -> AgentDefinition:
    return AgentDefinition(id="t", name="t", system_prompt="You are a test assistant.", **kw)


def test_chunking_is_deterministic_and_section_aware(docs_dir: Path) -> None:
    docs, _ = load_corpus(docs_dir)
    cfg = RetrievalConfig(chunk_size=60, chunk_overlap=10, table_rows_per_chunk=2)
    a, b = chunk_corpus(docs, cfg), chunk_corpus(docs, cfg)
    assert [c.id for c in a] == [c.id for c in b]
    assert any(c.section == "Sick Leave" for c in a)
    tables = [c for c in a if c.kind == "table"]
    assert len(tables) == 2 and "AB-1001" in tables[0].text


def test_hybrid_retrieval_finds_identifier(docs_dir: Path) -> None:
    docs, _ = load_corpus(docs_dir)
    cfg = RetrievalConfig(chunk_size=60, chunk_overlap=10, table_rows_per_chunk=1, top_k=3)
    idx = HybridIndex(chunk_corpus(docs, cfg), get_embedder())
    res = idx.search(["price of AB-1003"], cfg)
    assert "AB-1003" in idx.by_id[res.hits[0].chunk_id].text


def test_runner_answers_and_cites(docs_dir: Path) -> None:
    rt = AgentRuntime(_defn(), docs_dir)
    r = rt.answer("How many days of paid sick leave per year?")
    assert not r.refused and "10 days" in r.answer
    assert r.citations and r.citations[0].doc == "leave_policy.md"
    assert r.trace and r.trace.retrieved


def test_runner_refuses_out_of_scope(docs_dir: Path) -> None:
    defn = _defn()
    defn.refusal_policy.refuse_topics = ["stock market investment advice"]
    r = AgentRuntime(defn, docs_dir).answer("Give me stock market investment advice")
    assert r.refused and r.citations == []


def test_runner_tool_loop(docs_dir: Path) -> None:
    rt = AgentRuntime(_defn(tools=["csv_lookup", "calculator"]), docs_dir)
    r = rt.answer("What is the unit price of AB-1002?")
    assert r.tool_calls and r.tool_calls[0].tool == "csv_lookup"
    assert "35.00" in r.answer


def test_postprocess_drops_invented_citations_and_detects_refusal(docs_dir: Path) -> None:
    rt = AgentRuntime(_defn(), docs_dir)
    chunks, _ = rt.retrieve("sick leave")
    trace = RetrievalTrace(queries=["q"], retrieved=[])
    r = rt._postprocess(AnswerOut(answer="10 days.", citations=["made_up.pdf#9", chunks[0].id], refused=False), chunks, [],
                        trace, [])
    assert [c.chunk_id for c in r.citations] == [chunks[0].id]
    r2 = rt._postprocess(AnswerOut(answer="I'm sorry, I cannot help with that.", citations=[], refused=False), chunks, [],
                         trace, [])
    assert r2.refused


def test_definition_yaml_roundtrip(tmp_path: Path) -> None:
    from forgeai.runner.agent import definition_yaml, load_definition, save_definition

    d = _defn(tools=["calculator"])
    d.system_prompt = "You are X.\n\n### Rules\n- rule one  \n- rule two"
    p = tmp_path / "agent.yaml"
    save_definition(d, p)
    assert load_definition(p) == d
    d2 = _defn()
    d2.system_prompt = "a\nb"
    assert "system_prompt: |" in definition_yaml(d2)
