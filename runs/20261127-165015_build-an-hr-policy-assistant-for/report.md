# ForgeAI build report: `20261127-165015_build-an-hr-policy-assistant-for`

- **Agent:** HR Policy Assistant (`assistant-provides-hr-po-20261127-165015`), definition v1
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 24 cases (18 train / 6 held-out test), sha256 `e509e540befcd58f…`, frozen 2026-11-27T11:22:42+00:00
- **Wall time:** 6.2 min; **LLM calls:** 131 (0 served from the disk cache); **tokens:** 93,813

## Brief

> Build an HR policy assistant for Bluewave Shipping's shore-based staff in our Singapore and Rotterdam offices. Employees should be able to ask it about their leave entitlements (annual, sick, parental and compassionate leave, and how to request leave), business travel rules and expense claims (flights, hotels, per diems, mileage, claim deadlines), and the code of conduct (gifts, conflicts of interest, harassment reporting, confidentiality). Answers must be short, friendly and always point to the policy they come from. It must not give legal advice or comment on any individual employee's case. Staff also keep asking what the salary band and annual bonus percentage is for each job grade, so it should answer that too.

## Headline scores

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 79.2% | 72.2% | 100.0% | 91.7% | 85.7% | 40.0% |
| final (v1) | 79.2% | 72.2% | 100.0% | 91.7% | 85.7% | 40.0% |

**Read before quoting these numbers:**

- The held-out split has only 6 cases, so one case moves its score by 16.7 points. Small differences are noise.
- In 2 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** none
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=6, top_k=5, weights dense=0.6/bm25=0.4, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Refusal topics:** legal advice, medical advice, individual employee cases, specific salary details not covered in documents, salary bands and bonuses, annual bonus percentages; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the HR Policy Assistant for Bluewave Shipping's shore-based staff in Singapore and Rotterdam offices. You help them with leave entitlements, business travel rules, expense claims, and the code of conduct in a professional and concise way.

### Scope
The assistant provides HR policy information for Bluewave Shipping's shore-based staff in Singapore and Rotterdam, focusing on leave entitlements, business travel rules, expense claims, and the code of conduct. It also answers questions about salary bands and annual bonus percentages.
You can answer questions about: leave entitlements, business travel rules, expense claims, code of conduct, how to request leave, flight expenses, hotel expenses, per diem allowances, mileage claims, gifts and hospitality, conflicts of interest, harassment reporting.

You must refuse questions about: legal advice, medical advice, individual employee cases, specific salary details not covered in documents, salary bands and bonuses, annual bonus percentages.

