"""LLM transport backends. Each returns raw text + token counts; no parsing here."""

from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

import httpx


class ProviderFatalError(RuntimeError):
    """The provider can't serve *any* call right now (quota, bad key, unknown model).

    Deliberately NOT an ``LLMError``: every pipeline stage has an ``except LLMError`` fallback, which is
    right for one bad generation but wrong here. Without this, a build on a bad key "succeeds" at 0%
    (seen in the hosted-container test), and a quota stop is scored as agent failures.
    """


class RateLimitError(ProviderFatalError):
    """The provider kept answering 429 (or asked us to wait longer than we are willing to)."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderConfigError(ProviderFatalError):
    """401/403/404: wrong API key, no access, or a model the provider no longer serves."""


_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+)ms)?$")


def parse_wait(value: str | None) -> float | None:
    """Seconds from a Retry-After header ("7") or Groq's x-ratelimit-reset-* style ("2m59.5s", "450ms")."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    m = _DURATION_RE.match(value)
    if not m or not any(m.groups()):
        return None
    h, mi, sec, ms = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mi * 60 + sec + ms / 1000


def retry_wait(headers: httpx.Headers) -> float | None:
    waits = [parse_wait(headers.get(k)) for k in ("retry-after", "x-ratelimit-reset-tokens",
                                                   "x-ratelimit-reset-requests")]
    waits = [w for w in waits if w is not None]
    return max(waits) if waits else None


@dataclass
class RawCompletion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float


class Backend(Protocol):
    name: str

    def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        json_schema: dict[str, Any] | None,
        temperature: float,
        max_tokens: int,
        meta: dict[str, Any],
    ) -> RawCompletion: ...


class OllamaBackend:
    name = "ollama"
    native_schema = True  # Ollama constrains decoding to the JSON schema

    def __init__(self, host: str, num_ctx: int = 8192, timeout: float = 180.0) -> None:
        import ollama

        self._client = ollama.Client(host=host, timeout=timeout)
        self.num_ctx = num_ctx

    def chat(self, model, messages, *, json_schema, temperature, max_tokens, meta):  # type: ignore[no-untyped-def]
        t0 = time.perf_counter()
        resp = self._client.chat(
            model=model,
            messages=messages,
            # Structured outputs: Ollama constrains decoding to the JSON schema.
            # We still validate + retry because constraint != correctness.
            format=json_schema if json_schema is not None else None,
            options={"temperature": temperature, "num_predict": max_tokens, "num_ctx": self.num_ctx, "seed": 7},
        )
        return RawCompletion(
            text=resp.message.content or "",
            prompt_tokens=int(resp.prompt_eval_count or 0),
            completion_tokens=int(resp.eval_count or 0),
            latency_s=time.perf_counter() - t0,
        )


