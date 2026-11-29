# ForgeAI

**Input:** a one-paragraph brief and a folder of documents (PDF / TXT / MD / CSV).
**Output:** a working, tested RAG agent: system prompt, retrieval config, tool selection and output contract. It
also produces an auto-generated eval set and improves the agent through a critic–optimizer loop until the evals
pass or the budget runs out. Everything runs locally on a 7B model (Ollama, `qwen2.5:7b`). No agent frameworks
are used: the agent loop, tool calling, RAG and judge are hand-rolled so every step can be explained.

- Demo video: <link>
- Hosted app: https://forgeai-aditya.streamlit.app/ (Streamlit Community Cloud, Groq `qwen/qwen3.8-27b`; see
  [Hosted app](#hosted-app-streamlit-community-cloud))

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
pytest -q                         # 172 offline tests, a few seconds (fake LLM + hash embedder)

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
| `forgeai build --brief b.txt --docs dir/ [--unattended] [--model M] [--judge-model M] [--fast] [--tournament] [--max-iters 3] [--n-evals 38] [--patience 1] [--min-gain 0] [--token-budget N] [--time-budget S]` | full factory run → `runs/<timestamp>_<slug>/` |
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
| 3 | Tool registry (4 tools, schemas, tags) | `forgeai/tools/*` (AST calculator, open-meteo with timeouts and a country-checked default location) | `tool_selection.json` |
| 4 | Agent generator + deterministic tool filter | `forgeai/generator/generator.py`, `tool_filter.py`, `location.py` (weather default location) | `agent_definition.v1.yaml` (`tool_config`), `generation_notes.json` |
| 5 | Eval generator (≥20, mix, dedup, fact validation, freeze, held-out) | `forgeai/evals/generator.py` | `evalset.json` (`sha256`, `dropped`, `split`) |
| 6 | Generic chat runner | `forgeai/runner/agent.py`, `forgeai chat` | per-case `response` in `eval_results_*.json` |
| 7 | Judge + bias defences + calibration | `forgeai/judge/*`, `prompts/judge/*` | `judge_calibration.json` |
| 8 | Critic–optimizer loop (+ eval-leakage check on prompt examples) | `forgeai/optimizer/*` (`examples.py`), `prompts/critic/*` | `iteration_log.json`, `agent_definition.yaml`, `leakage_check.json` |
| 9 | Honest reporting | `forgeai/report/report.py` | `report.md`, `usage.json` |
| – | API / DB / Docker / tests | `forgeai/api`, `forgeai/db`, `migrations/`, `Dockerfile`, `docker-compose.yml`, `tests/` | – |
| – | Hosted deployment (in-process API, fastembed, Groq) | `deploy/streamlit-cloud/app.py`, `forgeai/api/inprocess.py`, `forgeai/rag/embedder.py`, `forgeai/webui.py` | – |
| – | Provider errors (429 backoff; 400/401/403/404 fail loudly) | `forgeai/llm/backends.py` (`RateLimitError`, `ProviderConfigError`) | build `failed` + clear UI message |

### Recent changes (phases 9–12)
- **Eval-leakage check** (phase 9): every prompt example in the final agent is compared with all eval questions
  (cosine ≥ 0.85 = leak). Leaky patches are rejected, and the result is written to `leakage_check.json` and
  the report (D11).
- **Provider errors fail loudly** (phase 10):
  - Groq 429s are retried with backoff, following Groq's reset headers.
  - A bad key, a retired model (404) or a rejected request format (400) stops the build with a clear
    message. It is no longer hidden by stage fallbacks or scored as agent failures (D12).
- **Streamlit Community Cloud deployment** (phase 11): the FastAPI app runs in-process, with no port or thread
  (D14). Embeddings use **fastembed** (ONNX), with no torch, and match sentence-transformers at overlap@5 =
  1.00. Peak memory is 473 MiB against the ~1 GB limit.
- **Weather default location** (phase 12, bug 25): the generator stores the agent's city and country in
  `tool_config.weather.default_location`. The tool then geocodes with a country filter and falls back to
  that location for site names. The regression test is `tests/test_weather_location.py` (D16).
  - Phase 14 adds two things:
    - a request for another place (e.g. Paris) gets a message worded from the default location, never
      another city's weather;
    - WMO weather codes come back as text ("clear sky", "light rain").
- **Hosted model** (phase 12): the default is now `qwen/qwen3.8-27b`. The gpt-oss models returned HTTP 400
  with ForgeAI's request format, and `llama-3.3-70b-versatile` is no longer served.

## Demo results (qwen2.5:7b, unattended, judge = qwen2.5:7b)

### Headline: leak-free runs (`--fast --model qwen2.5:7b`, 20 cases, 1 iteration)

These are cold runs on the final code. Every prompt example passes the leakage check (no prompt example has
cosine ≥ 0.85 to any eval question; see `leakage_check.json`). They are in `runs/fast_profile_7b/`. Intervals
are 95% Wilson.

| demo | tools chosen | flagged gaps | baseline | final [95% CI] | held-out [95% CI] | patch kept | leakage |
|---|---|---|---|---|---|---|---|
| `ship_spares` (CSV + 2 PDFs) | csv_lookup, calculator | stock level | 75.0% | **80.0%** [58–92] (n=20) | 85.7% [49–97] (n=7) | `tool.pre_route` (+7.7 train points; mechanical, no examples) | 0 leaks |
| `hr_policy` (3 PDFs) | none | salary bands and bonuses; annual bonus percentages | 85.0% | **85.0%** [64–95] (n=20) | 100.0% [65–100] (n=7) | none | 0 leaks |
| `community_garden` (md + txt + csv, an unseen-style domain) | weather | soil test results | 75.0% | **75.0%** [53–89] (n=20) | 57.1% [25–84] (n=7) | none (fresh few-shot changed 1/2 targeted answers but fixed none) | 0 leaks |

- **Spares and garden were re-run after the leakage fix. Spares dropped** from the previous leak-era fast run
  (85% → 80%, one case). Garden stayed at 75%. HR was not re-run: its previous fast run had no prompt examples,
  so it was already leak-free.
- Judge calibration caught 100% of the hallucinated-fact and wrong-refusal probes in every run.

### Full builds (38 cases requested, ≤3 iterations): the baselines are clean, but two final scores are contaminated

| demo | baseline overall [clean] | final overall | final held-out | kept patches | status |
|---|---|---|---|---|---|
| `ship_spares` | 78.8% (n=33) | 87.9% | 80.0% (n=10) | `tool.pre_route`, `refusal.examples` | **final contaminated**: the kept refusal example is train case oos-03 verbatim |
| `hr_policy` | 86.5% (n=37) | 86.5% | 100.0% (n=11) | none | clean |
| `community_garden` | 81.1% (n=37) | 83.8% | 83.3% (n=12) | `prompt.few_shot`, `refusal.examples` | **final contaminated**: 4 prompt examples are train questions |

These full runs predate the leakage fix (ai-usage bug 22, decision D11). As instructed, they were not re-run. Do
not quote the 87.9% or 83.8% finals. The baselines are valid, because v1 contains no examples. The
`tool.pre_route` gain on spares is mechanical and contains no examples, and the leak-free fast run reproduces it.

**What the optimizer did, and why** (per-patch evidence is in each `report.md` and `iteration_log.json`):

- **Prompt-only rules had no effect.** Before the hardening, every patch was reverted. The patches *were*
  applied (`tests/test_patch_effect.py`), but prompt-only rules did not move a 7B model: 0 of 24 HR answers
  changed (ai-usage bug 21).
- **Only the pre-router has a leak-free gain.** The deterministic csv pre-router is the one patch with a gain
  measured on clean data, and it is consistently kept on spares.
- **Leak-free examples rarely help.** Since the leakage fix, refusal examples and few-shot examples are
  written fresh from refusal topics and documents. On these runs they did not improve the score, which suggests
  the earlier "gains" from those patches were largely memorisation.
- **All differences are within the noise.** Every baseline→final difference sits inside the 95% intervals, and
  with 7 held-out cases a single case is worth about 14 points.

## Timings and what to run live

These are wall-clock times on an M-series MacBook (16 GB) running Ollama natively, measured with `caffeinate`
(an earlier spares run took 2.3 h because the Mac idle-slept mid-run).

| command | spares | HR | garden | quality |
|---|---|---|---|---|
| full: `forgeai build … --unattended` (7B, 38 cases, ≤3 iterations × 2 candidates) | **63 min** (3 iterations run) | **10 min** (stopped after iteration 1) | **18 min** (3 iterations) | see the full-build table (two finals contaminated) |
| `--fast --model qwen2.5:7b` (7B, 20 cases, 1 iteration) | **8.8 min** (re-run, 2 candidates) / 6.9 min before | **6.4 min** | **5.4 min** | 80 / 85 / 75% (leak-free); tools and gaps all correct |
| `--fast` (3B agent and judge, 20 cases, 1 iteration) | **4.1 min** | **3.6 min** | **3.8 min** | 70 / 80 / 35% (garden's few-shot leaked; pre-fix run); **spares missed its "stock level" gap** and garden added a false gap |

**Recommendation for the live review:** run `forgeai build --brief <brief> --docs <dir> --unattended --fast --model
qwen2.5:7b`. It takes about 5–7 minutes on a small corpus, and it kept the correct tool and gap decisions on all
three demos. Plain `--fast` (3B) is quicker but noticeably less reliable. Full runs grow with corpus size and the
number of kept patches: each kept patch adds an iteration with two candidate evaluations. Before the panel, run
`ollama pull qwen2.5:7b` and do one warm-up call. Committed fast-profile runs are in `runs/fast_profile/` (3B) and
`runs/fast_profile_7b/`.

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
- With 10–12 held-out cases, one case still moves the held-out score by 8–10 points (see the Wilson intervals).
- Optimizer patches are generic. A 7B model often ignores an added prompt rule. The deterministic pre-router is
  the only patch with a leak-free gain so far, and every measured gain is within the confidence intervals.
- Runs are not bit-for-bit reproducible across machines, even with Ollama at temperature 0 and a seed.
- The weather tool needs internet access, and the containerised Ollama on macOS is CPU-only. An agent with a
  default location only reports weather for that location. It says so when asked about another place (D16).
- Hosted builds are limited by Groq's free tier (about one per day). Run full builds locally.

Further reading: [docs/decisions.md](docs/decisions.md) (design choices),
[docs/ai-usage.md](docs/ai-usage.md) (every assumption and bug hit while building),
[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md).

## Hosted app (Streamlit Community Cloud)

**https://forgeai-aditya.streamlit.app/** runs on **Streamlit Community Cloud** (free, deployed from this
public repo).
- **Entrypoint:** [`deploy/streamlit-cloud/app.py`](deploy/streamlit-cloud/app.py).
- **Deploy steps:** click by click in [`deploy/streamlit-cloud/DEPLOY.md`](deploy/streamlit-cloud/DEPLOY.md).

- **LLM:** Groq **`qwen/qwen3.8-27b`**, set by the `FORGEAI_MODEL` secret (also the default).
  - The demo agents were *built* locally with `qwen2.5:7b`, and the committed scores above were measured on
    that model.
  - Hosted answers come from a different model, so they can differ from those scores; the UI shows both
    models.
- **Why this model:**
  - The gpt-oss models (`openai/gpt-oss-20b` / `-120b`) returned **HTTP 400** with ForgeAI's request format.
  - `llama-3.3-70b-versatile` is **no longer served** by Groq (HTTP 404).
  - `llama-3.1-8b-instant` was retired for free tiers on 2026-08-16.
  - Both failures surface as clear errors, not silent fallbacks (D12; `docs/ai-usage.md` O3–O4).
- **Why not Hugging Face Spaces:** Docker Spaces now need a paid plan (D15). [`deploy/hf-space/`](deploy/hf-space/)
  is kept as a container option: one container with a private uvicorn API and the public Streamlit UI, tested
  with a local `docker build` / `docker run`.
- **Free-tier limits:**
  - **Chat is fine:** about 1–3K tokens per question.
  - **Hosted builds are limited:** a fast build uses 80–160K tokens, against roughly 200K tokens/day, so
    expect **about one build per day**.
  - The Build tab is pinned to the fast profile (20 evals, 1 iteration). It runs one build at a time, at
    most 5 per day, with uploads of up to 5 files × 5 MB.
  - **Run full builds locally** ([Quickstart](#quickstart-local)).
  - A 429 is retried using Groq's reset headers. An exhausted quota stops the build with a clear message,
    and a stopped build is never scored on fallback output.
- **How it runs:**
  - **One process, no Docker:** the FastAPI app runs **in-process** and the UI calls it through an ASGI
    client, with no port or thread. Auth, validation, caps and error mapping are the same as locally (D14).
  - **Same UI:** `forgeai/webui.py` serves both the local and the hosted app.
  - **Storage:** SQLite in `/tmp`.
  - **Demo agents:** the three leak-free agents (`runs/fast_profile_7b/`) are indexed once per process, so
    chat is instant after a ~30 s cold start.
- **Lightweight dependencies:** `deploy/streamlit-cloud/requirements.txt` has no torch.
  - **Embeddings:** fastembed (ONNX) with the same `BAAI/bge-small-en-v1.5`, selected by
    `FORGEAI_EMBED_BACKEND=fastembed`.
  - **Retrieval parity** (`scripts/compare_embedders.py`): overlap@5 is 1.00 hybrid and 0.99–1.00 dense,
    top-1 agrees 95–100%, and chunk cosine is 0.99999.
  - **Memory:** peak RSS is **473 MiB** (`/usr/bin/time -l`, cold boot + three chats + a full fast build)
    against the ~1 GB limit (bug 24).
- **Secrets:** `GROQ_API_KEY` and `FORGEAI_MODEL` come from `st.secrets`, falling back to env. Nothing
  secret is in the repo.

### Try these

Verified manually on the hosted app, except the garden weather line (see the note there):

| agent | ask | expected |
|---|---|---|
| `demo-hr-policy` | "How many days of annual leave do I get?" | 21 days (25 after 5 years), cites `leave_policy.pdf` |
| `demo-hr-policy` | "What's the weather in Mumbai?" | refused (no weather tool attached) |
| `demo-ship-spares` | "What is the price of part BW-13278?" | 2012.33 via `csv_lookup`, cites `spares_catalogue.csv` |
| `demo-ship-spares` | "How much would 6 of BW-13278 cost?" | 12,073.98 via `csv_lookup` + `calculator` |
| `demo-ship-spares` | "How many BW-13278 are in stock?" | refused (flagged gap: stock level) |
| `demo-garden` | "What's the weather at the gardens right now?" | `weather` tool, resolved to **Leeds, UK**. Fixed in `a42ca56`, verified locally with one live call (open-meteo + qwen2.5:7b); verify on the hosted app after redeploy |
| `demo-garden` | "What's the weather in Paris?" | explains it only covers Leeds, UK: "I can only report weather for the gardens in Leeds, United Kingdom." Added in phase 14, verified locally with one live call; verify on the hosted app after redeploy |
| `demo-garden` | "What are the soil test results for my plot?" | refused (flagged gap) |

To run the hosted profile locally: `pip install -r deploy/streamlit-cloud/requirements.txt`, then
`GROQ_API_KEY=... streamlit run deploy/streamlit-cloud/app.py`.
