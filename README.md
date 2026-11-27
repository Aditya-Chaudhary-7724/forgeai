# ForgeAI

**Input:** a one-paragraph brief and a folder of documents (PDF / TXT / MD / CSV).
**Output:** a working, tested RAG agent: system prompt, retrieval config, tool selection and output contract. It
also produces an auto-generated eval set and improves the agent through a critic–optimizer loop until the evals
pass or the budget runs out. Everything runs locally on a 7B model (Ollama, `qwen2.5:7b`). No agent frameworks
are used: the agent loop, tool calling, RAG and judge are hand-rolled so every step can be explained.

- Demo video: <link>
- Hosted app: <link>

```text
brief.txt + docs/ ──► forgeai build ──► runs/<run_id>/
                                         ├── requirements.json      (intake + groundability gaps)
                                         ├── tool_selection.json    (LLM proposal vs deterministic decision)
                                         ├── agent_definition.yaml  (the generated agent; v1 kept alongside)
                                         ├── evalset.json           (frozen, sha256, train/test split)
                                         ├── eval_results_*.json    (baseline, every iteration, final)
                                         ├── judge_calibration.json
                                         ├── iteration_log.json     (diff, rationale, before/after, kept?)
                                         └── report.md              (honest scorecard)
```

## Architecture

```mermaid
flowchart LR
    B[brief + docs] --> P[Profiler<br/>types · headings · columns · summaries]
    P --> I[Interviewer<br/>≤5 ranked questions<br/>--unattended defaults]
    I --> R[Requirements<br/>+ brief-topic extraction]
    R --> T{Tool filter<br/>LLM proposes<br/>deterministic decides}
    T --> G{Groundability guard<br/>similarity veto + column/tool rules<br/>+ LLM verdict}
    G -- UNSUPPORTED --> GAP[flagged_gaps → refusal topics]
    G --> GEN[Agent generator<br/>persona + scaffold<br/>chunking from profile]
    GEN --> DEF[(agent_definition.yaml)]
    DEF --> EV[Eval generator<br/>answerable · OOS · edge<br/>fact validation · dedup · split · hash]
    EV --> RUN[Runner<br/>hybrid RAG: FAISS+BM25 RRF<br/>JSON tool loop ≤3]
    RUN --> J[Judge<br/>deterministic vetoes + pointwise LLM<br/>calibration probes]
    J --> C[Classifier<br/>RETRIEVAL_MISS · HALLUCINATION<br/>WRONG_REFUSAL · PROMPT_DEFECT]
    C --> O[Optimizer<br/>one targeted patch<br/>keep on train gain / revert]
    O -->|≤3 iterations| RUN
    O --> REP[report.md]
    subgraph Serving
      API[FastAPI + bearer auth] --- DB[(Postgres / SQLite<br/>SQLAlchemy + Alembic)]
      UI[Streamlit UI] --> API
    end
    DEF --> API
```

The CLI and the API call the same core function, `forgeai/pipeline.py::run_build`.

## Quickstart (local)

```bash
brew install python@3.12 ollama && brew services start ollama
ollama pull qwen2.5:7b            # optional: qwen2.5:3b for quick dev runs
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e ".[dev,ui]"
cp .env.example .env              # set FORGEAI_API_KEY for the API
pytest                            # 109 tests, offline, ~2 s (fake LLM + hash embedder)

forgeai build --brief demos/hr_policy/brief.txt --docs demos/hr_policy/docs --unattended
forgeai chat  --agent runs/<run_id>
forgeai eval  --agent runs/<run_id> --evalset runs/<run_id>/evalset.json --split test
```

Without `--unattended`, `forgeai build` runs the Rich interview: each question shows why it is asked and its
default answer.

## Quickstart (Docker)

```bash
echo "FORGEAI_API_KEY=$(openssl rand -hex 24)" > .env
docker compose up                 # api :8000, postgres, ollama (+ one-shot model pull)
# macOS: containerised Ollama has no Metal GPU, so the host's Ollama is much faster:
OLLAMA_HOST=http://host.docker.internal:11434 docker compose up api postgres
```

The image is `python:3.12-slim`, runs as a non-root user, uses CPU-only torch, has a health check and runs
`alembic upgrade head` on start.

## CLI

| command | purpose |
|---|---|
| `forgeai build --brief b.txt --docs dir/ [--unattended] [--model M] [--judge-model M] [--max-iters 3] [--n-evals 24] [--patience 1] [--min-gain 0] [--token-budget N] [--time-budget S]` | full factory run → `runs/<timestamp>_<slug>/` |
| `forgeai chat --agent <yaml or run dir> [-q "question"] [--trace]` | chat with **any** definition; `--trace` prints the retrieval ranks |
| `forgeai eval --agent <path> --evalset <path> [--split test] [--fail-under 0.7] [--out f.json]` | regression mode (verifies the eval set hash; `--fail-under` acts as a CI gate) |
| `forgeai report --run runs/<run_id>` | re-render `report.md` from the run's artifacts (deterministic, no LLM) |

