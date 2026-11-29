"""Agent generator: requirements + doc profile -> AgentDefinition.

LLM drafts: persona paragraph and tool proposals.
LLM extracts (checked): the weather tool's default location, when weather is granted.
Deterministic: retrieval params (from the doc profile), tool decision,
system prompt assembly, output contract and refusal policy.
"""

from __future__ import annotations

import json
import re
import statistics

from pydantic import BaseModel, Field

from forgeai.llm import LLMClient, LLMError
from forgeai.generator.location import extract_default_location
from forgeai.generator.tool_filter import decide_tools
from forgeai.prompts import load_prompt
from forgeai.rag.chunker import split_sections
from forgeai.rag.loaders import LoadedDoc
from forgeai.schemas import (AgentDefinition, CorpusProfile, HybridWeights, Knowledge, OutputContract, RefusalPolicy,
                             Requirements, RetrievalConfig, ToolConfig, ToolSelection, WeatherToolConfig)
from forgeai.tools.registry import REGISTRY, tool_specs

MAX_PERSONA_WORDS = 160


class ToolProposal(BaseModel):
    name: str
    reason: str = ""


class ToolProposals(BaseModel):
    tools: list[ToolProposal] = Field(default_factory=list)


class PersonaOut(BaseModel):
    name: str
    description: str
    persona: str


