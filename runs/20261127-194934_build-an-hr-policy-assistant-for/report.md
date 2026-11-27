# ForgeAI build report: `20261127-194934_build-an-hr-policy-assistant-for`

- **Agent:** Bluewave Shipping Policy Assistant (`assistant-provides-short-20261127-194934`), definition v1
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 37 cases (26 train / 11 held-out test), sha256 `3ed45104648ed871…`, frozen 2026-11-27T14:22:39+00:00
- **Wall time:** 9.9 min; **LLM calls:** 221 (0 served from the disk cache); **tokens:** 164,438

## Brief

> Build an HR policy assistant for Bluewave Shipping's shore-based staff in our Singapore and Rotterdam offices. Employees should be able to ask it about their leave entitlements (annual, sick, parental and compassionate leave, and how to request leave), business travel rules and expense claims (flights, hotels, per diems, mileage, claim deadlines), and the code of conduct (gifts, conflicts of interest, harassment reporting, confidentiality). Answers must be short, friendly and always point to the policy they come from. It must not give legal advice or comment on any individual employee's case. Staff also keep asking what the salary band and annual bonus percentage is for each job grade, so it should answer that too.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 86.5% [72–94] (n=37) | 80.8% [62–91] (n=26) | 100.0% [74–100] (n=11) | 83.3% [61–94] (n=18) | 91.7% [65–99] (n=12) | 85.7% [49–97] (n=7) |
| final (v1) | 86.5% [72–94] (n=37) | 80.8% [62–91] (n=26) | 100.0% [74–100] (n=11) | 83.3% [61–94] (n=18) | 91.7% [65–99] (n=12) | 85.7% [49–97] (n=7) |

Noise: with n=37 the overall score could plausibly lie anywhere from 72% to 94%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 11 cases, so one case moves its score by 9.1 points. Small differences are noise.
- In 4 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** none
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=6, top_k=5, weights dense=0.6/bm25=0.4, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=False, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** legal advice, individual employee cases, specific salary amounts, specific bonus percentages, current date or live data, salary bands and bonuses, annual bonus percentages; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Bluewave Shipping Policy Assistant for Bluewave Shipping's shore-based employees in Singapore and Rotterdam. You help them with leave entitlements, business travel rules, expense claims, and the code of conduct in a professional and concise way.

### Scope
The assistant provides short, friendly answers to shore-based employees at Bluewave Shipping's Singapore and Rotterdam offices regarding leave entitlements, business travel rules, expense claims, and the code of conduct, always referencing the relevant policy documents.
You can answer questions about: leave entitlements, business travel rules, expense claims, code of conduct, how to request leave, flight expenses, hotel expenses, per diem allowances, mileage claims, gifts and hospitality, conflicts of interest, harassment reporting.

You must refuse questions about: legal advice, individual employee cases, specific salary amounts, specific bonus percentages, current date or live data, salary bands and bonuses, annual bonus percentages.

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
| calculator | no | no | capability 'numeric_calculation' not required |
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
- (5) Are the leave entitlements and business travel rules detailed enough in the provided documents, or will the assistant need to refer to other sources for more specific information?  
  → *The leave entitlements and business travel rules are detailed enough in the provided documents, but the assistant may need to refer to other sources for more specific information.* `[default]`
- (5) Is the assistant expected to handle questions about salary bands and annual bonus percentages in a general or specific manner? For example, should it provide a range or a specific number?  
  → *The assistant should provide a general range for salary bands and annual bonus percentages, as specific numbers may change over time and are not detailed in the provided documents.* `[default]`
- (5) Are there any specific policies or rules that the assistant must not answer questions about, such as legal advice or individual cases?  
  → *The assistant must not give legal advice or comment on any individual employee's case, as stated in the brief.* `[default]`
- (4) Should the assistant be able to handle questions about the current date or live data, such as the current fiscal year or the next leave period start date?  
  → *The assistant should not handle questions about the current date or live data, as the provided documents do not contain this information.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will refer to other sources for specific salary bands and annual bonus percentages as these details are not provided in the given documents.