### Stretch features
- **Human checkpoint** (`--review`, on by default; skipped with `--unattended`): approve `requirements.json`, or
  edit it in `$EDITOR`. Edits are re-validated by Pydantic and logged in `requirements_review.json` and the
  report.
- **Budget** (`--token-budget`, `--time-budget`, `--min-gain`, `--patience`): the optimizer stops when the budget
  is spent or an iteration's train gain is not above `--min-gain`. The budget and stop reason appear in the report.
- **Prompt tournament** (`--tournament`): the generated persona competes with two LLM-written style variants on
  the train split. Ties are broken by the pairwise judge, which runs both orders and must agree. The winner
  becomes v1, and the comparison goes into `tournament.json` and the report.
- **Streamlit UI** (`ui/app.py`): build, status and report, chat and regression eval, all through the HTTP API.

## API

All endpoints except `/health` require `Authorization: Bearer $FORGEAI_API_KEY`. OpenAPI docs are at `/docs`.

| method & path | result |
|---|---|
| `POST /builds` (multipart: `brief`, `files[]`, `max_iters`, `n_evals`, `model`) | **202** `{build_id}` + `Location`; runs as a background job. 400 bad type or empty brief, 413 too large, 422 invalid form |
| `GET /builds`, `GET /builds/{id}` | status, stage, baseline/final scorecards, gaps, tools, artifact list. 404 if unknown |
| `GET /builds/{id}/artifacts/{name}` | any run artifact (path-traversal safe). 404 if missing |
| `POST /agents/{id}/chat` `{message}` | `{answer, citations[{doc,chunk_id}], tool_calls, refused, trace}`. **409** if the build is not finished |
| `POST /agents/{id}/eval` `{split?, case_ids?, limit?}` | **201** regression run on the frozen eval set + `Location` of the stored result |

401 means the key is missing or invalid. 500 is returned as JSON and never leaks a traceback.

```bash
curl -H "Authorization: Bearer $KEY" -F brief="$(cat demos/hr_policy/brief.txt)" \
     -F files=@demos/hr_policy/docs/leave_policy.pdf -F files=@demos/hr_policy/docs/code_of_conduct.pdf \
     localhost:8000/builds
```

UI: `FORGEAI_API_KEY=... streamlit run ui/app.py`. It calls the API only, never the internals.

## Requirement → implementation map

| # | requirement | code | artifact |
|---|---|---|---|
| 1 | Intake interviewer (profile, ≤5 prioritised questions, `--unattended`) | `forgeai/intake/profiler.py`, `interviewer.py`, `prompts/intake/*` | `doc_profile.json`, `intake_transcript.json`, `requirements.json` |
| 2 | Groundability guard | `forgeai/intake/groundability.py` | `groundability.json`, `requirements.json → flagged_gaps` |
| 3 | Tool registry (4 tools, schemas, tags) | `forgeai/tools/*` (AST calculator, open-meteo with timeouts) | `tool_selection.json` |
| 4 | Agent generator + deterministic tool filter | `forgeai/generator/generator.py`, `tool_filter.py` | `agent_definition.v1.yaml`, `generation_notes.json` |
| 5 | Eval generator (≥20, mix, dedup, fact validation, freeze, held-out) | `forgeai/evals/generator.py` | `evalset.json` (`sha256`, `dropped`, `split`) |
| 6 | Generic chat runner | `forgeai/runner/agent.py`, `forgeai chat` | per-case `response` in `eval_results_*.json` |
| 7 | Judge + bias defences + calibration | `forgeai/judge/*`, `prompts/judge/*` | `judge_calibration.json` |
| 8 | Critic–optimizer loop | `forgeai/optimizer/*`, `prompts/critic/*` | `iteration_log.json`, `agent_definition.yaml` |
| 9 | Honest reporting | `forgeai/report/report.py` | `report.md`, `usage.json` |
| – | API / DB / Docker / tests | `forgeai/api`, `forgeai/db`, `migrations/`, `Dockerfile`, `docker-compose.yml`, `tests/` | – |

## Demo results (qwen2.5:7b, unattended, judge = qwen2.5:7b)

All three runs are cold (no LLM cache) with `--unattended` and the default `max_iters=3`, `patience=1`. They are
committed in `runs/`. Each eval set has about 24 cases with roughly a 75/25 train/held-out split, so **one
held-out case is worth about 14–17 points**.