def choose_retrieval(profile: CorpusProfile, docs: list[LoadedDoc]) -> tuple[RetrievalConfig, str]:
    """Pick chunking/retrieval params from the corpus shape. Returns (config, rationale)."""
    section_lens = [len(t.split()) for d in docs if d.table is None for _, t in split_sections(d.text)]
    median_section = int(statistics.median(section_lens)) if section_lens else 200
    chunk_size = max(120, min(320, median_section))
    overlap = max(20, chunk_size // 6)
    widths = [len(p.columns) for p in profile.docs if p.doc_type == "csv"]
    words_per_row = max(widths) * 4 if widths else 20
    rows = max(1, min(8, 120 // max(words_per_row, 1)))
    if profile.kind == "tabular":
        weights, top_k = HybridWeights(dense=0.4, bm25=0.6), 6
    elif profile.kind == "mixed":
        weights, top_k = HybridWeights(dense=0.5, bm25=0.5), 6
    else:
        weights, top_k = HybridWeights(dense=0.6, bm25=0.4), 5
    cfg = RetrievalConfig(chunk_size=chunk_size, chunk_overlap=overlap, table_rows_per_chunk=rows, top_k=top_k,
                          hybrid_weights=weights, min_score=0.3)
    why = (f"corpus kind={profile.kind} (tabular share {profile.tabular_fraction:.0%}); median section "
           f"{median_section} words -> chunk_size {chunk_size}, overlap {overlap}; widest table "
           f"{max(widths) if widths else 0} cols -> {rows} rows/chunk; weights dense {weights.dense} / bm25 "
           f"{weights.bm25} (BM25 favoured when exact identifiers matter); top_k {top_k}")
    return cfg, why


def _requirements_text(req: Requirements) -> str:
    return json.dumps(req.model_dump(include={"scope", "audience", "tone", "must_answer_topics",
                                              "must_refuse_topics", "required_capabilities"}), indent=1)


def propose_tools(req: Requirements, profile: CorpusProfile, llm: LLMClient) -> list[str]:
    specs = "\n".join(f"- {s['name']}: {s['description']} (capabilities: {', '.join(s['capability_tags'])})"
                      for s in tool_specs(list(REGISTRY)))
    try:
        out = llm.json("generator/tools", ToolProposals, max_tokens=400, requirements=_requirements_text(req),
                       tools=specs, corpus_profile=profile.brief_text())
        return [t.name.strip() for t in out.tools if t.name.strip()]
    except LLMError:
        return []


_TOOL_WORDS = {"csv_lookup": r"csv|table lookup", "calculator": r"calculat", "weather": r"weather|forecast",
               "current_date": r"today'?s date|current date"}


def _clean_persona(text: str, rejected_tools: list[str]) -> tuple[str, list[str]]:
    """Strip sentences that advertise capabilities the agent will not have."""
    notes = []
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    keep = []
    for s in sents:
        bad = [t for t in rejected_tools if re.search(_TOOL_WORDS[t], s, re.I)]
        if bad:
            notes.append(f"removed persona sentence advertising unavailable tool {bad}: {s!r}")
        else:
            keep.append(s)
    words = " ".join(keep).split()
    if len(words) > MAX_PERSONA_WORDS:
        notes.append(f"persona truncated to {MAX_PERSONA_WORDS} words")
        words = words[:MAX_PERSONA_WORDS]
    return " ".join(words), notes


def draft_persona(req: Requirements, llm: LLMClient, rejected_tools: list[str]) -> tuple[str, str, str, list[str]]:
    notes: list[str] = []
    try:
        out = llm.json("generator/persona", PersonaOut, max_tokens=400, requirements=_requirements_text(req))
        persona, notes = _clean_persona(out.persona, rejected_tools)
        if persona and not re.match(r"^\s*You\b", persona):
            # small models sometimes return a tone fragment instead of a role statement
            lead = load_prompt("generator/fallback_persona").render(
                scope=req.scope, audience=req.audience or "users", tone=req.tone or "professional")[-1]["content"]
            persona = f"{lead} {persona}"
            notes.append("persona did not start with a role statement ('You ...'); template lead prepended")
        name, desc = out.name.strip()[:60], out.description.strip()[:300]
        if len(persona.split()) >= 10:
            return persona, name or req.agent_name, desc or req.scope, notes
        notes.append("LLM persona too short after validation; using template")
    except LLMError as exc:
        notes.append(f"persona LLM failed ({exc}); using template")
    persona = load_prompt("generator/fallback_persona").render(
        scope=req.scope, audience=req.audience or "users", tone=req.tone or "professional")[-1]["content"]
    return persona, req.agent_name.replace("-", " ").title(), req.scope, notes


def select_tools(req: Requirements, profile: CorpusProfile, llm: LLMClient, brief: str) -> ToolSelection:
    """LLM proposes, deterministic filter decides (see tool_filter.py)."""
    return decide_tools(req, brief, profile, propose_tools(req, profile, llm))


def generate_agent(req: Requirements, profile: CorpusProfile, docs: list[LoadedDoc], llm: LLMClient, *,
                   agent_id: str, brief: str, model: str,
                   selection: ToolSelection | None = None) -> tuple[AgentDefinition, ToolSelection, dict]:
    retrieval, retrieval_why = choose_retrieval(profile, docs)
    selection = selection or select_tools(req, profile, llm, brief)
    rejected = [d.tool for d in selection.decisions if not d.accepted]
    persona, name, desc, persona_notes = draft_persona(req, llm, rejected)

    partial = (f"Coverage is partial for: {', '.join(req.partial_topics)}. Answer what the documents state and say "
               f"clearly what they do not cover." if req.partial_topics else "")
    refuse_topics = list(dict.fromkeys(req.must_refuse_topics))
    refuse = f"You must refuse questions about: {', '.join(refuse_topics)}." if refuse_topics else ""
    system_prompt = load_prompt("generator/system_prompt").render(
        persona=persona, scope=req.scope, topics=", ".join(req.must_answer_topics) or "the provided documents",
        partial_note=partial, refuse_note=refuse)[-1]["content"]
    system_prompt = re.sub(r"\n{3,}", "\n\n", system_prompt)

    tone = (req.tone or "").lower()
    fmt = "bullets" if "bullet" in tone else "plain"
    contract = OutputContract(
        format=fmt, must_cite_sources=True, max_length=150,
        refusal_template="I'm sorry, I can't help with that. It is not covered by the documents I have access to.",
    )
    tool_config, location_note = ToolConfig(), ""
    if "weather" in selection.accepted:
        home, location_note = extract_default_location(brief, req, docs, llm)
        tool_config = ToolConfig(weather=WeatherToolConfig(default_location=home))
    defn = AgentDefinition(
        id=agent_id, version=1, name=name, description=desc, model=model, system_prompt=system_prompt,
        retrieval=retrieval, tools=selection.accepted, output_contract=contract,
        refusal_policy=RefusalPolicy(refuse_topics=refuse_topics, refuse_when_not_in_documents=True),
        tool_config=tool_config, knowledge=Knowledge(docs_dir="docs", files=[d.file for d in profile.docs]),
    )
    notes = {"retrieval_rationale": retrieval_why, "persona_notes": persona_notes}
    if location_note:
        notes["location_note"] = location_note
    return defn, selection, notes
