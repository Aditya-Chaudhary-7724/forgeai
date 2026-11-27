# Interview prep: 20 likely review questions

Each answer points at the code that implements it.

**1. Walk me through what happens when I run `forgeai build`.**
`forgeai/pipeline.py::run_build` runs these stages in order: profile → interview → requirements → tools →
groundability → generate → evals → baseline → calibration → optimize → report. Each stage writes a Pydantic
artifact to `runs/<run_id>/`, and the API's `POST /builds` calls the same function in a background thread.

**2. Why no LangChain or LlamaIndex?**
The brief forbids them, and explainability matters more here than convenience. The tool loop
(`runner/agent.py::answer`) is about 60 lines. RRF fusion is about 30 lines (`rag/index.py::search`). Every
decision lands in the response trace (`RetrievalTrace`, `tool_calls`, `notes`).

**3. How do you deal with a small model emitting bad JSON?**
There are three layers in `llm/client.py`:
- Ollama JSON-schema constrained decoding.
- Pydantic validation, with up to 2 retries that feed the exact validation error back.
- Callers catch `LLMJSONError` and use a deterministic fallback (template persona, generic question bank,
  similarity-only groundability, refusal).

One gotcha: optional fields made constrained decoding emit `{}`, so LLM-facing models have no defaults
(ai-usage bug 2).

**4. The model "over-claims". Where do you not trust it?**
- **Tools:** the LLM proposes, `generator/tool_filter.py` decides. It requires the capability *and*
  independent evidence in the human-written brief or in the documents.
- **Groundability:** a similarity veto, column/tool rules, and downgrades of SUPPORTED without valid evidence ids.
- **Runner:** citations not in the retrieved set are dropped, and refusal language overrides `refused=false`.
- **Evals:** key facts must fuzzy-match the source chunk.
- **Optimizer:** critic rules that leak eval answers are rejected.

**5. How does the groundability guard decide?**
`intake/groundability.py::check_topic` runs these steps in order:
1. Column match: the topic names a non-id CSV column.
2. Tool match: an attached tool computes it and the inputs exist.
3. Similarity veto: max cosine below `low` gives UNSUPPORTED.
4. LLM verdict with downgrades.

UNSUPPORTED topics are removed from must-answer and become `flagged_gaps` and refusal topics. They are never
kept silently.

**6. Why hybrid retrieval with RRF rather than a weighted score sum?**
Cosine and BM25 scores are on incomparable scales, but ranks are comparable. BM25 catches exact identifiers
(`BW-13278`) that embeddings blur. `min_score` filters on cosine because that scale is interpretable, but a BM25
top-3 hit survives the filter (decision D2).

**7. How are chunking parameters chosen?**
`generator/generator.py::choose_retrieval`:
- chunk_size = median section length, clamped to 120–320 words; overlap is about 1/6 of that.
- Rows per table chunk come from the table's width.
- The fusion weights lean towards BM25 for tabular corpora.

The rationale string goes into `generation_notes.json`.

**8. How is the eval set generated, and how do you stop it being garbage?**
`evals/generator.py`:
- Answerable cases come from sampled chunks, and each key fact must fuzzy-match the chunk (≥0.85, with numbers
  strict).
- Edge cases: multi-doc pairs, ambiguous rephrasings (checked for leaks and for identical wording), and template
  tool questions with *computed* answers.
- Out-of-scope cases come from refusal topics, gaps and adjacent questions. Adjacent questions must be far from
  the corpus *and* fail the groundability check (bug 7).
- Then embedding dedup at 0.92, a stratified hash split (25% test), and a sha256 freeze. Every drop is logged.

**9. Why are `expected_sources` document names rather than chunk ids?**
The optimizer can re-chunk, which renumbers ids. Doc-level sources keep the frozen set valid. The
generation-time chunk ids are kept in `evidence_chunk_ids` for audit (D4).

**10. What does the judge actually check?**
Deterministic checks (`judge/deterministic.py`):
- the refusal flag *or* the refusal regex;
- cited docs ∩ expected sources;
- normalised fuzzy key-fact coverage;
- groundedness, meaning each answer sentence is lexically or densely supported, with a strict rule that every
  number must appear in the context;
- required-tool use.

Vetoes force a FAIL. The LLM judge (`judge/judge.py`) is called only on answered, answerable cases, and
"unsure" falls back to the deterministic thresholds.

**11. Which judge biases did you defend against, and how?**
- **Position:** grading is pointwise, and `pairwise()` runs both orders and needs agreement.
- **Verbosity:** the rubric is facts-only and the answer is truncated to 120 words.
- **Self-preference:** the judge prompt is separate and a different judge model is supported
  (`FORGEAI_JUDGE_MODEL`).
- **Overconfidence:** "unsure" is a legal verdict.
- Calibration measures all of this.

