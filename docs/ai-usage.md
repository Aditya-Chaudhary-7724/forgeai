# AI usage log

This project was built with an AI coding assistant. This file records every
**uncertain assumption** made during the build and every **bug / failing test**
hit, with how it was fixed, so a human reviewer can verify each one.

## Assumptions to verify

| # | Assumption | Where | How to verify |
|---|-----------|-------|---------------|
| A1 | Chunk sizes are measured in **words** (not tokenizer tokens); ~0.75 words/token is close enough for budgeting a 8k context. | `forgeai/rag/chunker.py` | Inspect `runs/*/agent_definition.yaml` retrieval block vs prompt token counts in `usage.json`. |
| A2 | `expected_sources` in evals are **document file names**, not chunk ids, so evals stay valid when the optimizer re-chunks. Chunk-level evidence is kept separately in `evidence_chunk_ids`. | `forgeai/schemas/evals.py` | Design note D4 in `docs/decisions.md`. |
| A3 | bge-small cosine similarities: relevant passages ≈ 0.6–0.8, unrelated ≈ 0.3–0.45 (observed on the fixture corpus). Thresholds (`min_score`, groundability) are derived from that. | `forgeai/intake/groundability.py`, `forgeai/schemas/agent.py` | Smoke run output in this file (Phase 1) and `runs/*/groundability.json` similarity values. |
| A4 | Ollama is run with `num_ctx=8192` because the default context silently truncates long RAG prompts. | `forgeai/llm/backends.py` | `FORGEAI_NUM_CTX` in `.env.example`. |

## Bugs and failing tests hit during the build

### Bug 1: segfault (exit 139) when faiss is imported before torch (macOS arm64)
- **Symptom:** the first real-model smoke test crashed with no Python traceback; `faulthandler`
  pointed inside `torch.nn.functional.embedding`.
- **Diagnosis:** a minimal repro showed that importing faiss and then sentence-transformers crashes, while the
  reverse order works. Both libraries bundle an OpenMP runtime.
- **Fix:** `HybridIndex` imports faiss lazily, after the embedder has run, and `SentenceTransformerEmbedder` imports
  torch in its constructor. As an extra safeguard `OMP_NUM_THREADS` defaults to 1 in `forgeai/__init__.py`.
- **Verify:** `python -c "import forgeai.rag"` and then any `forgeai chat` run.

### Bug 2: model returned `{}` / an empty answer
- **Symptom:** "How many sick days do I get?" came back as a refusal with note "empty answer replaced".
- **Cause:** the LLM output schema had default values, so Ollama's structured-output grammar did not *require* the
  keys and the model emitted an empty object.
- **Fix:** LLM-facing output models (`AnswerOut`, `StepOut`) have **no defaults**, so every key is required.

### Bug 3: invented tool arguments
- **Symptom:** the calculator received keys such as `toolbench_rapid_prompting`.
- **Cause:** `args` is a free-form object in the JSON schema, so constrained decoding hallucinated keys.
- **Fix:** the runner drops undeclared args (and logs a note) before strict validation.

### Bug 4: citation copied from the prompt example
- **Symptom:** the agent cited `policy.pdf#3`, which was the example id in the prompt.
- **Fix:** the prompt now says "the exact ids shown after `chunk id:`". The runner always dropped invented ids;
  the prompt change stops the model producing them.

### Test fix: calculator "never uses eval" test was a string search
- It matched the docstring "Never uses eval()". It was replaced with an AST walk that checks for calls to `eval`,
  `exec`, `compile` and `__import__`.

### Bug 5: groundability guard was too strict on tables and on computed topics
- **Symptom (real qwen2.5:7b, fixture corpus):** "supplier information" was marked UNSUPPORTED even though the CSV
  has a `supplier` column, and "order totals for spare parts" was marked UNSUPPORTED although a calculator over
  `unit_price` answers it. Telling the LLM about the tools in the prompt did not change its verdict.
- **Fix:** two deterministic rules run before the LLM verdict. `column_match`: a topic token matches a non-id CSV
  column. `tool_match`: the topic matches an attached tool's intent pattern and the docs contain the inputs.
  Tool selection now runs **before** groundability so the guard knows which tools exist.
- **Follow-up bug:** the first column match was too loose ("spare parts prices" matched the id column `part_no`
  through "part"). Id columns are now excluded. Tests: `test_groundability_column_match`, `test_groundability_tool_match`.
- **Assumption A5 (verify):** the qwen2.5:7b groundability verdict is reliable for prose but not for tables. This
  was seen on the fixture corpus. Check the demo runs' `groundability.json` `decided_by` fields.

