"""Patches must actually reach the runner: prompt rules appear in the messages sent to the LLM,
retrieval patches change what is retrieved."""

from pathlib import Path

from forgeai.llm.backends import FakeBackend
from forgeai.llm.client import LLMClient
from forgeai.llm.fake import heuristic_responder
from forgeai.optimizer.patches import add_rule
from forgeai.runner.agent import AgentRuntime
from forgeai.schemas import AgentDefinition


def _rt(docs_dir: Path, defn: AgentDefinition) -> tuple[AgentRuntime, FakeBackend]:
    backend = FakeBackend(heuristic_responder)
    return AgentRuntime(defn, docs_dir, llm=LLMClient(backend, "m")), backend


def _defn() -> AgentDefinition:
    d = AgentDefinition(id="a", name="a", system_prompt="You are X.\n\n### Rules\n- Use only context.")
    d.retrieval.min_score = 0.0
    return d


def test_prompt_patch_reaches_llm_messages(docs_dir: Path) -> None:
    rt, backend = _rt(docs_dir, _defn())
    patched = rt.with_definition(add_rule(rt.definition, "Always mention the policy section name."))
    patched.answer("How many sick days?")
    system = backend.calls[-1]["messages"][0]["content"]
    assert "Always mention the policy section name." in system


def test_retrieval_patch_changes_retrieved_set(docs_dir: Path) -> None:
    rt, _ = _rt(docs_dir, _defn())
    base_ids = [h.chunk_id for h in rt.answer("expense claims").trace.retrieved]
    d = rt.definition.model_copy(deep=True)
    d.retrieval.top_k = 1
    small = rt.with_definition(d).answer("expense claims")
    assert len(small.trace.retrieved) == 1 and len(base_ids) > 1
    d2 = rt.definition.model_copy(deep=True)
    d2.retrieval.chunk_size = 40
    d2.retrieval.chunk_overlap = 30  # step 10 words -> sections longer than 40 words yield more windows
    rechunked = rt.with_definition(d2)
    assert rechunked.index is not rt.index  # re-chunked index, not the cached one
    assert len(rechunked.index.chunks) > len(rt.index.chunks)


def test_pre_router_forces_lookup_for_named_id(docs_dir: Path) -> None:
    d = _defn()
    d.tools = ["csv_lookup", "calculator"]
    rt, backend = _rt(docs_dir, d)
    assert rt._pre_route("What is the lead time for AB-1003?") is None  # policy off by default
    d2 = d.model_copy(deep=True)
    d2.tool_policy.pre_route_lookup = True
    r = rt.with_definition(d2).answer("what's the lead time for ab-1003?")
    first = r.tool_calls[0]
    assert first.tool == "csv_lookup" and first.args["filters"] == {"part_no": "ab-1003"}
    assert first.result["rows"][0]["lead_time_days"] == "30"
    assert any("pre-routed" in n for n in r.notes)
    # the pre-fetched row is visible to the LLM step
    assert "AB-1003" in backend.calls[-1]["messages"][-1]["content"]
    assert rt.with_definition(d2)._pre_route("How many sick days?") is None


def test_strip_ungrounded_removes_invented_sentence(docs_dir: Path) -> None:
    from forgeai.runner.agent import AnswerOut

    d = _defn()
    d.output_contract.strip_ungrounded = True
    rt, _ = _rt(docs_dir, d)
    chunks, trace = rt.retrieve("sick leave days")
    rt._last_question = "How many sick days?"
    out = AnswerOut(answer="Employees may take up to 10 days of paid sick leave per year. "
                           "Unused sick days are paid out at 250 EUR each.", citations=[chunks[0].id], refused=False)
    r = rt._postprocess(out, chunks, [], trace, [])
    assert "250" not in r.answer and "10 days" in r.answer
    assert any("stripped 1 ungrounded" in n for n in r.notes)