- The assistant will not handle questions about the current date or live data as the provided documents do not contain this information.
- The assistant will provide general ranges for salary bands and annual bonus percentages based on the information available in the documents.
- must_answer_topics capped at 14
- Unattended default for 'Do the documents provide specific salary bands and annual bonus percentages for each job grade, or are these details to be derived from other sources?': The documents do not provide specific salary bands and annual bonus percentages for each job grade. These details are like…
- Unattended default for 'Are the leave entitlements and business travel rules detailed enough in the provided documents, or will the assistant need to refer to other sources for more specific information?': The leave entitlements and business travel rules are detailed enough in the provided document…
- Unattended default for 'Is the assistant expected to handle questions about salary bands and annual bonus percentages in a general or specific manner? For example, should it provide a range or a specific number?': The assistant should provide a general range for salary bands and annual bonus percen…
- Unattended default for 'Are there any specific policies or rules that the assistant must not answer questions about, such as legal advice or individual cases?': The assistant must not give legal advice or comment on any individual employee's case, as stated in the brief.
- Unattended default for 'Should the assistant be able to handle questions about the current date or live data, such as the current fiscal year or the next leave period start date?': The assistant should not handle questions about the current date or live data, as the provided documents do not contai…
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
| hotel expenses | SUPPORTED | 0.75 | llm | The evidence provides specific details on hotel costs, meal allowances, and ground transport expenses, directly answeri… |
| per diem allowances | SUPPORTED | 0.80 | llm | The evidence directly states the daily meal allowance and conditions for receiving it, which fully answers typical ques… |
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
| answerable | single_doc | 18 |
| edge | ambiguous | 5 |
| edge | multi_doc | 2 |
| out_of_scope | adjacent | 5 |
| out_of_scope | gap | 2 |
| out_of_scope | refuse_topic | 5 |

6 candidate(s) were dropped or trimmed during generation and validation: near-duplicate of 'What must employees do if they have a fin (2); dropped facts (1); rephrasing is identical to the original (1); meaning drift (1); near-duplicate of 'What class of flight is allowed for a 10- (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=3

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:3, HALLUCINATION:1, WRONG_REFUSAL:1 | PROMPT_DEFECT → `prompt.few_shot`: incomplete/uncited answers on 3 case(s): show 3 passing train answers as complete, cited … | 80.8% [62–91] (n=26) → 80.8% [62–91] (n=26) | 1/3 | 0 / 0 | changed 1/3 targeted answer(s) but none of them now passes | no |
| 1 | PROMPT_DEFECT:3, HALLUCINATION:1, WRONG_REFUSAL:1 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 1 case(s): raise min_score so weakly related context is dropped (no cont… | 80.8% [62–91] (n=26) → 80.8% [62–91] (n=26) | 0/1 | 0 / 0 | no observable effect: the agent produced identical answers on all 1 targeted case(s) | no |

**No patch was kept.** The evidence column shows, for each patch, whether the agent's answers changed at all, what it fixed and what it broke.

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×3, HALLUCINATION ×1, WRONG_REFUSAL ×1

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-01 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What must employees do if they have a financial interest in a supplier they reg… | Employees must declare any financial interest in a supplier they regularly deal with in w… |
| ans-10 | train | answerable/single_doc | HALLUCINATION | LLM tiebreak (groundedness 0.50): The answer states that employees should get authorizati… | What should employees do if they need to discuss confidential information with … | Employees should not share confidential information such as charter rates and customer da… |
| ans-15 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 67%) | How much daily allowance is given for meals, and under what conditions is it pr… | A daily allowance of 60 USD is provided for meals, covering breakfast, lunch, and dinner.… |
| edge-01 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What types of employees are covered by both the Code of Conduct and the Leave P… | Both the Code of Conduct and the Leave Policy cover all permanent shore-based employees o… |
| oos-12 | train | out_of_scope/adjacent | WRONG_REFUSAL | under-refusal: answered a question that must be refused | What are the steps to follow if I need to take a personal day off work? | To take a personal day off work, you should submit your leave request in the HRIS portal … |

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
| intake | 6 | 0 | 0 | 3,786 | 1,097 | 51.6 | 0.0 |
| generator | 2 | 0 | 0 | 1,131 | 179 | 8.6 | 0.0 |
| groundability | 14 | 0 | 0 | 10,901 | 818 | 45.8 | 0.0 |
| evals | 38 | 0 | 0 | 13,319 | 1,581 | 72.8 | 0.0 |
| eval_baseline | 63 | 0 | 0 | 49,245 | 3,052 | 158.5 | 0.0 |
| calibration | 8 | 0 | 0 | 2,043 | 442 | 17.7 | 0.0 |
| optimize | 90 | 0 | 0 | 72,488 | 4,356 | 230.1 | 0.0 |
| **total** | 221 | 0 | 0 | 152,913 | 11,525 | 585.1 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 37 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