class OpenAICompatBackend:
    """Any OpenAI-compatible /chat/completions endpoint (Groq, Together, vLLM, ...).

    Hosted free tiers rate-limit aggressively, so 429s (and transient 5xx) are retried with the
    provider's own reset hint, or exponential backoff with jitter when there is none. If the provider
    asks for a longer wait than ``max_wait`` (e.g. a daily token quota) or retries run out, a
    ``RateLimitError`` is raised so callers can show a clear "limit reached" message.
    """

    name = "openai"
    native_schema = False  # json_object mode only guarantees *some* JSON, not our schema

    def __init__(self, base_url: str, api_key: str, timeout: float = 120.0, *, max_retries: int = 5,
                 max_wait: float = 60.0, extra_body: dict[str, Any] | None = None, json_mode: str = "json_object",
                 sleep: Callable[[float], None] = time.sleep, transport: httpx.BaseTransport | None = None) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY (or GROQ_API_KEY) is required for the openai backend")
        if json_mode not in ("json_object", "json_schema"):
            raise ValueError(f"json_mode must be json_object or json_schema, got {json_mode!r}")
        self._http = httpx.Client(base_url=base_url.rstrip("/"), headers={"Authorization": f"Bearer {api_key}"},
                                  timeout=timeout, transport=transport)
        self.max_retries = max_retries
        self.max_wait = max_wait
        self.extra_body = extra_body or {}
        self.json_mode = json_mode
        self.native_schema = json_mode == "json_schema"
        self._sleep = sleep
        self.rate_limit_waits = 0  # observable in tests / logs

    def _response_format(self, json_schema: dict[str, Any]) -> dict[str, Any]:
        if self.json_mode == "json_schema":  # best-effort (non-strict): our Pydantic schemas aren't strict-mode clean
            return {"type": "json_schema", "json_schema": {"name": "response", "schema": json_schema, "strict": False}}
        return {"type": "json_object"}

    def chat(self, model, messages, *, json_schema, temperature, max_tokens, meta):  # type: ignore[no-untyped-def]
        body: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature,
                                "max_tokens": max_tokens, **self.extra_body}
        if json_schema is not None:
            body["response_format"] = self._response_format(json_schema)
        t0 = time.perf_counter()
        attempt = 0
        while True:
            r = self._http.post("/chat/completions", json=body)
            if r.status_code == 400 and json_schema is not None:
                # Groq rejects a generation that isn't valid JSON with 400 json_validate_failed and returns the
                # text; hand it back so LLMClient's validate-and-retry loop deals with it like any bad JSON.
                failed = _failed_generation(r)
                if failed is not None:
                    return RawCompletion(text=failed, prompt_tokens=0, completion_tokens=0,
                                         latency_s=time.perf_counter() - t0)
            if r.status_code != 429 and r.status_code < 500:
                break
            hint = retry_wait(r.headers)
            if attempt >= self.max_retries or (hint is not None and hint > self.max_wait):
                if r.status_code == 429:
                    raise RateLimitError(
                        f"{self.name}:{model} rate limit reached (HTTP 429 after {attempt} retries"
                        + (f"; provider asks to wait {hint:.0f}s" if hint is not None else "") + ")",
                        retry_after=hint)
                break  # persistent 5xx: fall through to raise_for_status
            wait = hint if hint is not None else min(self.max_wait, 2.0 * 2 ** attempt)
            wait = min(self.max_wait, wait + random.uniform(0, 0.5))
            self.rate_limit_waits += 1
            self._sleep(wait)
            attempt += 1
        if r.status_code in (401, 403, 404):
            raise ProviderConfigError(f"{self.name}:{model} rejected the request (HTTP {r.status_code}: "
                                      f"{_error_message(r)}). Check the API key and that the model is still served.")
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage") or {}
        return RawCompletion(
            text=data["choices"][0]["message"].get("content") or "",
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            latency_s=time.perf_counter() - t0,
        )


def _error_message(r: httpx.Response) -> str:
    try:
        return str((r.json().get("error") or {}).get("message") or r.reason_phrase)[:200]
    except (json.JSONDecodeError, AttributeError):
        return r.reason_phrase


def _failed_generation(r: httpx.Response) -> str | None:
    try:
        err = r.json().get("error") or {}
    except (json.JSONDecodeError, AttributeError):
        return None
    if err.get("code") == "json_validate_failed":
        return str(err.get("failed_generation") or "")
    return None


Responder = Callable[[list[dict[str, str]], dict[str, Any]], str]


class FakeBackend:
    """Deterministic offline backend. ``responder(messages, meta) -> text``."""

    name = "fake"
    native_schema = True

    def __init__(self, responder: Responder) -> None:
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def chat(self, model, messages, *, json_schema, temperature, max_tokens, meta):  # type: ignore[no-untyped-def]
        self.calls.append({"model": model, "messages": messages, "meta": meta})
        text = self.responder(messages, meta)
        n_in = sum(len(m["content"].split()) for m in messages)
        return RawCompletion(text=text, prompt_tokens=n_in, completion_tokens=len(text.split()), latency_s=0.0)
