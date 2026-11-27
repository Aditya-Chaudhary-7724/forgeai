"""Prompt tournament (stretch): 2-3 candidate system prompts compete on the TRAIN split.

Candidates differ only in the persona paragraph (scaffold, rules, retrieval and tools are identical), so
the comparison isolates the prompt. The winner has the highest train pass rate; ties are broken by the
bias-defended pairwise judge (both orders must agree) on answerable cases where the candidates' answers differ.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from forgeai.evals.harness import evaluate
from forgeai.judge.judge import pairwise
from forgeai.llm import LLMClient, LLMError
from forgeai.runner.agent import AgentRuntime
from forgeai.schemas import AgentDefinition, EvalRun, EvalSet

STYLES = {
    "strict": "terse and strictly factual; emphasise quoting exact figures and refusing anything undocumented",
    "helpful": "warm and complete; emphasise answering every part of the question with all relevant conditions",
}


class _PersonaOut(BaseModel):
    persona: str


class TournamentEntry(BaseModel):
    name: str
    persona: str
    train_score: float
    by_category: dict[str, float]


class TournamentReport(BaseModel):
    entries: list[TournamentEntry]
    winner: str
    tie_break: str = ""


def _swap_persona(defn: AgentDefinition, persona: str) -> AgentDefinition:
    head, sep, rest = defn.system_prompt.partition("\n\n### Scope")
    d = defn.model_copy(deep=True)
    d.system_prompt = persona.strip() + sep + rest if sep else persona.strip() + "\n\n" + defn.system_prompt
    return d


def run_tournament(runtime: AgentRuntime, evalset: EvalSet, *, judge_llm: LLMClient | None, llm: LLMClient
                   ) -> tuple[AgentRuntime, TournamentReport, dict[str, EvalRun]]:
    base_persona = runtime.definition.system_prompt.partition("\n\n### Scope")[0]
    candidates = {"generated": runtime.definition}
    for name, style in STYLES.items():
        try:
            p = llm.json("generator/persona_variant", _PersonaOut, max_tokens=300, persona=base_persona,
                         style=style).persona
        except LLMError:
            continue
        if re.match(r"^\s*You\b", p) and 10 <= len(p.split()) <= 160:  # deterministic validation
            candidates[name] = _swap_persona(runtime.definition, p)
    train = [c for c in evalset.cases if c.split == "train"]
    runs: dict[str, EvalRun] = {}
    rts: dict[str, AgentRuntime] = {}
    for name, d in candidates.items():
        rts[name] = runtime if name == "generated" else runtime.with_definition(d)
        runs[name] = evaluate(rts[name], train, judge_llm=judge_llm, label=f"tournament-{name}",
                              evalset_sha=evalset.sha256)
    entries = [TournamentEntry(name=n, persona=candidates[n].system_prompt.partition("\n\n### Scope")[0],
                               train_score=r.scorecard.overall, by_category=r.scorecard.by_category)
               for n, r in runs.items()]
    best = max(e.train_score for e in entries)
    tied = [e.name for e in entries if e.train_score == best]
    winner, note = tied[0], ""
    if len(tied) > 1 and judge_llm is not None:
        wins = {n: 0 for n in tied}
        a, b = tied[0], tied[1]
        by_id = {c.id: c for c in train}
        for ra, rb in zip(runs[a].results, runs[b].results):
            case = by_id[ra.case_id]
            if case.expected_refusal or ra.response.answer == rb.response.answer:
                continue
            w = pairwise(case, ra.response.answer, rb.response.answer, judge_llm)
            if w == "a":
                wins[a] += 1
            elif w == "b":
                wins[b] += 1
        if wins[b] > wins[a]:
            winner = b
        note = f"tie on train score between {tied}; pairwise judge (both orders) wins: {wins}"
    elif len(tied) > 1:
        note = f"tie between {tied}; kept '{winner}'"
    return rts[winner], TournamentReport(entries=entries, winner=winner, tie_break=note), runs
