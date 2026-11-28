"""Hosted-demo behaviour: Groq-style 429 handling, schema hint, quota guards, forced fast profile, seeded agents."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from forgeai.api.app import create_app
from forgeai.config import FAST_PROFILE, get_settings
from forgeai.llm.backends import OpenAICompatBackend, RateLimitError, parse_wait
from forgeai.llm.client import LLMClient, LLMError
from forgeai.schemas import EvalCase

AUTH = {"Authorization": "Bearer test-key"}
REPO = Path(__file__).resolve().parent.parent
DEMO_RUN = next((REPO / "runs" / "fast_profile_7b").glob("*hr-policy*"))
OK = {"choices": [{"message": {"content": '{"answer": "hi"}'}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}


def _backend(responses: list[httpx.Response], sleeps: list[float], **kw) -> tuple[OpenAICompatBackend, list]:
    seen: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return responses.pop(0) if len(responses) > 1 else responses[0]

    b = OpenAICompatBackend("https://llm.test/v1", "k", transport=httpx.MockTransport(handle), sleep=sleeps.append,
                            **kw)
    return b, seen


def _chat(b: OpenAICompatBackend) -> str:
    return b.chat("m", [{"role": "user", "content": "q"}], json_schema={"type": "object"}, temperature=0,
                  max_tokens=10, meta={}).text


@pytest.mark.parametrize("value,expected", [("7", 7.0), ("1.5", 1.5), ("2m59.5s", 179.5), ("450ms", 0.45),
                                            ("1h", 3600.0), ("", None), ("soon", None)])
def test_parse_wait(value, expected) -> None:
    assert parse_wait(value) == expected


def test_429_is_retried_with_provider_hint() -> None:
    sleeps: list[float] = []
    b, seen = _backend([httpx.Response(429, headers={"retry-after": "3"}), httpx.Response(200, json=OK)], sleeps,
                       extra_body={"reasoning_effort": "low"})
    assert _chat(b) == '{"answer": "hi"}'
    assert len(sleeps) == 1 and 3 <= sleeps[0] <= 3.5
    assert seen[0]["reasoning_effort"] == "low" and seen[0]["response_format"] == {"type": "json_object"}


def test_long_quota_wait_fails_fast_with_rate_limit_error() -> None:
    sleeps: list[float] = []
    b, _ = _backend([httpx.Response(429, headers={"x-ratelimit-reset-tokens": "14m2s"})], sleeps, max_wait=60)
    with pytest.raises(RateLimitError) as ei:
        _chat(b)
    assert sleeps == [] and ei.value.retry_after == 842


def test_persistent_429_gives_up_after_retries() -> None:
    sleeps: list[float] = []
    b, seen = _backend([httpx.Response(429)], sleeps, max_retries=3)
    with pytest.raises(RateLimitError):
        _chat(b)
    assert len(seen) == 4 and len(sleeps) == 3 and sleeps[0] < sleeps[-1]  # exponential backoff


def test_groq_json_validate_failed_goes_back_to_the_retry_loop() -> None:
    err = {"error": {"code": "json_validate_failed", "failed_generation": "not json"}}
    b, _ = _backend([httpx.Response(400, json=err)], [])
    assert _chat(b) == "not json"


def test_rate_limit_is_not_an_llm_error_so_stage_fallbacks_cannot_swallow_it() -> None:
    """Every stage has `except LLMError: fallback`; a quota stop must abort the build instead."""
    b, _ = _backend([httpx.Response(429, headers={"retry-after": "3600"})], [])
    llm = LLMClient(b, "m")
    with pytest.raises(RateLimitError):
        try:
            llm.json_messages([{"role": "user", "content": "q"}], EvalCase)
        except LLMError:  # what the pipeline stages catch
            pytest.fail("RateLimitError was caught as an LLMError")
    assert llm.usage.report().total.failed_calls == 1


def test_schema_hint_is_sent_when_backend_cannot_enforce_schema() -> None:
    b, seen = _backend([httpx.Response(200, json=OK)], [])
    from pydantic import BaseModel

    class Out(BaseModel):
        answer: str

    LLMClient(b, "m").json_messages([{"role": "system", "content": "S"}, {"role": "user", "content": "U"}], Out)
    system = seen[0]["messages"][0]["content"]
    assert system.startswith("S") and '"answer"' in system and "JSON schema" in system


def test_harness_does_not_turn_rate_limits_into_failed_cases(monkeypatch) -> None:
    from forgeai.evals import harness

    class RT:
        def answer(self, q):  # type: ignore[no-untyped-def]
            raise RateLimitError("429")

        class definition:  # noqa: N801
            class output_contract:  # noqa: N801
                refusal_template = "x"
                must_cite_sources = False

    case = EvalCase.model_construct(id="c1", question="q", category="answerable", subtype=None, split="train")
    with pytest.raises(RateLimitError):
        harness.evaluate(RT(), [case], judge_llm=None, label="t", evalset_sha="x")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- API guards


@pytest.fixture
async def hosted(monkeypatch):
    monkeypatch.setenv("FORGEAI_FORCE_FAST", "1")
    monkeypatch.setenv("FORGEAI_MAX_ACTIVE_BUILDS", "1")
    monkeypatch.setenv("FORGEAI_MAX_UPLOAD_FILES", "2")
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield app, c


def _files(docs_dir: Path, n: int | None = None) -> list:
    return [("files", (p.name, p.read_bytes(), "text/plain")) for p in sorted(docs_dir.iterdir())[:n]]


async def test_config_exposes_limits_but_no_secrets(hosted, monkeypatch) -> None:
    _, c = hosted
    body = (await c.get("/config", headers=AUTH)).json()
    assert body["force_fast"] is True and body["max_upload_files"] == 2
    assert body["fast_profile"] == {"n_evals": FAST_PROFILE["n_evals"], "max_iters": FAST_PROFILE["max_iters"]}
    assert "test-key" not in json.dumps(body)
    assert (await c.get("/config")).status_code == 401


async def test_forced_fast_profile_and_active_build_cap(hosted, docs_dir: Path) -> None:
    app, c = hosted
    r = await c.post("/builds", headers=AUTH, data={"brief": "Answer staff questions about leave.", "n_evals": 60,
                                                    "max_iters": 5, "model": "something-big"},
                     files=_files(docs_dir, 2))
    assert r.status_code == 202
    bid = r.json()["build_id"]
    opts = app.state.forge.repo.get_build(bid).options
    assert opts == {"max_iters": FAST_PROFILE["max_iters"], "n_evals": FAST_PROFILE["n_evals"], "model": None}
    app.state.forge.repo.create_build("busy", brief="b", docs_dir="d", model="m", options={})  # status=queued
    r2 = await c.post("/builds", headers=AUTH, data={"brief": "another"}, files=_files(docs_dir, 1))
    assert r2.status_code == 429 and "already running" in r2.json()["detail"]
    app.state.forge.repo.update_build("busy", status="failed")
    for _ in range(600):  # let the background build finish before tmp_path is removed
        if app.state.forge.repo.get_build(bid).status in ("succeeded", "failed"):
            break
        await asyncio.sleep(0.1)


async def test_upload_file_count_limit(hosted, docs_dir: Path) -> None:
    _, c = hosted
    r = await c.post("/builds", headers=AUTH, data={"brief": "b"}, files=_files(docs_dir) * 2)
    assert r.status_code == 400 and "too many files" in r.json()["detail"]


async def test_daily_build_cap(monkeypatch, docs_dir: Path) -> None:
    monkeypatch.setenv("FORGEAI_MAX_BUILDS_PER_DAY", "1")
    app = create_app(get_settings())
    app.state.forge.repo.create_build("x1", brief="b", docs_dir="d", model="m", options={})
    app.state.forge.repo.update_build("x1", status="failed")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/builds", headers=AUTH, data={"brief": "b"}, files=_files(docs_dir, 1))
    assert r.status_code == 429 and "daily build limit" in r.json()["detail"]


async def test_seeded_demo_agent_chats_and_maps_rate_limits_to_429(monkeypatch) -> None:
    from forgeai.api.seed import register_run
    from forgeai.runner import AgentRuntime

    app = create_app(get_settings())
    st = app.state.forge
    dest = register_run(st.repo, "demo-hr", DEMO_RUN, st.settings)
    assert dest.parent == st.settings.runs_dir.resolve() and (dest / "docs").is_dir()
    assert "model: fake-model" in (dest / "agent_definition.yaml").read_text()  # re-pointed at the serving model
    register_run(st.repo, "demo-hr", DEMO_RUN, st.settings)  # idempotent
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        b = (await c.get("/builds/demo-hr", headers=AUTH)).json()
        assert b["status"] == "succeeded" and b["scorecard"]["final"]["overall"] > 0
        r = await c.post("/agents/demo-hr/chat", headers=AUTH, json={"message": "How many days of annual leave?"})
        assert r.status_code == 200 and r.json()["answer"]

        def limited(self, q):  # type: ignore[no-untyped-def]
            raise RateLimitError("groq 429", retry_after=30)

        monkeypatch.setattr(AgentRuntime, "answer", limited)
        r = await c.post("/agents/demo-hr/chat", headers=AUTH, json={"message": "again"})
        assert r.status_code == 429 and "rate limit" in r.json()["detail"] and r.headers["retry-after"] == "31"


async def test_missing_llm_key_is_a_clear_502(monkeypatch) -> None:
    from forgeai.api.seed import register_run

    app = create_app(get_settings())
    register_run(app.state.forge.repo, "demo-hr", DEMO_RUN, app.state.forge.settings)
    monkeypatch.setenv("FORGEAI_LLM_BACKEND", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app.state.forge.settings = get_settings()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/agents/demo-hr/chat", headers=AUTH, json={"message": "hi"})
    assert r.status_code == 502 and "GROQ_API_KEY" in r.json()["detail"]


def test_groq_key_alias(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    assert get_settings().openai_api_key == "gsk_test"


@pytest.mark.parametrize("code", [401, 403, 404])
def test_bad_key_or_retired_model_is_fatal_not_a_fallback(code) -> None:
    from forgeai.llm.backends import ProviderConfigError

    err = {"error": {"message": "The model `x` does not exist"}}
    b, _ = _backend([httpx.Response(code, json=err)], [])
    with pytest.raises(ProviderConfigError, match="does not exist"):
        try:
            LLMClient(b, "m").json_messages([{"role": "user", "content": "q"}], EvalCase)
        except LLMError:
            pytest.fail("a bad key must not reach the stage fallbacks")


async def test_build_on_a_bad_key_fails_instead_of_succeeding_at_zero(monkeypatch, docs_dir: Path) -> None:
    """Regression: in the hosted container a dummy key produced status=succeeded with a 0% scorecard."""
    from forgeai.llm import client as client_mod
    from forgeai.llm.backends import ProviderConfigError

    class Rejecting:
        name = "openai"
        native_schema = False

        def chat(self, *a, **k):  # type: ignore[no-untyped-def]
            raise ProviderConfigError("openai:m rejected the request (HTTP 401: Invalid API Key)")

    monkeypatch.setattr(client_mod, "build_backend", lambda settings: Rejecting())
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/builds", headers=AUTH, data={"brief": "Answer staff questions about leave."},
                         files=_files(docs_dir, 2))
        bid = r.json()["build_id"]
        for _ in range(300):
            b = (await c.get(f"/builds/{bid}", headers=AUTH)).json()
            if b["status"] in ("succeeded", "failed"):
                break
            await asyncio.sleep(0.1)
    assert b["status"] == "failed" and b["error"].startswith("ProviderConfigError")
