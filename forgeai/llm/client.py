"""The single LLM entry point for ForgeAI.

Responsibilities (and nothing else):
  * render a versioned prompt file into messages
  * call the configured backend (Ollama / OpenAI-compatible / fake)
  * JSON mode + Pydantic validation, retrying with the validation error fed
    back to the model (max 2 retries) because small models emit bad JSON
  * token / latency accounting per pipeline stage
  * an on-disk cache keyed by (backend, model, prompt hash)
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from forgeai.config import Settings, get_settings
from forgeai.llm.backends import (Backend, FakeBackend, OllamaBackend, OpenAICompatBackend, ProviderFatalError,
                                  RawCompletion)
from forgeai.llm.usage import UsageTracker
from forgeai.prompts import load_prompt

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLMJSONError(LLMError):
    """Model failed to produce schema-valid JSON after all retries."""

    def __init__(self, message: str, last_text: str) -> None:
        super().__init__(message)
        self.last_text = last_text


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any:
    """Parse JSON from model output, tolerating code fences and leading chatter."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = _FENCE_RE.search(text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # first balanced {...} block
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    raise json.JSONDecodeError("no JSON object found", text, 0)


class DiskCache:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> RawCompletion | None:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return RawCompletion(**d)
        except (json.JSONDecodeError, TypeError):
            return None

    def put(self, key: str, value: RawCompletion) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(value.__dict__), encoding="utf-8")
        tmp.replace(p)


class LLMClient:
    def __init__(
        self,
        backend: Backend,
        model: str,
        *,
        usage: UsageTracker | None = None,
        cache: DiskCache | None = None,
        max_json_retries: int = 2,
    ) -> None:
        self.backend = backend
        self.model = model
        self.usage = usage or UsageTracker()
        self.cache = cache
        self.max_json_retries = max_json_retries

    def with_model(self, model: str) -> "LLMClient":
        """Same backend/cache/usage, different model (e.g. a separate judge model)."""
        return LLMClient(self.backend, model, usage=self.usage, cache=self.cache,
                         max_json_retries=self.max_json_retries)

    # ------------------------------------------------------------------ core
    def _key(self, messages: list[dict[str, str]], schema: dict | None, temperature: float, max_tokens: int) -> str:
        blob = json.dumps(
            {"b": self.backend.name, "m": self.model, "msgs": messages, "s": schema,
             "t": temperature, "n": max_tokens},
            sort_keys=True,
        )
        return hashlib.sha256(blob.encode()).hexdigest()

    def raw(
        self,
        messages: list[dict[str, str]],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        meta: dict[str, Any] | None = None,
    ) -> RawCompletion:
        key = self._key(messages, json_schema, temperature, max_tokens)
        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                self.usage.record(prompt_tokens=hit.prompt_tokens, completion_tokens=hit.completion_tokens,
                                  latency_s=hit.latency_s, cached=True)
                return hit
        try:
            out = self.backend.chat(self.model, messages, json_schema=json_schema, temperature=temperature,
                                    max_tokens=max_tokens, meta=meta or {})
        except ProviderFatalError:  # propagate as-is: stages fall back on LLMError; quota/bad key must abort
            self.usage.record(failed=True)
            raise
        except Exception as exc:  # network / server errors are surfaced, not swallowed
            self.usage.record(failed=True)
            raise LLMError(f"{self.backend.name}:{self.model} call failed: {exc}") from exc
        self.usage.record(prompt_tokens=out.prompt_tokens, completion_tokens=out.completion_tokens,
                          latency_s=out.latency_s)
        if self.cache is not None:
            self.cache.put(key, out)
        return out

    def json(
        self,
        prompt_name: str,
        schema: type[T],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        **variables: object,
    ) -> T:
        """Render ``prompts/<prompt_name>.md``, call the model in JSON mode, validate."""
        messages = load_prompt(prompt_name).render(**variables)
        return self.json_messages(messages, schema, temperature=temperature, max_tokens=max_tokens,
                                  meta={"prompt": prompt_name, "variables": variables})

    def json_messages(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        meta: dict[str, Any] | None = None,
    ) -> T:
        json_schema = schema.model_json_schema()
        convo = _with_schema_hint(messages, json_schema) if not getattr(self.backend, "native_schema", True) \
            else list(messages)
        last_text = ""
        last_err = ""
        for attempt in range(self.max_json_retries + 1):
            if attempt > 0:
                self.usage.record(json_retry=True)
            out = self.raw(convo, json_schema=json_schema, temperature=temperature, max_tokens=max_tokens,
                           meta={**(meta or {}), "attempt": attempt})
            last_text = out.text
            try:
                data = extract_json(out.text)
                return schema.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_err = _short_error(exc)
                convo = convo + [
                    {"role": "assistant", "content": out.text[:4000]},
                    {"role": "user", "content": (
                        "Your previous reply was not valid. Error:\n" + last_err +
                        "\nReply again with ONLY a JSON object matching this JSON schema "
                        "(no prose, no code fences):\n" + json.dumps(json_schema)[:3000]
                    )},
                ]
        raise LLMJSONError(
            f"{meta.get('prompt') if meta else 'llm'}: invalid JSON after {self.max_json_retries} retries: {last_err}",
            last_text,
        )

    def text(self, prompt_name: str, *, temperature: float = 0.0, max_tokens: int = 1024, **variables: object) -> str:
        messages = load_prompt(prompt_name).render(**variables)
        return self.raw(messages, temperature=temperature, max_tokens=max_tokens,
                        meta={"prompt": prompt_name, "variables": variables}).text


def _with_schema_hint(messages: list[dict[str, str]], json_schema: dict[str, Any]) -> list[dict[str, str]]:
    """For backends that only guarantee *some* JSON: state the schema up front (prompts/llm/json_schema_hint)."""
    hint = load_prompt("llm/json_schema_hint").render(schema=json.dumps(json_schema)[:3000])[-1]["content"]
    out = [dict(m) for m in messages]
    if out and out[0]["role"] == "system":
        out[0]["content"] = out[0]["content"] + "\n\n" + hint
    else:
        out.insert(0, {"role": "system", "content": hint})
    return out


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])
    return str(exc)[:500]


def build_backend(settings: Settings) -> Backend:
    if settings.llm_backend == "ollama":
        return OllamaBackend(settings.ollama_host, num_ctx=settings.num_ctx, timeout=settings.llm_timeout)
    if settings.llm_backend == "openai":
        if not settings.openai_api_key:  # LLMError so the API answers 502 with a clear message, not a bare 500
            raise LLMError("openai backend is not configured: set OPENAI_API_KEY (or GROQ_API_KEY)")
        return OpenAICompatBackend(settings.openai_base_url, settings.openai_api_key, timeout=settings.llm_timeout,
                                   max_retries=settings.rate_limit_retries, max_wait=settings.rate_limit_max_wait,
                                   extra_body=settings.openai_extra_body, json_mode=settings.openai_json_mode)
    if settings.llm_backend == "fake":
        from forgeai.llm.fake import heuristic_responder

        return FakeBackend(heuristic_responder)
    raise ValueError(f"unknown FORGEAI_LLM_BACKEND={settings.llm_backend!r}")


def build_client(settings: Settings | None = None, *, model: str | None = None,
                 usage: UsageTracker | None = None) -> LLMClient:
    settings = settings or get_settings()
    cache = DiskCache(settings.cache_dir / "llm") if settings.llm_cache and settings.llm_backend != "fake" else None
    return LLMClient(build_backend(settings), model or settings.model, usage=usage, cache=cache)
