"""Intake artifacts: clarifying questions, requirements, groundability."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _clean_list(v: object) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    out: list[str] = []
    seen: set[str] = set()
    for item in v:  # type: ignore[union-attr]
        s = str(item).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


class ClarifyingQuestion(BaseModel):
    question: str
    rationale: str = ""
    information_value: int = Field(default=3, ge=1, le=5)
    answered_by_brief: bool = False
    default_answer: str = ""

    @field_validator("information_value", mode="before")
    @classmethod
    def _clamp(cls, v: object) -> int:
        try:
            return max(1, min(5, int(v)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return 3


class QuestionList(BaseModel):
    questions: list[ClarifyingQuestion] = Field(default_factory=list)


class Clarification(BaseModel):
    question: str
    answer: str
    source: Literal["user", "default"]
    information_value: int = 3


class RequirementsDraft(BaseModel):
    """What the LLM returns; normalised into Requirements deterministically."""

    scope: str
    audience: str = ""
    tone: str = ""
    must_answer_topics: list[str] = Field(default_factory=list)
    must_refuse_topics: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    @field_validator(
        "must_answer_topics", "must_refuse_topics", "required_capabilities", "assumptions", mode="before"
    )
    @classmethod
    def _clean(cls, v: object) -> list[str]:
        return _clean_list(v)


class FlaggedGap(BaseModel):
    topic: str
    reason: str
    max_similarity: float


class Requirements(RequirementsDraft):
    agent_name: str = "assistant"
    canonical_capabilities: list[str] = Field(default_factory=list)
    clarifications: list[Clarification] = Field(default_factory=list)
    flagged_gaps: list[FlaggedGap] = Field(default_factory=list)
    partial_topics: list[str] = Field(default_factory=list)


Verdict = Literal["SUPPORTED", "PARTIAL", "UNSUPPORTED"]


class GroundabilityLLMVerdict(BaseModel):
    verdict: Verdict
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    reason: str = ""

    @field_validator("verdict", mode="before")
    @classmethod
    def _upper(cls, v: object) -> str:
        return str(v).strip().upper()


class GroundabilityItem(BaseModel):
    topic: str
    verdict: Verdict
    llm_verdict: Verdict | None = None
    max_similarity: float
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    reason: str
    decided_by: Literal["llm", "similarity_veto", "fallback", "column_match", "tool_match"]


class GroundabilityReport(BaseModel):
    thresholds: dict[str, float]
    items: list[GroundabilityItem]