### Bug 6: the persona copied the organisation name from the prompt example
- **Symptom:** the generated persona said "Acme Shipping", which appeared only in the prompt's example.
- **Fix:** the example now uses `<placeholders>` and says "never invent organisation names". The deterministic
  check also prepends the template lead when the persona does not start with "You ...".

### Bug 7: "adjacent" out-of-scope eval cases were actually answerable (mislabelled evals)
- **Symptom (real run, fixture corpus):** 3 of 4 "adjacent" out-of-scope questions, e.g. "How do I apply for
  annual leave and what are the deadlines?", were answered correctly by the agent but scored as failures.
- **Cause:** the LLM was asked for questions "not answered by the documents" and did not respect that. The
  0.8 cosine filter was too permissive.
- **Fix:** the cosine filter is lowered to 0.75, and a second gate runs the groundability check on every adjacent
  question. Anything not UNSUPPORTED is dropped and logged in `evalset.dropped`. A labelling bug would otherwise
  show up as a fake agent failure, and the optimizer would then "fix" correct behaviour.

### Bug 8: groundedness false negative from inflections
- "The threshold value for declaring gifts…" vs "must declare any gift…" had lexical containment 0.5 and failed.
- **Fix:** light suffix stemming in `token_containment`. Numbers are never stemmed.

### Bug 9: decimal normalisation
- `1261.50` (agent) vs `1261.5` (computed key fact) did not match, and the number check called the answer
  ungrounded. **Fix:** `normalize` strips trailing decimal zeros. Test: `test_decimal_and_stem_normalisation`.

### Bug 10: the required-tool veto was unfair when retrieval already had the row
- The agent answered a CSV lookup correctly from the retrieved table chunk without calling `csv_lookup` and was
  vetoed. **Decision:** the veto now applies only when the answer is not fully correct and grounded. Mental
  arithmetic is still caught, because the computed number is absent from the context (strict number check).

### Bug 11: `current_date` attached because of "expense claim deadlines"
- The offline e2e build attached `current_date` because "deadline" was a date-intent keyword. A policy deadline
  ("within 30 days") needs no clock. **Fix:** "deadline", "expiry" and "due date" were removed from the date intent
  pattern. Test: `test_policy_deadlines_do_not_imply_date_tool`.

### Observation O1: first real eval run (fixture corpus, qwen2.5:7b)
- Judge calibration: hallucinated-fact catch rate 1.0, wrong-refusal 1.0, known-good pass rate 1.0. The LLM-only
  hallucination catch rate was also 1.0 on these easy probes.
- 24 cases were generated in 38 s and evaluated in 121 s on an M-series Mac with 16 GB.

### Verification V1: docker compose (2026-11-27)
- `docker compose up` brought up postgres (healthy), ollama (healthy), ollama-pull (pulled `qwen2.5:0.5b` for the
  test) and api (healthy). Alembic migrated Postgres to `0001_initial`.
- A real build was then submitted through `POST /builds`, with the containerised API pointed at the host's Ollama
  (`OLLAMA_HOST=http://host.docker.internal:11434`, qwen2.5:3b). It succeeded. Chat returned 200, eval 201, and
  Postgres held 1 build, 1 iteration, 43 eval_result rows and 32 change_log rows.
- **Assumption A6:** containerised Ollama on macOS has no Metal GPU and is far slower. The compose file documents
  the host-Ollama override. On Linux with a GPU you would add the GPU device reservation to the `ollama` service.
- **Observation:** with qwen2.5:3b the build scored 55% overall and *wrongly* flagged "sick leave entitlement"
  as unsupported. This is why the 3b model is used only for quick dev runs and the demos use 7b.
- Compose requires `FORGEAI_API_KEY` even for `docker compose build` (`${FORGEAI_API_KEY:?}`). This is intended:
  the API must never start without a key.

### Bug 12: the groundability guard was bypassed by "pre-emptive refusal" (HR demo, real model)
- **Symptom:** the HR brief deliberately asks for "the salary band and annual bonus percentage for each job grade".
  The requirements LLM put "specific salary amounts" into **must_refuse** on its own, influenced by its own
  unattended default answer "the documents do not provide salary bands". The guard never saw the topic and the
  report showed "no flagged gaps". The outcome (refuse) was right, but the gap was hidden, and that is exactly
  what the guard exists to prevent.
- **Second symptom:** an 8-topic cap kept only the LLM's fine-grained leave and travel topics and silently dropped
  every code-of-conduct topic.
- **Fix:** a new extractive prompt `intake/brief_topics` lists the topics the *brief* requests, using the brief
  alone. `merge_requested_topics` puts them first in must_answer and removes near-duplicates from must_refuse
  (logged as an assumption), so the guard decides. The cap was raised to 14 and applies after the brief topics.
- **Result:** 14 topics checked, and "salary bands and bonuses" plus "annual bonus percentages" are flagged
  UNSUPPORTED. Test: `test_requested_topic_cannot_be_preemptively_refused`.

