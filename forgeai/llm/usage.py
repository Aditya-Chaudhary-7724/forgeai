"""Token / latency accounting, bucketed by pipeline stage."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from pydantic import BaseModel, Field


class StageUsage(BaseModel):
    calls: int = 0
    cached_calls: int = 0
    failed_calls: int = 0
    json_retries: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0  # live LLM latency in this run
    cached_latency_s: float = 0.0  # original latency of calls served from the disk cache (time saved)


class UsageReport(BaseModel):
    stages: dict[str, StageUsage] = Field(default_factory=dict)
    total: StageUsage = Field(default_factory=StageUsage)


class UsageTracker:
    """Thread-safe accumulator. ``with tracker.stage('evals'):`` scopes calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stages: dict[str, StageUsage] = {}
        self._local = threading.local()

    @property
    def current_stage(self) -> str:
        return getattr(self._local, "stage", "default")

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        prev = getattr(self._local, "stage", "default")
        self._local.stage = name
        try:
            yield
        finally:
            self._local.stage = prev

    def record(
        self,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        latency_s: float = 0.0,
        cached: bool = False,
        failed: bool = False,
        json_retry: bool = False,
    ) -> None:
        with self._lock:
            s = self._stages.setdefault(self.current_stage, StageUsage())
            if json_retry:
                s.json_retries += 1
                return
            s.calls += 1
            s.cached_calls += int(cached)
            if cached:
                s.cached_latency_s += latency_s
                latency_s = 0.0
            s.failed_calls += int(failed)
            s.prompt_tokens += prompt_tokens
            s.completion_tokens += completion_tokens
            s.latency_s += latency_s

    def total_tokens(self) -> int:
        with self._lock:
            return sum(s.prompt_tokens + s.completion_tokens for s in self._stages.values())

    def report(self) -> UsageReport:
        with self._lock:
            total = StageUsage()
            for s in self._stages.values():
                for f in StageUsage.model_fields:
                    setattr(total, f, getattr(total, f) + getattr(s, f))
            total.latency_s = round(total.latency_s, 2)
            total.cached_latency_s = round(total.cached_latency_s, 2)
            stages = {k: v.model_copy() for k, v in self._stages.items()}
            for v in stages.values():
                v.latency_s = round(v.latency_s, 2)
                v.cached_latency_s = round(v.cached_latency_s, 2)
            return UsageReport(stages=stages, total=total)
