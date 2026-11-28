"""Pydantic request/response models for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from forgeai.schemas import AgentResponse, Scorecard


class BuildAccepted(BaseModel):
    build_id: str
    status: Literal["queued"]
    status_url: str


class ServerConfig(BaseModel):
    """Non-secret server settings the UI needs to render limits honestly."""

    llm_backend: str
    model: str
    judge_model: str
    llm_key_configured: bool
    force_fast: bool
    fast_profile: dict[str, Any]
    max_upload_files: int
    max_upload_mb: int
    max_active_builds: int
    max_builds_per_day: int


class BuildStatus(BaseModel):
    build_id: str
    status: Literal["queued", "running", "succeeded", "failed"]
    stage: str | None
    run_id: str | None
    agent_id: str | None
    model: str
    scorecard: dict[str, Any] | None = Field(None, description="baseline/final scorecards once available")
    flagged_gaps: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)
    error: str | None
    created_at: datetime
    updated_at: datetime


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(AgentResponse):
    agent_id: str
    agent_version: int


class EvalRequest(BaseModel):
    split: Literal["train", "test"] | None = None
    case_ids: list[str] | None = Field(None, max_length=200)
    limit: int | None = Field(None, ge=1, le=200)


class EvalCaseSummary(BaseModel):
    case_id: str
    split: str
    category: str
    passed: bool
    failure_class: str | None
    question: str


class EvalCreated(BaseModel):
    eval_id: str
    build_id: str
    agent_version: int
    evalset_sha256: str
    scorecard: Scorecard
    results: list[EvalCaseSummary]
    artifact: str


class ErrorBody(BaseModel):
    detail: str