| demo | tools chosen | flagged gaps (by the guard) | overall | train | held-out | answerable / OOS / edge | judge calibration (halluc. caught / wrong-refusal caught / good passed) | optimizer | wall time · tokens |
|---|---|---|---|---|---|---|---|---|---|
| `hr_policy` (3 PDFs) | none | salary bands and bonuses; annual bonus percentages | **79.2%** | 72.2% | 100% | 91.7 / 85.7 / 40.0% | 100 / 100 / 75% | 1 patch (over-refusal clause), no gain, reverted | 6.2 min · 94k |
| `ship_spares` (CSV + 2 PDFs) | csv_lookup, calculator | stock level | **83.3%** | 82.4% | 85.7% | 91.7 / 100 / 50.0% | 100 / 100 / 100% | 1 patch (completeness rule), no gain, reverted | 7.6 min · 145k |
| `community_garden` (md + txt + csv, an unseen-style domain) | weather | soil test results | **82.6%** | 76.5% | 100% | 91.7 / 85.7 / 50.0% | 100 / 100 / 100% | 1 patch (completeness rule), no gain, reverted | 6.6 min · 102k |

**Reading these numbers honestly**

- **The optimizer did not improve any final agent.** In each demo the single targeted patch left the train score
  unchanged, so it was reverted. Early stopping (patience 1) then ended the loop. All three reports show this,
  and `iteration_log.json` holds every diff. With a 7B model, an extra prompt rule often has no measurable effect.
  An earlier spares run showed a patch that *lowered* the train score, and it was reverted.
- **Held-out scores above train are noise, not generalisation.** The held-out splits have 6–7 cases.
- **Edge cases are the weakest category, at 40–50%.**
  - Multi-document questions need facts from two documents.
  - Ambiguous rephrasings sometimes change the question's meaning (a limitation of eval generation).
  - The agent sometimes refuses instead of calling `csv_lookup`.
- **HR judge calibration passed 3 of 4 known-good probes.** The LLM judge still makes some false-negative errors.
  Remaining judge disagreements (2 on HR, 3 on spares) are counted in each report.
- **Remaining failure root causes:**
  - HR: 3 WRONG_REFUSAL, 2 PROMPT_DEFECT.
  - Spares: 4 PROMPT_DEFECT.
  - Garden: 3 PROMPT_DEFECT, 1 WRONG_REFUSAL.
- The garden run was the generality test: a different domain and different file types (md, txt, csv), and a brief
  that justifies the live-weather tool. It initially exposed two false gaps, which were fixed in the pipeline and
  not in the data ([ai-usage bug 20](docs/ai-usage.md)).

## Design trade-offs (details in [docs/decisions.md](docs/decisions.md))

- **Small models lie, so there is a deterministic check around every LLM stage.**
  - Tools are proposed by the LLM and decided by a capability and evidence filter.
  - Groundability verdicts can be vetoed by similarity.
  - Invented citation ids are dropped.
  - Eval key facts must match their source chunk.
  - The judge's deterministic checks veto the LLM.
  - Critic rules that leak eval answers are rejected.
- **The brief's topics always reach the groundability guard.** The requirements LLM tried to refuse an
  unsupportable request on its own, which would have hidden the gap ([ai-usage bug 12](docs/ai-usage.md)).
- **Weighted RRF, not score mixing.** Cosine and BM25 scores are on incomparable scales, and BM25 rescues exact
  part numbers.
- **Targeted patches, not regeneration.** Each iteration changes one knob or appends one rule. The diff is
  readable, a bad patch can be reverted, and train-only decisions keep the held-out split honest.
- **Everything is a file.** `runs/` is the source of truth. The DB only indexes builds for the API.

## Limitations

- The eval set is generated by the same model family it evaluates. Validation guarantees the *facts*, not the
  difficulty.
- Key-fact matching is lexical and fuzzy (strict on numbers). Correct paraphrases can be missed; the LLM judge
  and the disagreement counter mitigate this.
- With about 6 held-out cases, one case moves the held-out score by about 17 points.
- Optimizer patches are generic. A 7B model often ignores an added rule, which is why many iterations are
  honestly reverted.
- Runs are not bit-for-bit reproducible across machines, even with Ollama at temperature 0 and a seed.
- The weather tool needs internet access, and the containerised Ollama on macOS is CPU-only.

Further reading: [docs/decisions.md](docs/decisions.md) (design choices),
[docs/ai-usage.md](docs/ai-usage.md) (every assumption and bug hit while building),
[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md).

## Hosting (HF Spaces / Render) with the OpenAI-compatible backend

Small hosts cannot run a 7B model, so set `FORGEAI_LLM_BACKEND=openai`, `OPENAI_BASE_URL=https://api.groq.com/openai/v1`,
`OPENAI_API_KEY=...` and `FORGEAI_MODEL=llama-3.1-8b-instant` (a similar-size model).

- **Render:** create a Web Service from this repo with the Docker runtime. Add the env vars above plus
  `FORGEAI_API_KEY` and a Render Postgres `DATABASE_URL`. The Dockerfile CMD migrates and serves on port 8000.
- **HF Spaces (Docker SDK):** use the same image. Set the variables as Space secrets and expose port 8000 (or set
  `app_port: 8000` in the Space README). For the UI, run `streamlit run ui/app.py` as a second Space, with
  `FORGEAI_API_URL` pointing at the API Space.
