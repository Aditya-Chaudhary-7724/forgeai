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
    test: float
    overall: float
    by_category: dict[str, float] = Field(default_factory=dict)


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


class IterationLog(BaseModel):
    max_iters: int
    stop_reason: str = ""
    iterations: list[IterationRecord] = Field(default_factory=list)
