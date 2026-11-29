# Design decisions

Each entry lists the options considered, the choice made and the trade-off.

## D1: One LLM client with constrained JSON + validation + retry
- **Options:** (a) free-text parsing; (b) Ollama `format="json"`; (c) Ollama JSON-*schema* constrained decoding
  plus Pydantic validation plus retry with the error fed back.
- **Choice:** (c). Every call goes through `forgeai/llm/client.py`.
- **Trade-off:** constrained decoding guarantees syntax, not semantics. A field with a default is optional in the
  grammar, and the model then returns `{}` (bug 2). LLM-facing output models therefore have no defaults. Retries
  cost tokens, but usage tracks them (`json_retries`).

## D2: Hybrid retrieval with weighted RRF; `min_score` on dense cosine
- **Options:** dense only; score-weighted sum; reciprocal rank fusion (RRF).
- **Choice:** FAISS (inner product on normalised bge-small vectors) plus BM25, fused by weighted RRF (k=60).
- **Why:** BM25 and cosine scores are on incomparable scales, but ranks are comparable. BM25 rescues exact
  identifiers (part numbers, clause ids) that dense embeddings blur. `min_score` filters on cosine because that
  scale is interpretable. A BM25 top-3 hit survives the filter so that exact-id lookups are never dropped.
- **Trade-off:** RRF ignores score margins. The weights are tunable by the optimizer.

## D3: Hand-rolled JSON tool protocol (no native function calling)
- **Choice:** each step returns `{"action": "call_tool"|"answer", ...}`, with at most 3 tool steps, then a
  forced final answer.
- **Why:** this works the same on qwen2.5:3b/7b via Ollama and on any OpenAI-compatible host. Every step is
  visible in `tool_calls`.
- **Safeguards:** undeclared args are dropped (constrained decoding invents keys), repeated identical calls stop
  the loop, tool exceptions become observations, and nothing crashes the agent.

## D4: `expected_sources` are document names; chunk evidence is kept separately
- The optimizer may re-chunk (chunk_size/overlap), which renumbers chunk ids. Doc-level expected sources keep the
  frozen eval set valid across iterations. `evidence_chunk_ids` keeps the generation-time chunk for audit, and
  key facts are validated against that chunk's text.

## D5: The LLM proposes tools; a deterministic filter decides
- A tool is attached only if (a) its capability is among the canonicalised requirements and (b) there is
  independent evidence: a CSV in the folder for `csv_lookup`, or intent keywords in the human-authored brief or
  clarification answers for calculator, weather and date.
- The LLM's own capability list is not sufficient evidence, because small models over-claim. Every rejection is
  logged with a reason in `tool_selection.json`. Test: `tests/test_tool_filter.py` (HR ⇒ no weather).

## D6: Groundability = similarity veto + deterministic schema/tool rules + LLM verdict with downgrades
- Order: column match → tool match → similarity veto (< low) → LLM verdict. Two downgrades follow: SUPPORTED with
  no valid evidence ids becomes PARTIAL, and SUPPORTED below the high threshold becomes PARTIAL.
- UNSUPPORTED topics are removed from must-answer and become refusal topics plus `flagged_gaps`, so they are
  never kept silently.
- Tools are selected *before* the guard, because a computed topic ("order totals") is grounded by a tool, not
  by text.

## D7: System prompt = LLM persona + deterministic scaffold
- The LLM writes only the persona paragraph. Scope, refusal topics and base rules come from a versioned template
  (`prompts/generator/system_prompt.md`).
- **Why:** the optimizer can make *targeted* patches (append a rule under `### Rules`, add refusal examples)
  instead of regenerating, and the diffs stay readable.
- Persona sentences that advertise rejected tools are stripped deterministically.

## D8: The refusal template is configuration, not a prompt
- `output_contract.refusal_template` is a user-facing string stored in the agent definition, and the judge's
  refusal regex also recognises it. It is generated in code from the scope because it is data that the prompt
  files reference via `{{refusal_template}}`.

