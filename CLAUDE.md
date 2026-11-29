# CLAUDE.md: ForgeAI conventions

ForgeAI turns a brief and a folder of documents (PDF/TXT/MD/CSV) into a tested RAG agent: a system prompt,
retrieval config, tools and an output contract. It also produces an auto-generated eval set and improves the
agent with a critic–optimizer loop.

## Commands
```bash
source .venv/bin/activate                     # Python 3.12
pip install -e ".[dev,ui]"                    # editable install, `forgeai` console script
pytest                                        # offline, seconds (fake LLM + hash embedder)
forgeai build --brief demos/hr_policy/brief.txt --docs demos/hr_policy/docs --unattended
forgeai chat --agent runs/<run_id>            # any agent_definition.yaml or run folder
forgeai eval --agent runs/<run_id> --evalset runs/<run_id>/evalset.json [--split test] [--fail-under 0.7]
uvicorn forgeai.api.main:app --reload         # API (needs FORGEAI_API_KEY)
alembic upgrade head                          # migrations (DATABASE_URL)
docker compose up                             # api + postgres + ollama
python scripts/synthesize_demo_docs.py        # regenerate demo corpora
python scripts/check_readme.py --pytest       # README scores/paths/test count vs the repo
streamlit run deploy/streamlit-cloud/app.py   # hosted profile: in-process API, fastembed, Groq (DEPLOY.md there)
deploy/hf-space/prepare_space.sh <dir>        # stage the Docker Space (any container host)
```

## Architecture (one module per stage)
- `forgeai/llm/client.py`: the **only** LLM entry point. It handles JSON-schema mode, Pydantic validation,
  retry with error feedback (max 2), usage per stage and the disk cache. Backends: ollama, openai, fake.
- `forgeai/prompts.py` + `prompts/**.md`: versioned prompt files. Each has a header (prompt, version, purpose,
  inputs, output_schema) and `## system` / `## user` sections with `{{var}}` placeholders.
- `forgeai/intake/`: profiler, interviewer (≤5 questions), groundability guard.
- `forgeai/generator/`: retrieval params from the corpus profile, persona prompt and a deterministic tool filter.
- `forgeai/tools/`: exactly 4 tools (csv_lookup, calculator, weather, current_date) plus the registry.
- `forgeai/rag/`: loaders, chunker, embedder (bge-small, hash for tests), HybridIndex (FAISS+BM25 with RRF).
- `forgeai/runner/agent.py`: generic AgentRuntime with a JSON tool loop (≤3 steps) and deterministic post-checks.
- `forgeai/evals/`: eval generator (validated, deduped, split, frozen and hashed) and the harness.
- `forgeai/judge/`: deterministic checks (which can veto), the bias-defended LLM judge and calibration.
- `forgeai/optimizer/`: classifier, targeted patches and the keep/revert loop (train split only).
- `forgeai/report/`: deterministic `report.md`.
- `forgeai/pipeline.py`: `run_build`, shared by the CLI and the API.
- `forgeai/api/` (FastAPI; `seed.py` registers existing runs as builds) and `forgeai/db/` (SQLAlchemy 2.0,
  migrations in `migrations/`).
- `forgeai/webui.py`: the one Streamlit UI. `ui/app.py` (HTTP) and `deploy/streamlit-cloud/app.py` (in-process
  API via `forgeai/api/inprocess.py`) only differ in the client factory they pass.
- `deploy/streamlit-cloud/`: the hosted demo (Streamlit Community Cloud). It has its own torch-free
  requirements.txt; keep it pinned and lightweight (~1 GB RAM limit).
- `deploy/hf-space/`: the Docker deployment (private API + public Streamlit in one container).
- Provider-wide LLM failures (`ProviderFatalError`: rate limit, bad key, retired model) are NOT `LLMError`s, so
  they must never be caught by stage fallbacks. Re-raise them anywhere you add a broad `except`.

## Conventions
- **No agent frameworks.** Every step is hand-rolled and visible in traces.
- **Never inline prompt text in code.** Add or modify a file under `prompts/`, bump its `version:` and keep the
  header accurate. `tests/test_prompts.py` enforces the headers.
- LLM-facing output models have **no defaults**. Defaults make keys optional in Ollama's grammar and the model
  then returns `{}`.
- Assume the model lies. Wrap every LLM stage with a deterministic check and give it a fallback.
- All artifacts are Pydantic models written to `runs/<run_id>/`. Those files are the source of truth, and the
  DB is only an index.
- **Nothing may be domain-specific.** No demo names, topics or keywords belong in code or prompts.
- Type hints everywhere. Prefer simple, readable code.
- New behaviour needs an offline test that uses the fake backend (`forgeai/llm/fake.py`; add a handler for
  every new prompt).
- Log every uncertain assumption and every bug in `docs/ai-usage.md`, and record non-obvious design choices
  in `docs/decisions.md`.

## Git
- Use conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`) with a body that explains why.
- One branch per phase, merged into main with `--no-ff`. Never push. Never add AI attribution.
- Never commit `.env`, `.venv`, `.cache/` (LLM cache, embeddings, model weights), `uploads/` or `*.db`.
