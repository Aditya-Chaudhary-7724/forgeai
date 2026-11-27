"""Critic-optimizer iteration records."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Patch(BaseModel):
    target: str  # failure class being addressed
    kind: str  # e.g. retrieval.top_k, prompt.grounding_clause
    description: str
    changes: dict[str, Any] = Field(default_factory=dict)


class ScoreSnapshot(BaseModel):
    train: float
    test: float | None = None  # None = not evaluated (candidates are scored on train only)
    overall: float
    by_category: dict[str, float] = Field(default_factory=dict)


class CandidateRecord(BaseModel):
    patch: Patch
    train_score: float
    targeted_case_ids: list[str]
    targeted_answers_changed: int
    fixed_case_ids: list[str]
    broke_case_ids: list[str]
    explanation: str
    chosen: bool = False


class IterationRecord(BaseModel):
    iteration: int
    failure_counts: dict[str, int]
    target_class: str | None
    targeted_case_ids: list[str]
    patch: Patch | None
    rationale: str
    diff: str
    score_before: ScoreSnapshot
    score_after: ScoreSnapshot | None
    kept: bool
    decision_reason: str
    candidates: list[CandidateRecord] = Field(default_factory=list)


class IterationLog(BaseModel):
    max_iters: int
    stop_reason: str = ""
    iterations: list[IterationRecord] = Field(default_factory=list)