## D9: LLM judge = per-fact checklist; deterministic checks veto it; a narrow verbatim rescue
- **Rule:** the judge prompt (`judge/grade` v3) returns one required boolean per reference fact plus
  `contradiction` and `unsure`, and the verdict is computed in code. A fact the LLM marks "not stated" still counts
  if its normalised text appears verbatim in the answer with no negation within 3 words. Any contradiction gives
  "no". Deterministic vetoes always win. Rescues are counted as judge disagreements and shown in the report.
- **Evidence:** calibration and demo cases where qwen2.5:7b failed correct answers (the HR "8 hours or more" case
  and the spares "10-day discount / 30-day term" case). It also dropped facts from a free-form list.
- **Options rejected:**
  - Trusting the LLM verdict as is: false negatives would drive the optimizer to "fix" correct behaviour.
  - Letting full deterministic coverage override any LLM "no": a negated answer ("premium economy is *not*
    allowed") contains the fact string.
  - One LLM call per fact: 2-3× the judge cost.

## D10: Mechanical patches before prompt patches; 2 candidates per iteration
- **Evidence:** bug 21. A 7B model's answers were invariant to added rules (0/24 changed on HR).
- **Choice:** first change things the model cannot ignore: retrieval config, the deterministic csv pre-router,
  post-hoc removal of ungrounded sentences, min_score (which makes refusals deterministic when no context
  survives), and few-shot exemplars from passing *train* answers. Each iteration evaluates up to 2 candidates for
  different failure classes on train only, keeps the best only if it beats the current train score, and then
  evaluates held-out for reporting.
- **Trade-off:** the pre-router and stripping are less "intelligent" but auditable, and they work on small models.
  Few-shot exemplars are train answers, so they could overfit train, which is exactly what the held-out split
  measures. Two candidates double the evaluation cost per iteration. To compensate, candidates are scored on
  train only.

## D11: Prompt examples are written fresh and checked for leakage
- **Problem:** in phase 8, `refusal.examples` copied the failing *train* question into the prompt, and
  `prompt.few_shot` copied passing *train* questions and answers. That is evaluating on data the prompt contains,
  so any gain on those cases is memorisation.
- **Choice:**
  - Refusal examples are written by the LLM from the definition's refusal topics, in fresh wording
    (`prompts/critic/refusal_examples.md`).
  - Few-shot examples are fresh Q/A pairs written from document chunks (`prompts/critic/few_shot_example.md`).
    Chunks that no eval case uses as evidence are preferred, and each answer must be fully grounded in its chunk.
  - Every candidate example is dropped if its question is an exact match or has cosine ≥ 0.85 to *any* eval
    question, train or held-out (`optimizer/examples.py`).
  - Any patch whose definition still fails `leakage_check` is rejected before evaluation.
  - The final definition is checked again, `leakage_check.json` is written, and the build fails if it leaks.
- **Trade-off:** fresh examples are less targeted than the failing case itself, so these patches will help
  less, and that is the honest measurement. Cosine 0.85 on bge-small catches paraphrases while leaving
  same-topic but different questions alone. The threshold is a judgement call, and both the threshold and the
  maximum observed cosine are printed in every report.

## D12: Provider-wide failures bypass the per-stage fallbacks
- **Problem:** every LLM stage catches `LLMError` and falls back to something deterministic. That is right for one
  bad generation and wrong when *no* call can succeed. In the hosted container, a dummy Groq key produced a build
  with `status=succeeded` and a 0% scorecard, and chat showed a polite refusal.
- **Choice:**
  - `ProviderFatalError` (a `RuntimeError`, deliberately *not* an `LLMError`) has two subclasses:
    - `RateLimitError`: 429 after retries, or a provider-requested wait above `FORGEAI_RATE_LIMIT_MAX_WAIT`;
    - `ProviderConfigError`: 401/403/404, i.e. a bad key, no access or a retired model.
  - `LLMClient` re-raises them unwrapped, the eval harness re-raises instead of recording a failed case, and the
    API maps them to 429 and 502. A build that hits one ends as `failed`, with the provider's message.
- **429 handling:** use the provider's own reset hints (`Retry-After`, `x-ratelimit-reset-*`), otherwise
  exponential backoff with jitter, up to 5 retries.
- **Trade-off:**
  - Builds become all-or-nothing on provider health: there is no partial build when the quota runs out
    halfway. A partial build would have been scored on fallback output, which is worse than no score.
  - Transient 5xx are still retried and then surface as an ordinary `LLMError`, so a single flaky call can
    still fall back.

## D13: Hosted demo on HF Spaces: one container, Groq, forced fast profile
- **Choice:** one Docker Space runs uvicorn on 127.0.0.1 and Streamlit on 7860 (`deploy/hf-space/`).
  - The UI only calls the API, exactly as it does locally, and uses a server-side key that never reaches the
    browser.
  - Storage is SQLite, not Postgres: one process with a single build worker, and a free Space has no managed
    database.
  - bge-small is baked into the image, and `HF_HUB_OFFLINE=1` keeps cold starts at about 3 s locally.
  - The three leak-free demo agents are registered at startup by `forgeai.api.seed`, which re-points their
    definition at the serving model, and their indexes are preloaded.
- **Model (superseded in phase 12 by `qwen/qwen3.8-27b`, see `docs/ai-usage.md` O4):** `openai/gpt-oss-20b`. Groq retired `llama-3.1-8b-instant` for free and developer tiers on
  2026-08-16, and no Llama or Qwen 8B-class model remains there. gpt-oss-20b is the named replacement and the
  fastest production chat model. It uses `reasoning_effort: low` (`FORGEAI_OPENAI_EXTRA_BODY`).
- **JSON mode:** `json_object` mode only guarantees *some* JSON, so the schema is stated up front
  (`prompts/llm/json_schema_hint.md`). Groq's `json_validate_failed` 400 feeds the normal validate-and-retry
  loop.
- **Trade-off:**
  - The bundled agents' scores were measured on qwen2.5:7b, not on the model serving them, and the UI says so.
  - On the free tier (8K TPM, 200K TPD) a fast build of 80–160K tokens is about one per day. Hence the forced
    fast profile, one active build, a cap of 5 per day, and explicit rate-limit messages.
  - XSRF is disabled in Streamlit because Spaces embed the app cross-origin. The API it fronts is private.


## D14: Streamlit Community Cloud: the API runs in-process through an ASGI client, not uvicorn in a thread
- **Context:** Community Cloud runs exactly one `streamlit run` process from the repo root, with about 1 GB of
  RAM, no Docker and no second service. The UI must still reach the API.
- **Options considered:**
  1. **uvicorn in a background thread on 127.0.0.1.** This needs a free port. Signal handlers only install
     from the main thread, so it needs workarounds. Streamlit re-executes the script on every interaction
     and hot-reloads on every git push (`server.runOnSave` is forced on). The server therefore has to be
     guarded with `st.cache_resource`, a reload can leave an orphaned server still holding the port, and a
     server that dies leaves a UI pointing at nothing. Nothing in the Cloud docs promises loopback ports.
  2. **Call the core functions directly.** This is robust, but the UI would need a second code path that
     bypasses auth, validation, upload limits, the 429/502 mapping and the build queue. Those are exactly the
     behaviours the hosted demo depends on.
  3. **Chosen: the same FastAPI app, driven in-process** (`forgeai/api/inprocess.py`, Starlette's
     `TestClient`).
- **What the chosen option gives:**
  - Every UI request goes through the real ASGI stack: bearer auth, form and size validation, the forced
    fast profile, the one-build-at-a-time and daily caps, and the exception handlers.
  - There is no socket, port or server lifecycle to manage.
  - The app and its single build-worker thread are created once per process in `st.cache_resource`, so a
    background build keeps running across reruns and across visitors.
  - The UI code is shared (`forgeai/webui.py`): the local `ui/app.py` passes an httpx client factory and the
    Cloud entrypoint passes the in-process one.
- **Trade-off:**
  - `TestClient` is named for tests. It is used here only as a thin, public ASGI-to-httpx bridge (with
    `httpx2` installed, as Starlette now recommends), and it starts a short-lived event-loop portal per
    request. That costs about a millisecond, which is negligible next to an LLM call.
  - The API isn't reachable from outside the process, which is a feature on a public demo.
  - Builds share the process with the UI. That is why the build caps and the embedding memory fix
    (bug 24) matter.

## D15: The Hugging Face Space attempt was dropped (Docker Spaces now need a paid plan)
- **Phase 10** built a working Docker Space (`deploy/hf-space/`). It was tested locally with
  `docker build` and `docker run`.
- **Why it was dropped:** before deploying, the user found that HF Spaces with the Docker SDK are now behind
  a paid plan, so the Space was never deployed.
- **What stays:** the folder is kept as a ready Docker deployment for any host that runs containers (a paid
  Space, Render, Fly). The provider-error handling it led to (D12, bug 23) applies everywhere.
- **Replacement:** Streamlit Community Cloud (D14). It is free, deploys from the public GitHub repo and has
  no Docker, so the stack had to fit in one lightweight process. That meant fastembed in place of torch
  (bug 24) and the in-process API.

## D16: The weather tool's location comes from the agent definition, and the tool overrides the model
- **Context:** demo-garden called `weather("Greenfield")` (the organisation's name) and got Greenfield, USA,
  although the brief puts the gardens in Leeds. The model picks the argument, and a geocoder resolves any
  bare name to *some* town.
- **Decision:**
  - At generation time, when `weather` is granted, `generator/location` (LLM) extracts the users' city and
    country into `tool_config.weather.default_location`. A deterministic check keeps it only if the city
    literally appears in the brief, requirements or docs. The country may be inferred (briefs say "Leeds",
    not "Leeds, UK").
  - In the tool:
    - a vague argument ("here", "the site") uses the default;
    - geocoding always filters by country (`countryCode`, plus a name/initials/region match on the results);
    - when the resolved city or country differs from the default, the default is used, a warning is logged,
      and the result gets a `location_fallback` flag.
  - The runner shows the model the default location in the tool list. A deterministic answer post-check also
    makes sure the answer names the resolved `location`: it replaces the echoed requested name, or appends
    "(Location: …)".
- **Why override instead of trust:** the deployed agent serves one site. A wrong-country answer is worse than
  not answering a question about another city. Agents without a default location keep the old behaviour, plus
  "City, Country" parsing.
- **Why the rejected place is not in the tool result:** in a live check, qwen2.5:7b echoed "Greenfield, Wales"
  from a detailed fallback message, so that detail goes to the log only.
- **Trade-off:** an agent with a default location can't report weather for anywhere else.
  - **Phase 12:** "Paris, France" silently returned Leeds.
  - **Phase 14:** a request that geocodes to a *different real place* returns `out_of_area` with a message
    worded from `default_location` (`site` + city + country, e.g. "I can only report weather for the gardens
    in Leeds, United Kingdom.").
  - The runner uses that message as the answer, so the model can neither refuse with the generic template
    nor invent the weather.
  - Vague phrases ("here", "the gardens") and words from the agent's own name ("Greenfield") still mean the
    default location.
  - Names the geocoder cannot find still fall back to the default, with a logged warning.
- **Weather codes (phase 14):** `weather_code` is mapped to its WMO description (`conditions`). Unknown codes
  become "unknown conditions", so the model never has to interpret the number.