### Bug 13: LLM judge false negative on a correct answer (found by judge calibration)
- **HR run 1** (before this fix): overall 83.3% (train 83.3%, test 83.3%). Calibration showed a known-good pass
  rate of 0.75. The failing probe and the real case ans-03 were the same judge error: it listed the fact as
  supported with no contradiction but returned "no", reasoning that a 10-hour flight falls outside
  "8 hours or more".
- **Fix:** the narrow override in decision D9, plus a test (`test_self_inconsistent_llm_no_is_overridden_but_contradiction_is_not`).
  The HR demo was re-run, and run 1 was discarded because its scores came from the buggy judge.
- **Other HR run-1 failures (kept as genuine and reported):** an "ambiguous" rephrasing that changed the
  question into an opinion question; an answer about the disciplinary process to an "individual case" question;
  an adjacent question about confidentiality that the docs partly cover.

### Bug 14: an answer-style requirement was extracted as a topic, causing a false gap (spares demo)
- **Symptom:** "say which document or catalogue entry an answer comes from" became the topic "document reference",
  which groundability flagged as UNSUPPORTED.
- **Fix:** `intake/brief_topics` v2 excludes style and behaviour requirements (citing, tone, precision, format).
  The run was aborted and redone.

### Bug 15: a fully cached rerun reported 0 s LLM latency and 0.1 min wall time
- The HR rerun after the judge fix hit the disk cache for all 133 calls. Temperature 0 and a fixed seed make it
  deterministic, which is good, but the spend table was misleading.
- **Fix:** cached calls now carry their original latency as `cached_latency_s` (shown separately), and the report
  warns when calls were served from the cache. **The final demo runs were executed cold (`FORGEAI_LLM_CACHE=0`)**,
  so their wall time and latency are real. `forgeai report --run <dir>` re-renders a report from artifacts.

### Bug 16: the LLM's own unattended defaults counted as "evidence" for tools (spares demo)
- **Symptom:** the procurement agent got `current_date`. The evidence was the unattended default answer "Yes, the
  assistant should be able to provide answers based on the current date or live data". The LLM wrote that answer
  to a question it had generated itself.
- **Fix:** only the brief and answers a *human* typed count as evidence (`tool_filter._evidence_text`). The old
  test asserted the opposite and was rewritten (`test_llm_default_answers_are_not_evidence_but_human_answers_are`).
  The spares demo was re-run.

### Bug 17: a correct tool answer was scored "ungrounded"
- **Symptom:** "Today's date is 2026-11-27." with the `current_date` result `{"date": "2026-11-27"}` scored
  groundedness 0. "today's" tokenised to `today` + `s`, and neither token is in the tool JSON.
- **Fix:** single-character tokens are ignored in containment, and the question's wording counts as lexical
  context. Numbers must still come from the context or the question. Test:
  `test_tool_answer_restating_question_is_grounded`.
- All three demos were restarted so they run on identical, final code.

### Bug 18: the LLM judge failed correct multi-number answers and skipped facts in its checklist
- **Symptom (spares demo):** two correct answers failed. "2% early-payment discount within 10 days … otherwise
  net 30 days" was judged "no" because the judge confused the 10-day window with the 30-day term. The D9
  override did not apply, because the LLM listed only one of the two facts as supported.
- **First attempt:** a free-form checklist `{"facts": [{"fact", "stated"}]}`. The model returned only the
  *first* fact. Score: 4/6 on a hand-made probe set (2 correct multi-fact answers, 1 correct conditional answer,
  1 negation, 2 wrong numbers).
- **Fix:**
  - The schema is built per call with one *required* boolean per fact (`fact_1..fact_N`), and the verdict is
    derived in code.
  - A fact the LLM misses still counts if it appears **verbatim** in the answer with no negation word within
    3 words.
  - The contradiction flag vetoes.
- **Regression caught while fixing:** without the negation guard, "Premium economy is **not** allowed" passed.
  The guard brought the probe set to 6/6. Tests: `test_per_fact_judge_verdicts`,
  `test_verbatim_rescue_refuses_negated_facts`, `test_grade_schema_requires_every_fact`. The D9 override was
  removed because this fix covers it.
- All demo runs were redone with this judge.

### Verification V2: Streamlit UI against the live API
- I started uvicorn (fake LLM backend, temp DB) and `streamlit run ui/app.py`, then created a build via
  `POST /builds`.
- Claude-in-Chrome could not reach the local servers (error page on both localhost and 127.0.0.1). I stopped after
  two attempts and verified headlessly with `streamlit.testing.v1.AppTest` instead. The build list, scorecard
  table, rendered report.md, chat (answer + citation `leave_policy.md#1`) and regression eval (metric shown) all
  worked through the HTTP API. **To verify by hand:** run both servers and open http://localhost:8501.

