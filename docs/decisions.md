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

## D9: Deterministic checks veto the LLM judge, plus one narrow override in the other direction
- **Rule:** any deterministic veto fails the case. An LLM "no" fails the case, *except* when the LLM's "no" is
  self-inconsistent: every key fact is found deterministically, the LLM itself lists every fact as supported, it
  flags no contradiction, and groundedness is ≥ 0.8. That case passes as `deterministic_override` and is counted
  in `judge_disagreements`, which the report shows.
- **Evidence:** on the HR demo, calibration showed a known-good probe failing (pass rate 0.75). The real case was
  "What class is allowed for a 10-hour flight?" with the answer "For flights of 8 hours or more, premium economy
  is allowed". The judge reasoned that 10 hours was "outside the stated condition".
- **Trade-off:** a negated answer ("premium economy is *not* allowed") contains the fact string. It is still
  failed because it needs `contradiction=false` *and* the LLM's own `facts_supported`. Requiring both signals
  keeps the override from becoming a rubber stamp.