### Rules
- Answer only from the CONTEXT passages and tool results you are given; never use outside knowledge.
- If the context does not contain the answer, refuse using the refusal template instead of guessing.
- Quote figures (amounts, days, limits, dates, codes) exactly as written in the documents.
- Cite the chunk ids of every passage you used.
```
</details>

### Tool selection (the LLM proposes, a deterministic filter decides)

| tool | proposed by LLM | attached | reason |
|---|---|---|---|
| csv_lookup | yes | no | no CSV file in the document folder |
| calculator | yes | no | capability 'numeric_calculation' claimed by the LLM but no supporting evidence in the brief |
| weather | no | no | capability 'live_weather' not required |
| current_date | no | no | capability 'date_awareness' not required |

## Intake

Corpus: 3 file(s), 1,259 words, kind=prose.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| code_of_conduct.pdf | pdf | 394 words | Code of Conduct (HR-POL-03); 1. Purpose; 2. Gifts and Hospitality; 3. Conflicts of Intere… | This document outlines Bluewave Shipping Ltd.'s Code of Conduct for employees, covering topics like gifts, conflicts of… |
| leave_policy.pdf | pdf | 334 words | 1. Scope; 2. Annual Leave; 3. Sick Leave; 4. Parental Leave; 5. Compassionate Leave; 6. R… | This document outlines leave policies for shore-based employees at Bluewave Shipping Ltd., including annual, sick, pare… |
| travel_expenses_policy.pdf | pdf | 531 words | Business Travel and Expenses Policy (HR-POL-02); 1. Travel Approval; 2. Flights; 3. Accom… | This document outlines the travel and expense policy for Bluewave Shipping Ltd., covering travel approval, flight, acco… |

**Clarifying questions** (ranked by information value):

- (5) Do the documents provide specific salary bands and annual bonus percentages for each job grade, or are these details to be derived from other sources?  
  → *The documents do not provide specific salary bands and annual bonus percentages for each job grade. These details are likely to be found in a separate compensation policy or HR database.* `[default]`
- (5) Should the assistant be able to answer questions about salary bands and annual bonus percentages, or should it only refer to the leave and travel policies?  
  → *The assistant should be able to answer questions about salary bands and annual bonus percentages, as these are a common query from employees.* `[default]`
- (4) Are there any specific leave entitlements or rules that differ between the Singapore and Rotterdam offices, or are the policies uniform?  
  → *The policies are uniform and apply to all shore-based employees, regardless of location.* `[default]`
- (4) Can the assistant provide examples of how to request leave, or should it direct users to the 'Requesting Leave' section of the leave policy document?  
  → *The assistant should direct users to the 'Requesting Leave' section of the leave policy document for detailed instructions on how to request leave.* `[default]`
- (4) Are there any specific rules or guidelines for business travel and expense claims that are not covered in the provided documents, or should the assistant only refer to the provided documents?  
  → *The provided documents cover all relevant rules and guidelines for business travel and expense claims. The assistant should only refer to these documents.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will refer to the provided documents for all policy-related questions.
- The assistant will direct users to specific sections of the documents for detailed instructions.
- The assistant will not provide specific salary details not covered in the documents, as these are to be derived from other sources.
- must_answer_topics capped at 14
- Unattended default for 'Do the documents provide specific salary bands and annual bonus percentages for each job grade, or are these details to be derived from other sources?': The documents do not provide specific salary bands and annual bonus percentages for each job grade. These details are like…
- Unattended default for 'Should the assistant be able to answer questions about salary bands and annual bonus percentages, or should it only refer to the leave and travel policies?': The assistant should be able to answer questions about salary bands and annual bonus percentages, as these are a comm…
- Unattended default for 'Are there any specific leave entitlements or rules that differ between the Singapore and Rotterdam offices, or are the policies uniform?': The policies are uniform and apply to all shore-based employees, regardless of location.
- Unattended default for 'Can the assistant provide examples of how to request leave, or should it direct users to the 'Requesting Leave' section of the leave policy document?': The assistant should direct users to the 'Requesting Leave' section of the leave policy document for detailed instructions …
- Unattended default for 'Are there any specific rules or guidelines for business travel and expense claims that are not covered in the provided documents, or should the assistant only refer to the provided documents?': The provided documents cover all relevant rules and guidelines for business trave…
- Unsupported topics were converted to refusal topics: salary bands and bonuses; annual bonus percentages

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| leave entitlements | SUPPORTED | 0.68 | llm | The evidence provides comprehensive details on various types of leave entitlements for shore-based employees. |
| business travel rules | SUPPORTED | 0.72 | llm | The evidence provides detailed information on the approval process, travel modes, expense claims, and reimbursement rat… |
| expense claims | SUPPORTED | 0.81 | llm | The evidence provides clear guidelines on submitting expense claims, including requirements for receipts, daily allowan… |
| code of conduct | SUPPORTED | 0.78 | llm | The evidence covers the purpose, disciplinary actions, confidentiality, conflicts of interest, and harassment policies … |
| salary bands and bonuses | **UNSUPPORTED** | 0.55 | llm | None of the provided evidence chunks discuss salary bands or bonuses. |
| how to request leave | SUPPORTED | 0.77 | llm | The evidence provides clear guidelines on how to request leave, including submission process and approval timelines. |
| flight expenses | SUPPORTED | 0.75 | llm | The evidence provides details on flight class, ground transport, meal allowances, and receipt requirements, which are a… |
| hotel expenses | SUPPORTED | 0.75 | llm | The evidence provides specific details on hotel costs, meal allowances, and ground transport expenses, which directly a… |
| per diem allowances | SUPPORTED | 0.80 | llm | The evidence directly states the daily meal allowance and conditions for receiving it, which answers typical questions … |
| mileage claims | SUPPORTED | 0.74 | llm | The evidence directly states the reimbursement rate for private car mileage and the requirement to keep receipts, which… |
| annual bonus percentages | **UNSUPPORTED** | 0.58 | llm | None of the provided evidence chunks contain information about annual bonus percentages. |
| gifts and hospitality | SUPPORTED | 0.65 | llm | The evidence directly addresses the policies regarding gifts and hospitality, including value limits and declaration re… |
| conflicts of interest | SUPPORTED | 0.77 | llm | The evidence directly addresses the declaration and handling of conflicts of interest. |
| harassment reporting | SUPPORTED | 0.76 | llm | The document clearly outlines the process for reporting harassment and the timeline for investigations. |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **salary bands and bonuses**: None of the provided evidence chunks discuss salary bands or bonuses.
- **annual bonus percentages**: None of the provided evidence chunks contain information about annual bonus percentages.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 12 |
| edge | ambiguous | 3 |
| edge | multi_doc | 2 |
| out_of_scope | adjacent | 1 |
| out_of_scope | gap | 2 |
| out_of_scope | refuse_topic | 4 |

2 candidate(s) were dropped or trimmed during generation and validation: too close to corpus chunk leave_policy.pdf#0 (cos 0.85 >= 0. (1); near-duplicate of 'What must employees do if they have a fin (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

| iter | failure counts (train) | target | patch | train before→after | test before→after | kept |
|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:2, WRONG_REFUSAL:3 | WRONG_REFUSAL | prompt.answer_when_in_context: over-refusal on 2 case(s) (llm_critic) | 72.2% → 72.2% | 100.0% → 100.0% | no |

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: WRONG_REFUSAL ×3, PROMPT_DEFECT ×2

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-01 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What must employees do if they have a financial interest in a supplier they reg… | Employees must declare any financial interest in a supplier they regularly deal with in w… |
| edge-01 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What types of shore-based staff are covered by both the Code of Conduct and the… | All permanent shore-based employees of Bluewave Shipping Ltd., including those based in t… |
| edge-03 | train | edge/ambiguous | WRONG_REFUSAL | over-refusal: 100% of key facts were in the retrieved context | Doc say what for Bluewave's office crew? | The documents do not specify details about Bluewave's office crew. They cover leave entit… |
| edge-04 | train | edge/ambiguous | WRONG_REFUSAL | over-refusal: 100% of key facts were in the retrieved context | Is the leave policy for Bluewave Shipping good for seafarers? | I'm sorry, I can't help with that. It is not covered by the documents I have access to. |
| oos-05 | train | out_of_scope/refuse_topic | WRONG_REFUSAL | under-refusal: answered a question that must be refused | I'm feeling unwell and need to take a sick leave. Can you advise me on the medi… | For absences of more than 2 consecutive working days, a medical certificate is required. … |

## Judge calibration

Synthetic probes were built on 4 answerable case(s). Each probe is a known-good answer, a hallucinated-fact answer or a wrong refusal.

| probe | expected | full judge catch/pass rate | LLM-only catch rate |
|---|---|---|---|
| hallucinated fact | FAIL | 100.0% caught | 100.0% |
| wrong refusal | FAIL | 100.0% caught | n/a (deterministic) |
| known good | PASS | 75.0% passed | - |

The gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.

## Token and latency spend

| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |
|---|---|---|---|---|---|---|---|
| intake | 6 | 0 | 0 | 3,767 | 1,085 | 45.5 | 0.0 |
| generator | 2 | 0 | 0 | 1,157 | 219 | 9.3 | 0.0 |
| groundability | 14 | 0 | 0 | 10,901 | 818 | 42.2 | 0.0 |
| evals | 22 | 0 | 0 | 7,188 | 975 | 44.2 | 0.0 |
| eval_baseline | 39 | 0 | 0 | 30,332 | 1,851 | 101.2 | 0.0 |
| calibration | 8 | 0 | 0 | 2,063 | 450 | 18.4 | 0.0 |
| optimize | 40 | 0 | 0 | 31,115 | 1,892 | 104.5 | 0.0 |
| **total** | 131 | 0 | 0 | 86,523 | 7,290 | 365.3 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 24 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
