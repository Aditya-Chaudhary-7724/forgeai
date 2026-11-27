from pathlib import Path

from forgeai.generator.generator import _clean_persona, choose_retrieval, generate_agent
from forgeai.intake.groundability import apply_groundability
from forgeai.intake.interviewer import build_requirements, generate_questions, interview, select_questions
from forgeai.intake.profiler import profile_corpus
from forgeai.llm import build_client
from forgeai.rag import HybridIndex, chunk_corpus, get_embedder
from forgeai.schemas import ClarifyingQuestion, RetrievalConfig

BRIEF = """Build an assistant for staff questions about leave and spare parts. It must answer:
- annual leave entitlement
- sick leave certificates
- unit prices of spare parts
- employee pension fund contributions
It should calculate order totals from the parts catalogue. Never give legal advice."""


def test_profile(docs_dir: Path) -> None:
    prof, docs = profile_corpus(docs_dir, build_client())
    csv = prof.doc("parts.csv")
    md = prof.doc("leave_policy.md")
    assert csv and csv.n_rows == 4 and "unit_price" in csv.numeric_columns and csv.id_column == "part_no"
    assert md and "Sick Leave" in md.headings and md.summary_source == "llm"
    assert prof.kind == "mixed"


def test_question_selection_skips_answered_and_caps_at_five() -> None:
    qs = [ClarifyingQuestion(question=f"Question number {i}?", information_value=(i % 5) + 1) for i in range(8)]
    qs.append(ClarifyingQuestion(question="Who are the users?", information_value=5, answered_by_brief=True))
    qs.append(ClarifyingQuestion(question="Question number 1?", information_value=1))  # duplicate
    kept, log = select_questions(qs, "brief")
    assert len(kept) == 5
    assert all(not q.answered_by_brief for q in kept)
    assert [q.information_value for q in kept] == sorted([q.information_value for q in kept], reverse=True)
    assert any("answered by brief" in line for line in log)


def test_unattended_interview_logs_defaults(docs_dir: Path) -> None:
    llm = build_client()
    prof, _ = profile_corpus(docs_dir, llm)
    qs, _ = generate_questions(BRIEF, prof, llm)
    clar = interview(qs, asker=None)
    assert clar and all(c.source == "default" for c in clar)
    req = build_requirements(BRIEF, prof, clar, llm)
    assert any(a.startswith("Unattended default") for a in req.assumptions)
    assert set(req.canonical_capabilities) >= {"numeric_calculation", "tabular_lookup"}


def test_groundability_flags_unsupported_topic(docs_dir: Path) -> None:
    llm = build_client()
    prof, docs = profile_corpus(docs_dir, llm)
    req = build_requirements(BRIEF, prof, [], llm)
    idx = HybridIndex(chunk_corpus(docs, RetrievalConfig()), get_embedder())
    req2, rep = apply_groundability(req, idx, llm)
    verdicts = {i.topic: i.verdict for i in rep.items}
    assert verdicts["employee pension fund contributions"] == "UNSUPPORTED"
    assert verdicts["annual leave entitlement"] in ("SUPPORTED", "PARTIAL")
    gap_topics = [g.topic for g in req2.flagged_gaps]
    assert "employee pension fund contributions" in gap_topics
    assert "employee pension fund contributions" in req2.must_refuse_topics
    assert "employee pension fund contributions" not in req2.must_answer_topics  # never silently kept


def test_generate_agent_end_to_end(docs_dir: Path) -> None:
    llm = build_client()
    prof, docs = profile_corpus(docs_dir, llm)
    req = build_requirements(BRIEF, prof, [], llm)
    defn, sel, notes = generate_agent(req, prof, docs, llm, agent_id="a1", brief=BRIEF, model="m")
    assert "weather" not in defn.tools  # fake LLM always proposes weather
    assert sorted(defn.tools) == ["calculator", "csv_lookup"]
    assert "weather" not in defn.system_prompt.lower()  # advertised capability stripped from persona
    assert "### Rules" in defn.system_prompt and "legal advice" in " ".join(defn.refusal_policy.refuse_topics)
    assert any("removed persona sentence" in n for n in notes["persona_notes"])


def test_retrieval_params_depend_on_profile(docs_dir: Path) -> None:
    prof, docs = profile_corpus(docs_dir, None)
    cfg, why = choose_retrieval(prof, docs)
    assert 120 <= cfg.chunk_size <= 320 and "corpus kind=mixed" in why
    prof.kind = "tabular"
    cfg_tab, _ = choose_retrieval(prof, docs)
    assert cfg_tab.hybrid_weights.bm25 > cfg_tab.hybrid_weights.dense


def test_clean_persona() -> None:
    txt, notes = _clean_persona("You help staff. You can check the weather forecast.", ["weather"])
    assert txt == "You help staff." and notes


def test_groundability_column_match(docs_dir: Path) -> None:
    from forgeai.intake.groundability import _column_match

    prof, _ = profile_corpus(docs_dir, None)
    assert _column_match("supplier details", prof) == "parts.csv:supplier"
    assert _column_match("general information", prof) is None
    assert _column_match("spare parts prices", prof) == "parts.csv:unit_price"  # id column part_no skipped


def test_groundability_tool_match(docs_dir: Path) -> None:
    from forgeai.intake.groundability import _tool_match

    prof, _ = profile_corpus(docs_dir, None)
    assert _tool_match("order totals for spare parts", ["calculator"], prof) == "calculator"
    assert _tool_match("order totals for spare parts", [], prof) is None
    assert _tool_match("pension contributions", ["calculator"], prof) is None


def test_requested_topic_cannot_be_preemptively_refused() -> None:
    from forgeai.intake.interviewer import merge_requested_topics
    from forgeai.schemas import Requirements

    req = Requirements(scope="hr", must_answer_topics=["annual leave"],
                       must_refuse_topics=["legal advice", "salary bands and bonus percentages"])
    out = merge_requested_topics(req, ["annual leave entitlement", "salary bands and bonus percentages per grade",
                                       "code of conduct"])
    assert "salary bands and bonus percentages" not in out.must_refuse_topics
    assert "legal advice" in out.must_refuse_topics
    assert any("salary" in t for t in out.must_answer_topics) and "code of conduct" in out.must_answer_topics
    assert len([t for t in out.must_answer_topics if "annual leave" in t]) == 1


def test_meta_topics_are_not_topics() -> None:
    from forgeai.intake.interviewer import is_meta_topic

    assert is_meta_topic("document source") and is_meta_topic("catalogue entry")
    assert not is_meta_topic("part number") and not is_meta_topic("stock level")


def test_core_topic_strips_generic_words() -> None:
    from forgeai.intake.groundability import core_topic

    assert core_topic("membership questions") == "membership"
    assert core_topic("general information") == "general information"  # never empty
