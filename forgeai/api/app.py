"""FastAPI service. Shares the exact core functions used by the CLI (pipeline.run_build, AgentRuntime, evaluate).

Builds run as background jobs on a single worker thread (one local LLM can't serve parallel builds well);
status/stage/scorecards are persisted via SQLAlchemy, artifacts stay on disk under runs/.
"""

from __future__ import annotations

import logging
import re
import secrets
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from forgeai import __version__
from forgeai.api.models import (BuildAccepted, BuildStatus, ChatRequest, ChatResponse, ErrorBody, EvalCaseSummary,
                                EvalCreated, EvalRequest, ServerConfig)
from forgeai.config import FAST_PROFILE, Settings, get_settings
from forgeai.db import Repository, init_db, session_factory
from forgeai.llm.backends import ProviderConfigError, RateLimitError
from forgeai.llm.client import LLMError
from forgeai.rag.loaders import SUPPORTED_SUFFIXES

log = logging.getLogger("forgeai.api")
_ARTIFACT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_MEDIA = {".json": "application/json", ".md": "text/markdown; charset=utf-8", ".yaml": "application/yaml",
          ".txt": "text/plain; charset=utf-8", ".log": "text/plain; charset=utf-8"}

bearer = HTTPBearer(auto_error=False)


class AppState:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if settings.database_url.startswith("sqlite"):
            init_db(settings.database_url)  # local fallback; Postgres is migrated by `alembic upgrade head`
        self.repo = Repository(session_factory(settings.database_url))
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="forgeai-build")
        self.runtimes: dict[str, object] = {}
        self.lock = threading.Lock()
        self.uploads = settings.runs_dir.parent / "uploads"  # raw uploads, gitignored


def require_api_key(request: Request,
                    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
    expected = request.app.state.forge.settings.api_key
    if not expected:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "server misconfigured: FORGEAI_API_KEY not set")
    if creds is None or creds.scheme.lower() != "bearer" or not secrets.compare_digest(creds.credentials, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing or invalid API key",
                            headers={"WWW-Authenticate": "Bearer"})


Auth = Depends(require_api_key)
ERRORS = {401: {"model": ErrorBody}, 404: {"model": ErrorBody}, 409: {"model": ErrorBody}, 429: {"model": ErrorBody},
          502: {"model": ErrorBody}}
RATE_LIMIT_MSG = ("LLM provider rate limit reached (free-tier quota?). Wait a minute and retry; daily token quotas "
                  "reset after up to 24 h.")


def _run_build_job(state: AppState, build_id: str, brief: str, docs_dir: Path, opts: dict) -> None:
    from forgeai.pipeline import BuildConfig, BuildHooks, run_build

    repo = state.repo
    repo.update_build(build_id, status="running", stage="starting")
    current = {"stage": "starting"}

    def on_stage(st: str) -> None:
        current["stage"] = st
        repo.update_build(build_id, stage=st)
        repo.log(build_id, f"stage {st}", stage=st)

    hooks = BuildHooks(stage=on_stage, log=lambda m: repo.log(build_id, m, stage=current["stage"]),
                       eval_run=lambda r: repo.add_eval_run(build_id, r),
                       iteration=lambda rec: repo.add_iteration(build_id, rec))
    settings = state.settings.with_overrides(model=opts.get("model"))
    try:
        res = run_build(BuildConfig(brief=brief, docs_dir=docs_dir, unattended=True, max_iters=opts["max_iters"],
                                    n_evals=opts["n_evals"], run_id=f"{datetime.now():%Y%m%d-%H%M%S}_api-{build_id[:8]}",
                                    settings=settings), hooks)
        import json

        summary = json.loads((res.run_dir / "build_summary.json").read_text())
        repo.update_build(build_id, status="succeeded", stage="done", run_id=res.run_id, run_dir=str(res.run_dir),
                          agent_id=summary["agent_id"], scorecard={
                              "baseline": res.baseline, "final": res.final, "flagged_gaps": res.flagged_gaps,
                              "tools": res.tools})
    except Exception as exc:  # recorded on the build; the worker thread must survive
        log.exception("build %s failed", build_id)
        repo.update_build(build_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:2000])
        repo.log(build_id, f"failed: {exc}", stage=current["stage"])


