"""API: auth, status codes, async build job, artifacts, chat, eval (offline fake LLM)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from forgeai.api.app import create_app
from forgeai.config import get_settings

AUTH = {"Authorization": "Bearer test-key"}
BRIEF = ("Assistant for office staff about leave, travel, expenses and conduct. It must answer:\n"
         "- annual leave entitlement\n- expense claim deadlines\n- employee pension fund contributions\n"
         "Never give legal advice.")


@pytest.fixture
def app():
    return create_app(get_settings())


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _files(docs_dir: Path) -> list:
    return [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in sorted(docs_dir.iterdir())]


async def _wait(client: httpx.AsyncClient, build_id: str, timeout: float = 60) -> dict:
    for _ in range(int(timeout * 10)):
        r = await client.get(f"/builds/{build_id}", headers=AUTH)
        body = r.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        await asyncio.sleep(0.1)
    raise AssertionError("build did not finish")


async def test_health_needs_no_auth(client) -> None:
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic dGVzdA=="}])
async def test_auth_required(client, headers) -> None:
    for method, url in [("get", "/builds/x"), ("post", "/agents/x/chat"), ("get", "/builds")]:
        r = await getattr(client, method)(url, headers=headers, **({"json": {"message": "hi"}} if method == "post" else {}))
        assert r.status_code == 401, (url, r.text)
        assert r.headers.get("www-authenticate") == "Bearer"


async def test_missing_server_key_is_500(monkeypatch) -> None:
    monkeypatch.setenv("FORGEAI_API_KEY", "")
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/builds", headers=AUTH)).status_code == 500


async def test_unknown_build_404(client) -> None:
    assert (await client.get("/builds/nope", headers=AUTH)).status_code == 404
    assert (await client.post("/agents/nope/chat", headers=AUTH, json={"message": "hi"})).status_code == 404


async def test_validation_errors(client, docs_dir: Path) -> None:
    # 422: missing required form fields
    assert (await client.post("/builds", headers=AUTH, data={})).status_code == 422
    # 400: unsupported file type
    r = await client.post("/builds", headers=AUTH, data={"brief": BRIEF},
                          files=[("files", ("evil.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 400 and "unsupported" in r.json()["detail"]
    # 400: blank brief
    r = await client.post("/builds", headers=AUTH, data={"brief": "   "}, files=_files(docs_dir))
    assert r.status_code == 400


async def test_upload_size_limit(monkeypatch, docs_dir: Path) -> None:
    monkeypatch.setenv("FORGEAI_MAX_UPLOAD_MB", "1")
    app = create_app(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        big = ("files", ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain"))
        r = await c.post("/builds", headers=AUTH, data={"brief": BRIEF}, files=[big])
        assert r.status_code == 413


async def test_build_lifecycle_chat_eval_and_artifacts(client, app, docs_dir: Path) -> None:
    r = await client.post("/builds", headers=AUTH, data={"brief": BRIEF, "max_iters": "1", "n_evals": "20"},
                          files=_files(docs_dir))
    assert r.status_code == 202, r.text
    build_id = r.json()["build_id"]
    assert r.headers["location"] == f"/builds/{build_id}"

    # 409 while the agent is not ready: force a not-ready row and check chat/eval
    app.state.forge.repo.create_build("pending1", brief="b", docs_dir="d", model="m", options={})
    assert (await client.post("/agents/pending1/chat", headers=AUTH, json={"message": "hi"})).status_code == 409
    assert (await client.post("/agents/pending1/eval", headers=AUTH, json={})).status_code == 409

    body = await _wait(client, build_id)
    assert body["status"] == "succeeded", body
    assert body["scorecard"]["final"]["n"] >= 20
    assert "employee pension fund contributions" in body["flagged_gaps"]
    assert "report.md" in body["artifacts"]

    r = await client.get(f"/builds/{build_id}/artifacts/report.md", headers=AUTH)
    assert r.status_code == 200 and r.text.startswith("# ForgeAI build report")
    r = await client.get(f"/builds/{build_id}/artifacts/agent_definition.yaml", headers=AUTH)
    assert r.status_code == 200 and "system_prompt" in r.text
    for bad in ["nope.json", "..%2F..%2Fetc%2Fpasswd", ".env"]:
        assert (await client.get(f"/builds/{build_id}/artifacts/{bad}", headers=AUTH)).status_code == 404

    r = await client.post(f"/agents/{build_id}/chat", headers=AUTH, json={"message": "How many days of sick leave?"})
    assert r.status_code == 200, r.text
    chat = r.json()
    assert {"answer", "citations", "tool_calls", "refused"} <= set(chat)
    assert (await client.post(f"/agents/{build_id}/chat", headers=AUTH, json={"message": ""})).status_code == 422

    r = await client.post(f"/agents/{build_id}/eval", headers=AUTH, json={"split": "test"})
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["scorecard"]["n"] == len(ev["results"]) and all(x["split"] == "test" for x in ev["results"])
    assert (await client.get(r.headers["location"].replace("/builds", "/builds"), headers=AUTH)).status_code == 200
    assert (await client.post(f"/agents/{build_id}/eval", headers=AUTH, json={"case_ids": ["zzz"]})).status_code == 400

    # persistence: iterations / eval results / change log were recorded
    repo = app.state.forge.repo
    assert repo.changes(build_id)
    assert len(repo.list_builds()) >= 2


async def test_openapi_documents_endpoints(client) -> None:
    spec = (await client.get("/openapi.json")).json()
    for path in ["/builds", "/builds/{build_id}", "/builds/{build_id}/artifacts/{name}", "/agents/{agent_id}/chat",
                 "/agents/{agent_id}/eval"]:
        assert path in spec["paths"]
