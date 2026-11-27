"""LLM transport backends. Each returns raw text + token counts; no parsing here."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

import httpx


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
    """Any OpenAI-compatible /chat/completions endpoint (Groq, Together, vLLM, ...)."""

    name = "openai"

    def __init__(self, base_url: str, api_key: str, timeout: float = 120.0) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for the openai backend")
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )

    def chat(self, model, messages, *, json_schema, temperature, max_tokens, meta):  # type: ignore[no-untyped-def]
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_schema is not None:
            body["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        for attempt in range(3):  # simple 429 backoff for hosted free tiers
            r = self._http.post("/chat/completions", json=body)
            if r.status_code != 429:
                break
            time.sleep(2 * (attempt + 1))
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage") or {}
        return RawCompletion(
            text=data["choices"][0]["message"]["content"] or "",
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            latency_s=time.perf_counter() - t0,
        )


Responder = Callable[[list[dict[str, str]], dict[str, Any]], str]


class FakeBackend:
    """Deterministic offline backend. ``responder(messages, meta) -> text``."""

    name = "fake"

    def __init__(self, responder: Responder) -> None:
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def chat(self, model, messages, *, json_schema, temperature, max_tokens, meta):  # type: ignore[no-untyped-def]
        self.calls.append({"model": model, "messages": messages, "meta": meta})
        text = self.responder(messages, meta)
        n_in = sum(len(m["content"].split()) for m in messages)
        return RawCompletion(text=text, prompt_tokens=n_in, completion_tokens=len(text.split()), latency_s=0.0)