### Bug 19: HR agent got a calculator because the brief says "bonus percentage"
- **Symptom:** in the cold final run the requirements LLM claimed "numeric calculation". The intent regex found
  "percent" inside the *unsupportable* request ("annual bonus percentage"), so the calculator was attached.
- **Fix:** calculator evidence now requires computation verbs (calculate, compute, work out, total, multiply, add
  up, how much would … cost). Mentioning a price, percentage or discount no longer counts. Test:
  `test_mentioning_a_percentage_is_not_a_calculation_request`. HR was re-run.

### Bug 20: false gaps in the community-garden run (the unseen-domain test)
- **Symptoms:** "membership questions" was UNSUPPORTED (sim 0.63) while "membership requirements" was SUPPORTED, and
  "committee member contacts" was UNSUPPORTED (sim 0.70). The docs do say which committee role handles what, but
  not phone or email details, and the LLM read "contacts" literally.
- **Fixes:** `core_topic` removes generic words ("questions", "information", …) before retrieval and the LLM
  verdict. A conflict rule turns an LLM UNSUPPORTED verdict into PARTIAL when similarity ≥ 0.68.
- **Assumption A7 (verify):** 0.68 is **tuned on the three demo corpora**. The true gaps (salary bands, bonus %,
  stock level, soil tests) scored 0.55–0.60 and the false gaps 0.63–0.70. It is a judgement call, and an unseen
  corpus may need it revisited. The trade-off is deliberate: a conflicting signal becomes PARTIAL (the agent
  answers what the docs say and states what they don't cover). It is never silently SUPPORTED, and the report
  lists PARTIAL topics.
- All three demos were re-run.

### Verification V3: stretch features on the real model
- `--tournament` with qwen2.5:3b on the fixture corpus ran end to end. The 3b model's two style variants were
  nearly identical to the generated persona, all three tied at 68.8% train, the pairwise tie-break found no
  agreed winner, and the generated prompt was kept. **Observation:** the tournament only pays off with a model
  that actually varies the style. This is reported as-is.

### Verification V4: fresh clone (2026-11-27)
- `git clone ~/forgeai /tmp/forgeai-fresh` → new Python 3.12 venv → `pip install -r requirements.txt && pip install -e
  ".[dev,ui]"` → `pytest`: **109 passed**.
- From the fresh clone, a cold `forgeai build` on `demos/community_garden` (qwen2.5:7b, `--unattended`) gave exit 0
  and 21 artifacts. It produced *exactly* the committed run's scores (82.6% overall, 76.5% train, 100% held-out),
  the same tool (`weather`) and the same flagged gap (soil test results). At temperature 0 with a fixed seed the
  pipeline was reproducible on this machine.

## Phase 8: hardening

### Bug 21: the optimizer reverted every patch. Root cause, with evidence
- **Were patches applied?** Yes. `tests/test_patch_effect.py` proves that a prompt patch appears in the system
  message the LLM receives, a retrieval patch changes what is retrieved and rebuilds the index on re-chunking, and
  the pre-router and ungrounded-sentence stripping change the response.
- **Did behaviour change?** Mostly not. Comparing `eval_results_baseline.json` with `eval_results_iter1.json` in the
  three committed demo runs:
  - HR (`prompt.answer_when_in_context` + min_score 0.30→0.25): **0/24 answers changed**.
  - Spares (`prompt.completeness_rule`): 3/24 changed, no pass/fail flips.
  - Garden (`prompt.completeness_rule`): 7/23 changed, one case broken.
  - Replaying HR's targeted cases with and without the patch on qwen2.5:7b gave byte-identical answers and
    identical retrieval. At temperature 0, one extra line in a long system prompt does not move a 7B model.
- **A second cause:** several targeted cases were bad eval cases. For example, an "ambiguous" rephrasing came out as
  "Doc say what for Bluewave's office crew?", which no patch should be expected to fix. This is addressed by the
  rephrasing validation below.
- **Fix:**
  - Mechanical patches come first, by failure class:
    - the tool pre-router (deterministic csv_lookup when the question names an id from a CSV id column);
    - post-hoc stripping of ungrounded sentences;
    - min_score up for under-refusal (no context gives a deterministic refusal);
    - few-shot examples drawn from passing train answers;
    - the existing retrieval knobs.
  - Prompt rules are now the last resort.
  - Each iteration evaluates up to 2 candidates for different failure classes on train and keeps the better
    one only on a real gain.
  - Every candidate is recorded with "targeted answers changed / fixed / broke" and a plain-language reason in
    `iteration_log.json` and the report.
- **Real-model check of the pre-router (spares tool cases):** edge-02 changed from a refusal to the correct answer
  "9". The other two cases stayed correct and now call csv_lookup first.

### Change: larger eval sets plus confidence intervals
- The default is now 38 cases, split per category with a ceiling (27%), which gives ≥10 held-out cases.
- Every score in report.md carries a 95% Wilson interval and its n, followed by a noise note.

### Change: edge-case validity
- An ambiguous rephrasing must have embedding similarity ≥ 0.8 to the original *and* still retrieve the original
  evidence chunk in the top 8, otherwise it is dropped as "meaning drift".
- In a multi-doc case, each document's facts must appear in that document's full text, and the question must be
  similar to both passages.

### Audit: why the garden agent gets `weather`
- The brief says: "Members often check whether it is a good day for watering, so it should be able to tell them
  the current weather at the gardens in Leeds." That is an explicit live-weather requirement, so the attachment is
  correct and no change to capability extraction was needed.
- A parametrised test with 3 extra synthetic briefs (museum FAQ → none; coursework deadlines "relative to
  today" → current_date; canteen price list "work out the total" → csv_lookup + calculator) plus the garden
  sentence asserts the exact tool sets. The LLM in this test is worst-case: it claims every capability and
  proposes every tool.

### Observation O2: wall-clock timings and an idle-sleep stall
- The first final spares build took 8,385 s. `build.log` showed one candidate evaluation taking 150 s and later
  ones taking 900–1,500 s, with the process at 0% CPU and Ollama idle. **Cause:** the Mac idle-slept during the
  unattended run (`pmset`: `sleep 1`). It was not a code problem; for example, the embedding cache was only 517
  entries.
- **Fix:** timing runs execute under `caffeinate -dimsu`. A clean re-run of spares took 3,792 s (63 min) and
  reproduced the committed scores **exactly** (87.9% overall, 91.3% train, 80% held-out). The README advises
  `caffeinate` for long runs.
- **Measured (7B unless noted):**
  - full builds: spares 63 min (3 iterations × 2 candidates), HR 10 min, garden 18 min;
  - `--fast --model qwen2.5:7b`: 5.4–6.9 min, with correct tools and gaps on all three demos;
  - `--fast` (3B): 3.6–4.1 min, but spares missed its gap, garden added a false gap and scored 35%.
- **Recommendation:** the panel uses `--fast --model qwen2.5:7b`.

### Phase 8 final results (cold, on final code)
- **Spares:** 78.8% → 87.9%. Kept: `tool.pre_route` (+0.044 train), `refusal.examples` (+0.043). Held-out
  70% → 80% (n=10).
- **HR:** 86.5%, no patch kept. The few-shot candidate produced no train gain.
- **Garden:** 81.1% → 83.8%. Kept: `prompt.few_shot` (+0.04), `refusal.examples` (+0.04). Held-out **fell** from
  91.7% to 83.3% (n=12), as reported.
- All changes are within the 95% Wilson intervals.

## Phase 9: example leakage

### Bug 22: optimizer patches leaked eval questions into the agent prompt
- **Found by review:** `refusal.examples` used the failing train question, and `prompt.few_shot` used passing train
  questions and answers.
- **Audit of the committed runs** with the new `leakage_check`:
  - full spares: 1 leak (refusal example = train case oos-03, cosine 1.0);
  - full garden: 4 leaks (1 refusal example, 3 few-shot = train cases ans-01, ans-03, ans-09);
  - 3B fast garden: 2 leaks;
  - full HR and all three 7B fast runs: clean.
- **Consequence:** the phase-8 *final* scores for full spares (87.9%) and full garden (83.8%) are contaminated:
  their kept patches put train questions in the prompt. Their *baselines* (78.8% and 81.1%) are clean, because v1
  has no examples. As instructed, the full builds were not re-run; the README marks those numbers as contaminated.
- **Fix:** decision D11. Tests are in `tests/test_leakage.py`: exact and paraphrase detection on train and held-out
  cases, adversarial "LLMs" that echo eval questions back, and an end-to-end check that the final definition
  passes.

### Phase 9 results (`--fast --model qwen2.5:7b`, cold, caffeinate, leak-free)
- **Garden:** 75.0%, unchanged. The fresh few-shot candidate changed 1/2 targeted answers and fixed none, so it
  was reverted. 0 prompt examples, 0 leaks. Took 5.4 min.
- **Spares:** 75.0% → 80.0%. `tool.pre_route` was kept (+0.077 train); the min_score candidate had no effect.
  0 leaks. Took 8.8 min. This is **lower** than the earlier leak-era 7B fast run (85%): one case, within noise.
- Full builds were not re-run, as instructed. The README marks the contaminated full finals (spares, garden).

## Phase 10: Hugging Face Space deployment

### Observation O3: the requested Groq model no longer exists on the free tier
- **Request:** default to a Llama or Qwen 8B-class instant model.
- **What Groq's docs say on 2026-11-28:**
  - The deprecations page retired `llama-3.1-8b-instant` (and `llama-3.3-70b-versatile`) for free and
    developer tiers on 2026-08-16, and recommends `openai/gpt-oss-20b`.
  - The models page still lists llama-3.1-8b-instant, but under an "Enterprise" tier with ContactSales pricing.
  - The only Qwen model is `qwen/qwen3.8-27b`, a Preview model at about 10× the price.
- **Assumption logged:** the default is `openai/gpt-oss-20b` with `reasoning_effort: low`, configurable with
  `FORGEAI_MODEL`.
- **Not verified:** I had no real Groq key, so a live call with that model ID wasn't possible. The dummy-key
  container test reached Groq (HTTP 401 "Invalid API Key"), but Groq checks auth before the model, so the
  model ID is still unconfirmed. If it is wrong, it now fails loudly (404 → `ProviderConfigError`).

### Bug 23: a hosted build on a bad key "succeeded" with 0%
- **Found by** the local container test with `GROQ_API_KEY=dummy`: `POST /builds` ended `succeeded`, with a 0.0
  final score.
- **Cause:** each 401 became an `LLMError`, and every stage's fallback absorbed it. Requirements, evals and
  judging all ran on fallback output. Chat showed the runner's safe refusal, hiding the real error.
- **Fix:** decision D12. `ProviderConfigError` and `RateLimitError` bypass `except LLMError` and the harness.
  A rebuilt container now fails the build at the `profile` stage with "HTTP 401: Invalid API Key", and chat
  returns 502. Regression tests are in `tests/test_hosted.py`.

### Verification V5: the Space image, run locally (2026-11-28)
- **Build:** `prepare_space.sh` staged 1.6 MB, and `docker build` succeeded in about 2 min (arm64; HF builds
  amd64). The image is 2.8 GB, mostly torch CPU.
- **Run:** `docker run -p 7860:7860 -e GROQ_API_KEY=dummy`:
  - the UI was healthy within about 3–6 s, three `seeded demo-…` lines appeared, and an ephemeral API key was
    generated;
  - port 8000 is not reachable from the host, and `/builds` without a bearer token gives 401;
  - `/config` reports the forced fast profile and the 5×5 MB upload limits, with no secret in it;
  - a chat retrieval was answered in 0.19 s because the index was preloaded;
  - Streamlit `AppTest` inside the container: no exceptions, three agents listed, the fast-profile notice
    shown, and "Ask" showed the provider-failure message.
- **Not tested:** a real Groq answer or build (no key), the actual HF build, and the iframe upload path on
  Spaces.

## Phase 11: Streamlit Community Cloud

### Change: HF Spaces dropped (decision D15)
Docker Spaces now need a paid plan. The phase-10 Space was never deployed, and Streamlit Community Cloud
replaces it: free, no Docker, about 1 GB of RAM, deployed from the public GitHub repo.

### Verification V6: fastembed vs sentence-transformers retrieval (`scripts/compare_embedders.py`)
- **Set-up:** same model `BAAI/bge-small-en-v1.5`. fastembed serves it as `Qdrant/bge-small-en-v1.5-onnx-Q`.
  The test covers all 20 eval questions of each of the three leak-free demos, with each agent's own
  retrieval config.

| run (chunks) | dense overlap@5 | hybrid overlap@5 | top-1 agreement | evidence recall ST / FE |
|---|---|---|---|---|
| HR (18) | 1.00 | 1.00 | 1.00 | 1.00 / 1.00 |
| garden (7) | 1.00 | 1.00 | 1.00 | 1.00 / 1.00 |
| spares (42) | 0.99 | 1.00 | 0.95 | 1.00 / 1.00 |

- **Raw vectors:** chunk cosine between backends is 0.99999 (minimum 0.99999), and the max absolute
  difference is 3.5e-4. Despite the "-Q" name, the export isn't lossy in any way that matters here.
- **Caveat: the demo corpora are tiny**, so overlap@5 is easy to satisfy. I re-ran with 60-word chunks
  (29 / 13 / 165 chunks) at k = 5, 3 and 1: dense and hybrid overlap and top-1 agreement were all 1.00.
  Evidence recall drops there, identically for both backends, because the eval's evidence ids refer to the
  original chunking.
- **Conclusion:** the switch doesn't change retrieval on these corpora. I didn't test larger or non-English
  corpora.

### Bug 24: the Cloud profile spiked to 745 MiB at boot
- **First measurement:** the run (clean torch-free venv, cold boot, three chats, a full fast build on
  qwen2.5:3b, `/usr/bin/time -l`) peaked at 745 MiB. That was entirely while the three demo indexes were
  built. The build itself never went above ~250 MB.
- **Isolated cause:** ONNX Runtime activation memory scales with batch × 512 tokens. For 64 max-length
  passages:

  | batch | peak RSS | time |
  |---|---|---|
  | 32 (fastembed's default as called) | 944 MB | 3.8 s |
  | 8 | 404 MB | 3.5 s |
  | 4 | 307 MB | 3.6 s |

- **Fix:** `FORGEAI_EMBED_BATCH`. fastembed defaults to 4 and sentence-transformers keeps 32. Re-measured
  end to end: **peak 473 MiB** (max RSS 496 MB), with the build succeeding in 195 s.
- **Not measured:** Linux RSS on Cloud itself, and Streamlit's web server overhead (AppTest has none). Both
  should add well under the ~500 MB of headroom.

### Assumptions logged
- **In-process API (D14):** I chose this over uvicorn in a thread from the Cloud docs (one `streamlit run`
  process; `runOnSave` forced on, so reloads happen on every push). I didn't try a uvicorn thread on Cloud
  itself.
- **Not tested:** a deploy on Community Cloud itself (it needs the public repo pushed, which only you do), a
  real Groq call (no key), and the Cloud install of `requirements.txt` (uv on Debian 11; tested locally only
  with pip on macOS).
- **Secrets:** `st.secrets` is copied into `os.environ` (secrets win over env vars) before forgeai reads its
  settings. Only top-level scalar keys with known prefixes are copied, and only their names are logged.


## Phase 12: weather location and model on the hosted app

### Bug 25: demo-garden reported the weather for Greenfield, USA instead of Leeds, UK
- **Found by:** manual testing on the hosted Streamlit Cloud app (by the user, not by evals). The question
  "What's the weather at the gardens right now?" led to `weather({'location': 'Greenfield'})`, which was
  geocoded to "Greenfield, United States". The brief says the gardens are in Leeds.
- **Root cause:**
  - The model passed the organisation's name as the location.
  - The tool sent the bare name to open-meteo (`count=1`, no country), and the first hit is a US town.
  - Nothing in the definition said where the agent is: "Leeds" was in the brief but was lost in the
    requirements summary.
  - The eval set has no case that checks *which* place the weather is for, so evals could not catch it.
- **Fix (D16):**
  - `tool_config.weather.default_location` is extracted at generation time, and the city must appear in the
    source text.
  - Geocoding is country-filtered, with a default fallback plus a logged warning when the resolved
    city/country differs.
  - The runner post-check makes the answer name the resolved place.
- **Demo patch:** only the committed demo-garden `agent_definition.yaml` was patched (Leeds, United Kingdom,
  GB). Nothing was rebuilt, so its eval results and `agent_definition.v1.yaml` are unchanged.
- **Regression test:** `tests/test_weather_location.py` uses a fake geocoder in which US towns rank first,
  as they do in the real search.
- **Live check:** one real chat call, using qwen2.5:7b on Ollama and live open-meteo.
  - **Before the answer post-check:** the model called `weather("Greenfield, United Kingdom")`. The tool
    resolved that to Greenfield, Wales, rejected it and reported Leeds (4.9 °C). The answer still said
    "Greenfield, United Kingdom", and after one more change it quoted "Greenfield, Wales" from the fallback
    message.
  - **Final run:** the tool result is for Leeds, England, United Kingdom, and the answer names it, through
    the appended "(Location: …)". The 7B model still drops the place name on its own, so the post-check does
    the work; the answer-prompt rule (runner/answer v7) is for stronger models.
- **Not fixed (separate issue):** in the same answer, the model guessed "possibly overcast or rainy" for
  `weather_code` 0 (clear sky). The tool returns the raw WMO code without a description.

### Observation O4: gpt-oss models return HTTP 400 on the hosted app; recommended model is now qwen/qwen3.8-27b
- **Reported by the user from the deployed app:**
  - `openai/gpt-oss-*` returned HTTP 400 with ForgeAI's request format.
  - `llama-3.3-70b-versatile` is no longer served.
- **Change:** the hosted default (`forgeai/api/inprocess.py`, HF Dockerfile) is now `qwen/qwen3.8-27b`.
  `reasoning_effort: low` is still added only for gpt-oss models, in both the Cloud defaults and `start.sh`.
  DEPLOY.md and the README recommend `FORGEAI_MODEL = "qwen/qwen3.8-27b"`.
- **Not verified here:** I still have no Groq key, so I neither reproduced the 400 nor confirmed which request
  field causes it (json_object mode, `reasoning_effort`, or the schema-hint message). Root-causing it needs the
  400's response body from the app logs.

## Phase 13: final README pass

### Verification V7: manual testing session on the hosted app (https://forgeai-aditya.streamlit.app/)
- **Who and how:** the user tested by hand in the deployed Streamlit Cloud app, which ran the pre-phase-12
  code (origin/main at `384b667`). The phase-12 fixes below came out of this session.
- **Model issues found first:**
  - `openai/gpt-oss-*` returned **HTTP 400** with ForgeAI's request format.
  - `llama-3.3-70b-versatile` returned **HTTP 404** (no longer served).
  - Both surfaced as explicit "rejected the request" errors, which is the D12 behaviour, not silent fallbacks.
  - The app was switched to `FORGEAI_MODEL = qwen/qwen3.8-27b` (O4).
- **Passed on the hosted app** (with qwen3.8-27b):

  | agent | question | result |
  |---|---|---|
  | demo-hr-policy | annual leave | 21 days (25 after 5 years), cites `leave_policy.pdf` |
  | demo-hr-policy | weather in Mumbai | refused (no weather tool) |
  | demo-ship-spares | price of BW-13278 | 2012.33 via `csv_lookup`, cites `spares_catalogue.csv` |
  | demo-ship-spares | cost of 6 × BW-13278 | 12,073.98 via `csv_lookup` + `calculator` |
  | demo-ship-spares | stock of BW-13278 | refused (flagged gap) |
  | demo-garden | soil test results | refused (flagged gap) |

- **Failed:** demo-garden's weather question geocoded "Greenfield" to the **United States** instead of
  Leeds, UK (bug 25).
  - Fixed in `a42ca56`.
  - Re-verified with one live call in this phase, locally only (no Groq key here): `forgeai chat` on the
    patched demo-garden with qwen2.5:7b and live open-meteo. The tool resolved to "Leeds, England, United
    Kingdom", and the answer names it.
  - **Still to do:** verify on the hosted app after the next push or redeploy.
- **README audit:** `scripts/check_readme.py` (new) checks four things:
  - every quoted score against `runs/*/report.md`, exactly as printed;
  - that README paths exist;
  - the quoted test count against `pytest --co`;
  - basic Mermaid structure (header, balanced brackets, subgraph/end).

  It found that HR's held-out "100%" was printed as "100.0%" in the reports, which is now fixed. The full
  Mermaid renderer was not run (it would need a download of `@mermaid-js/mermaid-cli`), and the diagram is
  unchanged in this pass.

## Phase 14: weather polish

Both issues were found during the live check of the Leeds fix (bug 25), which used qwen2.5:7b and live
open-meteo.

### Bug 26: the model guessed the weather conditions from the raw WMO code
- **Symptom:** the tool returned `weather_code: 0` (clear sky). The answer said conditions were "possibly
  overcast or rainy".
- **Cause:** the tool passed only the number, and a 7B model doesn't know the WMO table.
- **Fix:** `WMO_CODES` in `forgeai/tools/weather.py` maps all 28 codes open-meteo documents to text and adds
  `conditions` to the result. Unknown codes give "unknown conditions".
- **Test:** `test_weather_codes_are_described`.
- **Live re-check:** the answer now says "clear sky" for code 0.

### Bug 27: requests for another place silently returned the default location's weather
- **Symptom:** after the phase-12 fix, "Paris, France" on the Leeds garden agent returned Leeds's weather.
  Only the location name in the answer showed what had happened.
- **Fix:**
  - A request that geocodes to a different real place now returns `out_of_area` with a message built from
    `default_location`, using the new `site` field (optional, extracted as "the <noun>", 2nd version of the
    `generator/location` prompt).
  - The runner uses that message as the answer, and no weather is reported.
  - Vague phrases ("here", "the gardens") and the agent's own name ("Greenfield") still use the default.
- **Ambiguity resolved:** I treat words from the agent's name as a site reference, because the original bug
  was the model passing the organisation's name.
- **Demo patch:** only the committed demo-garden definition was patched, with `site: the gardens`. Nothing was
  rebuilt.
- **Tests:**
  - `test_explicit_other_place_returns_out_of_area_message`;
  - `test_site_name_uses_default_location`;
  - `test_demo_garden_chat_end_to_end` (fake LLM plus fake geocoder through the real runner).
- **Live re-check** (qwen2.5:7b):
  - "What's the weather in Paris?" → `weather("Paris, France")` → out_of_area → "I can only report weather
    for the gardens in Leeds, United Kingdom."
  - "What's the weather at the gardens right now?" → `weather("Greenfield, United Kingdom")` → Leeds, clear
    sky, 5.3 °C.
- **Not verified on the hosted app** (not deployed yet).
- **Known limit:** the geocoder doesn't know the site name. The site question's answer still opened with "at
  Greenfield Community Gardens", the organisation's name, before the appended "(Location: Leeds, England,
  United Kingdom.)". That is accurate, but it reads awkwardly.