def _preload(state: AppState) -> None:
    from forgeai.runner import AgentRuntime

    for b in state.repo.list_builds(100):
        if b.status != "succeeded" or not b.run_dir:
            continue
        try:
            rt = AgentRuntime.from_path(Path(b.run_dir) / "agent_definition.yaml", settings=state.settings)
        except Exception:  # a broken run must not stop the server; chat will report it
            log.exception("preload of %s failed", b.id)
            continue
        with state.lock:
            state.runtimes.setdefault(b.id, rt)
        log.info("preloaded agent %s (%d chunks)", b.id, len(rt.index.by_id))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="ForgeAI API", version=__version__,
                  description="Turn a brief + documents into a tested, self-improving RAG agent. "
                              "All endpoints except /health need `Authorization: Bearer <FORGEAI_API_KEY>`.")
    app.state.forge = AppState(settings)
    if settings.preload_agents:  # build retrieval indexes for finished agents now, so the first chat is fast
        threading.Thread(target=_preload, args=(app.state.forge,), daemon=True, name="forgeai-preload").start()

    @app.exception_handler(RateLimitError)
    async def _rate_limited(request: Request, exc: RateLimitError) -> JSONResponse:
        headers = {"Retry-After": str(int(exc.retry_after) + 1)} if exc.retry_after else {}
        return JSONResponse(status_code=429, content={"detail": f"{RATE_LIMIT_MSG} ({exc})"}, headers=headers)

    @app.exception_handler(ProviderConfigError)
    async def _provider_config(request: Request, exc: ProviderConfigError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": f"LLM provider error: {exc}"})

    @app.exception_handler(LLMError)
    async def _llm_failed(request: Request, exc: LLMError) -> JSONResponse:  # provider down / bad key / bad model
        log.warning("LLM error on %s: %s", request.url.path, exc)
        return JSONResponse(status_code=502, content={"detail": f"LLM provider error: {str(exc)[:300]}"})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:  # never leak tracebacks
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal server error"})

    def state() -> AppState:
        return app.state.forge

    def get_build_or_404(build_id: str):  # type: ignore[no-untyped-def]
        b = state().repo.get_build(build_id)
        if b is None:
            raise HTTPException(404, f"build {build_id} not found")
        return b

    def ready_build(build_id: str):  # type: ignore[no-untyped-def]
        b = get_build_or_404(build_id)
        if b.status != "succeeded" or not b.run_dir:
            raise HTTPException(409, f"agent for build {build_id} is not ready (status={b.status})")
        return b

    @app.get("/health", tags=["meta"])
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/config", response_model=ServerConfig, tags=["meta"], dependencies=[Auth])
    async def server_config() -> ServerConfig:
        s = state().settings
        return ServerConfig(llm_backend=s.llm_backend, model=s.model, judge_model=s.judge_model,
                            llm_key_configured=s.llm_backend != "openai" or bool(s.openai_api_key),
                            force_fast=s.force_fast, fast_profile={k: v for k, v in FAST_PROFILE.items() if k != "model"},
                            max_upload_files=s.max_upload_files, max_upload_mb=s.max_upload_mb,
                            max_active_builds=s.max_active_builds, max_builds_per_day=s.max_builds_per_day)

    @app.post("/builds", status_code=202, response_model=BuildAccepted, tags=["builds"],
              responses={**ERRORS, 400: {"model": ErrorBody}, 413: {"model": ErrorBody}}, dependencies=[Auth])
    async def create_build(
        response: Response,
        brief: Annotated[str, Form(description="one-paragraph brief")],
        files: Annotated[list[UploadFile], File(description="PDF/TXT/MD/CSV documents")],
        max_iters: Annotated[int, Form(ge=0, le=5)] = 3,
        n_evals: Annotated[int, Form(ge=20, le=60)] = 38,
        model: Annotated[str | None, Form()] = None,
    ) -> BuildAccepted:
        st = state()
        if not brief.strip() or len(brief) > 8000:
            raise HTTPException(400, "brief must be 1-8000 characters")
        if not files:
            raise HTTPException(400, "at least one document is required")
        if len(files) > st.settings.max_upload_files:
            raise HTTPException(400, f"too many files (max {st.settings.max_upload_files})")
        if st.settings.max_active_builds and st.repo.count_builds(statuses=("queued", "running")) \
                >= st.settings.max_active_builds:
            raise HTTPException(429, "another build is already running on this server; try again when it finishes",
                                headers={"Retry-After": "120"})
        if st.settings.max_builds_per_day and st.repo.count_builds(
                since=datetime.now(timezone.utc) - timedelta(days=1), exclude_prefix="demo-") \
                >= st.settings.max_builds_per_day:
            raise HTTPException(429, f"daily build limit reached ({st.settings.max_builds_per_day}/24 h on this server)",
                                headers={"Retry-After": "3600"})
        if st.settings.force_fast:  # hosted demo: every build uses the fast profile, on the server's model
            max_iters, n_evals, model = FAST_PROFILE["max_iters"], FAST_PROFILE["n_evals"], None
        build_id = uuid.uuid4().hex
        docs_dir = st.uploads / build_id / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        limit = st.settings.max_upload_mb * 1024 * 1024
        try:
            for f in files:
                name = Path(f.filename or "").name
                if not name or Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
                    raise HTTPException(400, f"unsupported file type: {name or '(unnamed)'} "
                                             f"(allowed: {', '.join(sorted(SUPPORTED_SUFFIXES))})")
                data = await f.read(limit + 1)
                if len(data) > limit:
                    raise HTTPException(413, f"{name} exceeds {st.settings.max_upload_mb} MB")
                (docs_dir / name).write_bytes(data)
        except HTTPException:
            shutil.rmtree(docs_dir.parent, ignore_errors=True)
            raise
        opts = {"max_iters": max_iters, "n_evals": n_evals, "model": model}
        st.repo.create_build(build_id, brief=brief, docs_dir=str(docs_dir), model=model or st.settings.model,
                             options=opts)
        st.executor.submit(_run_build_job, st, build_id, brief, docs_dir, opts)
        response.headers["Location"] = f"/builds/{build_id}"
        return BuildAccepted(build_id=build_id, status="queued", status_url=f"/builds/{build_id}")

    @app.get("/builds", response_model=list[BuildStatus], tags=["builds"], dependencies=[Auth])
    async def list_builds(limit: int = 20) -> list[BuildStatus]:
        return [_status(b) for b in state().repo.list_builds(min(limit, 100))]

    def _status(b) -> BuildStatus:  # type: ignore[no-untyped-def]
        arts = sorted(p.name for p in Path(b.run_dir).iterdir() if p.is_file()) if b.run_dir and Path(b.run_dir).exists() else []
        sc = b.scorecard or {}
        return BuildStatus(build_id=b.id, status=b.status, stage=b.stage, run_id=b.run_id, agent_id=b.agent_id,
                           model=b.model, scorecard={k: sc[k] for k in ("baseline", "final") if k in sc} or None,
                           flagged_gaps=sc.get("flagged_gaps", []), tools=sc.get("tools", []), artifacts=arts,
                           error=b.error, created_at=b.created_at, updated_at=b.updated_at)

    @app.get("/builds/{build_id}", response_model=BuildStatus, tags=["builds"], responses=ERRORS, dependencies=[Auth])
    async def get_build(build_id: str) -> BuildStatus:
        return _status(get_build_or_404(build_id))

    @app.get("/builds/{build_id}/artifacts/{name}", tags=["builds"], responses=ERRORS, dependencies=[Auth])
    async def get_artifact(build_id: str, name: str) -> FileResponse:
        b = get_build_or_404(build_id)
        if not _ARTIFACT_RE.match(name) or ".." in name:
            raise HTTPException(404, "artifact not found")
        if not b.run_dir:
            raise HTTPException(404, "build has no artifacts yet")
        root = Path(b.run_dir).resolve()
        path = (root / name).resolve()
        if path.parent != root or not path.is_file():
            raise HTTPException(404, f"artifact {name} not found")
        return FileResponse(path, media_type=_MEDIA.get(path.suffix, "application/octet-stream"))

    def runtime_for(b):  # type: ignore[no-untyped-def]
        from forgeai.runner import AgentRuntime

        st = state()
        with st.lock:
            rt = st.runtimes.get(b.id)
            if rt is None:
                rt = AgentRuntime.from_path(Path(b.run_dir) / "agent_definition.yaml", settings=st.settings)
                st.runtimes[b.id] = rt
        return rt

    @app.post("/agents/{agent_id}/chat", response_model=ChatResponse, tags=["agents"], responses=ERRORS,
              dependencies=[Auth])
    async def chat(agent_id: str, body: ChatRequest) -> ChatResponse:
        """`agent_id` is the build id that produced the agent."""
        b = ready_build(agent_id)
        rt = await run_in_threadpool(runtime_for, b)
        resp = await run_in_threadpool(rt.answer, body.message)
        return ChatResponse(**resp.model_dump(), agent_id=rt.definition.id, agent_version=rt.definition.version)

    @app.post("/agents/{agent_id}/eval", status_code=201, response_model=EvalCreated, tags=["agents"],
              responses=ERRORS, dependencies=[Auth])
    async def run_eval(agent_id: str, body: EvalRequest, response: Response) -> EvalCreated:
        """Regression run of the build's frozen eval set (synchronous; filter with split/case_ids/limit)."""
        from forgeai.evals.generator import verify_hash
        from forgeai.evals.harness import evaluate
        from forgeai.llm import build_client
        from forgeai.optimizer.loop import make_classifier
        from forgeai.schemas import EvalSet

        b = ready_build(agent_id)
        es = EvalSet.model_validate_json((Path(b.run_dir) / "evalset.json").read_text(encoding="utf-8"))
        if not verify_hash(es):
            raise HTTPException(409, "frozen eval set hash mismatch")
        cases = [c for c in es.cases if (body.split is None or c.split == body.split)
                 and (body.case_ids is None or c.id in body.case_ids)]
        if body.limit:
            cases = cases[: body.limit]
        if not cases:
            raise HTTPException(400, "no eval cases match the filter")
        rt = await run_in_threadpool(runtime_for, b)
        judge = build_client(state().settings, model=state().settings.judge_model, usage=rt.llm.usage)
        eval_id = f"regression-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        run = await run_in_threadpool(lambda: evaluate(rt, cases, judge_llm=judge, label=eval_id,
                                                       evalset_sha=es.sha256, classifier=make_classifier(rt.llm)))
        name = f"eval_results_{eval_id}.json"
        (Path(b.run_dir) / name).write_text(run.model_dump_json(indent=2), encoding="utf-8")
        state().repo.add_eval_run(b.id, run)
        response.headers["Location"] = f"/builds/{b.id}/artifacts/{name}"
        return EvalCreated(eval_id=eval_id, build_id=b.id, agent_version=rt.definition.version,
                           evalset_sha256=es.sha256, scorecard=run.scorecard, artifact=name,
                           results=[EvalCaseSummary(case_id=r.case_id, split=r.split, category=r.category,
                                                    passed=r.passed, failure_class=r.failure_class,
                                                    question=r.question) for r in run.results])

    return app