**12. How do you know the judge works?**
`judge/calibration.py` builds three probes per answerable case: a known-good answer (the evidence sentences), a
hallucinated answer (the same text with the facts fabricated) and a wrong refusal. It reports the catch rates,
and separately what the LLM alone would have caught. That second number shows what the deterministic vetoes add.

**13. How are failures classified?**
`optimizer/classifier.py` works from the trace, not the LLM:
- Under- or over-refusal (over-refusal means the facts were in context) gives WRONG_REFUSAL.
- Facts not retrieved gives RETRIEVAL_MISS.
- Facts retrieved but the answer is ungrounded gives HALLUCINATION.
- Right context but the answer is wrong, incomplete, uncited or skipped a required tool gives PROMPT_DEFECT.

The LLM is a tiebreaker only when groundedness is borderline (0.5–0.85).

**14. What does a "targeted patch" mean concretely?**
`optimizer/patches.py::propose_patch` makes one change per iteration for the dominant failure class:
- RETRIEVAL_MISS escalates through: lower min_score if expected chunks were dropped, shift weight to BM25 if
  questions contain identifiers, top_k+3, query rewriting, smaller chunks.
- HALLUCINATION: a grounding rule, then a stricter min_score, then shorter answers.
- WRONG_REFUSAL: refusal examples plus a scope clause, or an answer-when-in-context clause.
- PROMPT_DEFECT: a tool, citation or completeness rule, or a format change.

Rules are appended under `### Rules`, so the diff is a single line.

**15. How do you prevent the optimizer from overfitting the eval set?**
- Keep/revert uses the **train split only**, and held-out failures never reach the critic.
- Critic rules containing any eval key fact are rejected (`_leaks`).
- Patches are generic knobs.
- The report states plainly when held-out scores are lower than train scores.

The limitation is that refusal examples *are* train questions. That is legitimate training data, and the
held-out split checks whether the patch generalises.

**16b. Your optimizer reverted everything at first. What did you change?**
I first proved the patches reached the runner (`tests/test_patch_effect.py`). Then I showed that prompt rules
were inert on the 7B model: 0 of 24 HR answers changed. The fix was mechanical patches first: the
deterministic csv pre-router, post-hoc stripping of ungrounded sentences, min_score for under-refusal, few-shot
examples from passing train answers, and the retrieval knobs. There are also 2 candidates per iteration, and
every candidate records how many answers changed, what it fixed and what it broke. A later review found that
refusal and few-shot examples were copying train questions into the prompt (leakage). Examples are now written
fresh and checked against every eval question at cosine 0.85. On the leak-free runs only the pre-router
produced a gain (spares 75% → 80%), and every gain is inside the 95% Wilson intervals.

**16c. How do you know your prompt examples aren't the test answers?**
`optimizer/examples.py::leakage_check` embeds every refusal and few-shot example question and compares it with
every train and held-out eval question. Exact matches and anything at cosine ≥ 0.85 are dropped, leaky
candidates are rejected before evaluation, and the build fails if the final definition leaks. The result is
written to `leakage_check.json` and the report. Tests in `tests/test_leakage.py` use adversarial "LLMs" that
return eval questions verbatim.

**16. Why stop after one iteration with no gain?**
The brief says "early stop on no gain", so `patience` defaults to 1. It is configurable (`--patience`), and
`--min-gain` is a threshold for budget-style stopping. A reverted patch is still logged with its diff and its
before/after scores.

**17. How is the API designed?**
`api/app.py`:
- `POST /builds` takes multipart uploads (type, size and count limits) and returns 202 with a Location header
  pointing at `/builds/{id}`. Builds run on a single-worker executor, because one local LLM serves builds poorly
  in parallel.
- `GET /builds/{id}` returns stage, scorecards, gaps, tools and artifacts.
- The artifacts endpoint is guarded against path traversal.
- Chat returns 200, eval returns 201 with a Location header, and an agent that isn't ready returns 409.
- Bearer auth uses a constant-time compare, and an unset server key returns 500.

**18. Why both a database and files?**
Files under `runs/` are the submission's source of truth and can be diffed and committed. The DB (SQLAlchemy
2.0 with Alembic, Postgres in compose and SQLite locally) indexes builds, iterations, per-case results and a
change log for the API.

**19. How do tests run offline in seconds?**
`FORGEAI_LLM_BACKEND=fake` routes every prompt to a rule-based handler in `llm/fake.py`, keyed by prompt name,
and `FORGEAI_EMBED_BACKEND=hash` swaps in a bag-of-words embedder. This exercises the whole pipeline and the
API (`tests/test_optimizer.py::test_full_pipeline_offline`, `tests/test_api.py`).

**20. What would you do next?**
- A stronger judge model, or a second judge with an agreement requirement.
- A per-category stopping rule.
- Semantic fact matching for non-numeric facts.
- Streaming chat.
- Incremental re-indexing.
- Larger eval sets, to reduce the per-case swing on the held-out split.
