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
