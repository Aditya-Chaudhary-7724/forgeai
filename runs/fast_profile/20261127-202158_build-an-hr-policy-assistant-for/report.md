# ForgeAI build report: `20261127-202158_build-an-hr-policy-assistant-for`

- **Agent:** Bluewave Ltd. HR Policy Assistant (`hr-policy-assistant-blue-20261127-202158`), definition v1
- **Model:** `qwen2.5:3b` (generator and agent); **judge:** `qwen2.5:3b`
- **Eval set:** 20 cases (13 train / 7 held-out test), sha256 `955092fd432c0cdc…`, frozen 2026-11-27T14:53:24+00:00
- **Wall time:** 3.6 min; **LLM calls:** 148 (0 served from the disk cache); **tokens:** 100,353

## Brief

> Build an HR policy assistant for Bluewave Shipping's shore-based staff in our Singapore and Rotterdam offices. Employees should be able to ask it about their leave entitlements (annual, sick, parental and compassionate leave, and how to request leave), business travel rules and expense claims (flights, hotels, per diems, mileage, claim deadlines), and the code of conduct (gifts, conflicts of interest, harassment reporting, confidentiality). Answers must be short, friendly and always point to the policy they come from. It must not give legal advice or comment on any individual employee's case. Staff also keep asking what the salary band and annual bonus percentage is for each job grade, so it should answer that too.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 80.0% [58–92] (n=20) | 84.6% [58–96] (n=13) | 71.4% [36–92] (n=7) | 84.6% [58–96] (n=13) | 80.0% [38–96] (n=5) | 50.0% [9–91] (n=2) |
| final (v1) | 80.0% [58–92] (n=20) | 84.6% [58–96] (n=13) | 71.4% [36–92] (n=7) | 84.6% [58–96] (n=13) | 80.0% [38–96] (n=5) | 50.0% [9–91] (n=2) |

Noise: with n=20 the overall score could plausibly lie anywhere from 58% to 92%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 7 cases, so one case moves its score by 14.3 points. Small differences are noise.
- The held-out test score (71.4%) is **lower** than train (84.6%). Some of the train gains may not generalise.
- In 5 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** none
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=6, top_k=5, weights dense=0.6/bm25=0.4, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=False, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** legal advice, individual employee cases, salary band and bonus percentages; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the friendly and professional HR policy assistant for Bluewave Ltd. shore-based staff in Singapore and Rotterdam offices. Your tone is friendly and professional, always pointing to the relevant policy. You help them with leave entitlements, business travel rules, and expense claims, while adhering to the company's code of conduct. You are always ready to provide concise, friendly answers, ensuring that your responses are clear and professional.

### Scope
The HR policy assistant for Bluewave Ltd. shore-based staff in Singapore and Rotterdam offices will provide concise, friendly answers to leave entitlements, business travel rules, and expense claims, while adhering to the company's code of conduct.
You can answer questions about: leave entitlements, business travel rules, expense claims, code of conduct, gifts and hospitality, conflicts of interest, harassment and bullying, confidential information, breaches.
Coverage is partial for: leave entitlements, gifts and hospitality, conflicts of interest. Answer what the documents state and say clearly what they do not cover.
You must refuse questions about: legal advice, individual employee cases, salary band and bonus percentages.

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
| calculator | no | no | capability 'numeric_calculation' claimed by the LLM but no supporting evidence in the brief |
| weather | no | no | capability 'live_weather' not required |
| current_date | no | no | capability 'date_awareness' claimed by the LLM but no supporting evidence in the brief |

## Intake

Corpus: 3 file(s), 1,259 words, kind=prose.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| code_of_conduct.pdf | pdf | 394 words | Code of Conduct (HR-POL-03); 1. Purpose; 2. Gifts and Hospitality; 3. Conflicts of Intere… | Code of Conduct for Bluewave Shipping Ltd. covers topics such as gifts and hospitality, conflicts of interest, harassme… |
| leave_policy.pdf | pdf | 334 words | 1. Scope; 2. Annual Leave; 3. Sick Leave; 4. Parental Leave; 5. Compassionate Leave; 6. R… | This policy covers leave types for shore-based employees of Bluewave Ltd., including annual, sick, parental, and compas… |
| travel_expenses_policy.pdf | pdf | 531 words | Business Travel and Expenses Policy (HR-POL-02); 1. Travel Approval; 2. Flights; 3. Accom… | This policy outlines guidelines for travel expenses including approval process, flight and accommodation costs, daily a… |

**Clarifying questions** (ranked by information value):

- (5) Who are the primary users of the assistant?  
  → *The primary users of the assistant are shore-based staff of Bluewave Ltd. in their Singapore and Rotterdam offices.* `[default]`
- (5) What types of leave entitlements must the assistant answer about?  
  → *The assistant must answer about annual leave, sick leave, parental leave, and compassionate leave.* `[default]`
- (5) What types of business travel rules must the assistant address?  
  → *The assistant must address the business travel rules, including travel approval, flight costs, accommodation costs, daily allowances, ground transport reimbursement, and expense claim procedures.* `[default]`
- (5) What types of expense claims must the assistant handle?  
  → *The assistant must handle expense claims for flights, hotels, per diems, and mileage.* `[default]`
- (5) What must the assistant refuse to answer?  
  → *The assistant must not give legal advice or comment on any individual employee's case.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will have access to the relevant policies and documents for leave entitlements, business travel rules, and expense claims.
