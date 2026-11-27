"""Eval set, agent responses, judge results, scorecards."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Category = Literal["answerable", "out_of_scope", "edge"]
Split = Literal["train", "test"]
FailureClass = Literal["RETRIEVAL_MISS", "HALLUCINATION", "WRONG_REFUSAL", "PROMPT_DEFECT"]


class EvalCase(BaseModel):
    id: str
    question: str
    category: Category
    subtype: str  # single_doc | multi_doc | ambiguous | tool | refuse_topic | gap | adjacent
    expected_refusal: bool
    expected_sources: list[str] = Field(default_factory=list)  # doc file names
    key_facts: list[str] = Field(default_factory=list)  # atomic, verbatim-ish spans
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    requires_tools: list[str] = Field(default_factory=list)
    split: Split = "train"
    origin: Literal["llm", "template"] = "llm"


class DroppedCase(BaseModel):
    question: str
    category: str
    reason: str


class EvalSet(BaseModel):
    cases: list[EvalCase]
    sha256: str = ""
    frozen_at: str = ""
    dropped: list[DroppedCase] = Field(default_factory=list)
    target_mix: dict[str, float] = Field(default_factory=dict)

    def split(self, name: Split) -> list[EvalCase]:
        return [c for c in self.cases if c.split == name]


# ---------------------------------------------------------------- responses
class Citation(BaseModel):
    doc: str
    chunk_id: str


class ToolCall(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: Any = None
    error: str | None = None


class RetrievedChunk(BaseModel):
    chunk_id: str
    doc: str
    dense_score: float
    dense_rank: int | None = None
    bm25_rank: int | None = None
    fused_score: float


class RetrievalTrace(BaseModel):
    queries: list[str]
    retrieved: list[RetrievedChunk]
    dropped_below_min_score: list[str] = Field(default_factory=list)


class AgentResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    refused: bool = False
    trace: RetrievalTrace | None = None
    notes: list[str] = Field(default_factory=list)  # deterministic post-processing actions
    latency_s: float = 0.0


# ---------------------------------------------------------------- judging
class DeterministicChecks(BaseModel):
    refusal_detected: bool
    refusal_correct: bool
    citation_score: float | None = None  # |cited docs ∩ expected| / |expected|
    fact_coverage: float | None = None
    facts_found: list[str] = Field(default_factory=list)
    facts_missing: list[str] = Field(default_factory=list)
    groundedness: float | None = None
    ungrounded_sentences: list[str] = Field(default_factory=list)
    facts_in_context: float | None = None  # coverage of key facts inside retrieved text
    expected_source_retrieved: bool | None = None
    vetoes: list[str] = Field(default_factory=list)


class LLMJudgement(BaseModel):
    verdict: Literal["yes", "no", "unsure"]
    facts_supported: list[str] = Field(default_factory=list)
    contradiction: bool = False
    reasoning: str = ""


class CaseResult(BaseModel):
    case_id: str
    category: Category
    subtype: str
    split: Split
    question: str
    response: AgentResponse
    checks: DeterministicChecks
    llm: LLMJudgement | None = None
    passed: bool
    decided_by: str
    failure_class: FailureClass | None = None
    failure_reason: str = ""
    error: str | None = None


class Scorecard(BaseModel):
    n: int
    passed: int
    overall: float
    by_category: dict[str, float]
    by_split: dict[str, float]
    by_split_category: dict[str, dict[str, float]] = Field(default_factory=dict)
    mean_fact_coverage: float | None = None
    mean_groundedness: float | None = None
    judge_disagreements: int = 0


class EvalRun(BaseModel):
    label: str
    agent_version: int
    evalset_sha256: str
    results: list[CaseResult]
    scorecard: Scorecard


class CalibrationProbe(BaseModel):
    case_id: str
    kind: Literal["hallucinated_fact", "wrong_refusal", "known_good"]
    expected_pass: bool
    judged_pass: bool
    decided_by: str
    answer: str


class CalibrationReport(BaseModel):
    probes: list[CalibrationProbe]
    catch_rate: dict[str, float]  # per bad kind: fraction judged FAIL
    known_good_pass_rate: float | None
    llm_only_catch_rate: dict[str, float] = Field(default_factory=dict)