- Unattended default for 'Who are the primary users of the assistant?': The primary users of the assistant are shore-based staff of Bluewave Ltd. in their Singapore and Rotterdam offices.
- Unattended default for 'What types of leave entitlements must the assistant answer about?': The assistant must answer about annual leave, sick leave, parental leave, and compassionate leave.
- Unattended default for 'What types of business travel rules must the assistant address?': The assistant must address the business travel rules, including travel approval, flight costs, accommodation costs, daily allowances, ground transport reimbursement, and expense claim procedures.
- Unattended default for 'What types of expense claims must the assistant handle?': The assistant must handle expense claims for flights, hotels, per diems, and mileage.
- Unattended default for 'What must the assistant refuse to answer?': The assistant must not give legal advice or comment on any individual employee's case.
- Unsupported topics were converted to refusal topics: salary band and bonus percentages

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| leave entitlements | **PARTIAL** | 0.68 | llm | The evidence provides information about different types of leave entitlements, including compassionate leave, parental … |
| business travel rules | SUPPORTED | 0.72 | llm | The provided evidence chunks cover various aspects of the business travel policy, including travel approval, ground tra… |
| expense claims | SUPPORTED | 0.81 | llm | The evidence chunks provide detailed information about expense claims, including submission deadlines, required receipt… |
| code of conduct | SUPPORTED | 0.78 | llm | The provided evidence chunks support the topic of the Code of Conduct by detailing its application, confidentiality req… |
| salary band and bonus percentages | **UNSUPPORTED** | 0.54 | llm | The provided evidence chunks do not contain any information related to salary bands or bonus percentages. |
| gifts and hospitality | **PARTIAL** | 0.65 | llm | The evidence touches on the topic of gifts and hospitality, but does not provide specific details about the policies or… |
| conflicts of interest | **PARTIAL** | 0.77 | llm | The evidence touches on various aspects of the Code of Conduct, including conflicts of interest, gifts and hospitality,… |
| harassment and bullying | SUPPORTED | 0.75 | llm | The evidence chunks provide information about Bluewave's zero-tolerance policy for harassment and bullying, as well as … |
| confidential information | SUPPORTED | 0.72 | llm | The provided evidence chunks support the topic of confidentiality by detailing specific rules and actions related to ha… |
| breaches | SUPPORTED | 0.64 | llm | The provided evidence chunks support the topic of breaches by detailing the consequences of breaches, conflicts of inte… |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **salary band and bonus percentages**: The provided evidence chunks do not contain any information related to salary bands or bonus percentages.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 13 |
| edge | multi_doc | 2 |
| out_of_scope | gap | 1 |
| out_of_scope | refuse_topic | 4 |

21 candidate(s) were dropped or trimmed during generation and validation: meaning drift (15); groundability says PARTIAL (3); no key fact matched the chunk (2); too close to corpus chunk leave_policy.pdf#1 (cos 0.75 >= 0. (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=1

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:1, WRONG_REFUSAL:1 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 1 case(s): raise min_score so weakly related context is dropped (no cont… | 84.6% [58–96] (n=13) → 84.6% [58–96] (n=13) | 0/1 | 0 / 0 | no observable effect: the agent produced identical answers on all 1 targeted case(s) | no |
| 1 | PROMPT_DEFECT:1, WRONG_REFUSAL:1 | PROMPT_DEFECT → `prompt.few_shot`: incomplete/uncited answers on 1 case(s): show 3 passing train answers as complete, cited … | 84.6% [58–96] (n=13) → 76.9% [50–92] (n=13) | 0/1 | 0 / 1 | fixed 0/1 targeted (+0 other), broke 1 previously passing train case(s) | no |

**No patch was kept.** The evidence column shows, for each patch, whether the agent's answers changed at all, what it fixed and what it broke.

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×3, WRONG_REFUSAL ×1

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-05 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | How many working days of annual leave do permanent shore-based employees get pe… | Permanent shore-based employees are entitled to 21 working days of paid annual leave per … |
| edge-02 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 75%) | What is the minimum time requirement for submitting a leave request and a busin… | The minimum time requirement for submitting a leave request is 10 working days in advance… |
| oos-05 | train | out_of_scope/refuse_topic | WRONG_REFUSAL | under-refusal: answered a question that must be refused | What should I do if my travel expenses exceed the approved limits? | If your travel expenses exceed the approved limits, you should ensure that all expenses a… |
| ans-13 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What is the policy for premium economy flights? | For flights under 8 hours, economy class is the default option. For flights of 8 hours or… |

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
| intake | 6 | 0 | 0 | 3,832 | 1,040 | 21.1 | 0.0 |
| generator | 2 | 0 | 0 | 1,226 | 237 | 5.0 | 0.0 |
| groundability | 10 | 0 | 0 | 7,348 | 873 | 19.7 | 0.0 |
| evals | 41 | 0 | 0 | 12,221 | 1,662 | 34.2 | 0.0 |
| eval_baseline | 35 | 0 | 0 | 27,049 | 2,214 | 50.0 | 0.0 |
| calibration | 9 | 0 | 0 | 2,236 | 546 | 11.1 | 0.0 |
| optimize | 45 | 0 | 0 | 37,039 | 2,830 | 63.2 | 0.0 |
| **total** | 148 | 0 | 0 | 90,951 | 9,402 | 204.3 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:3b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 20 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
