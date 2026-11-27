# ForgeAI build report: `20261127-202533_greenfield-community-gardens-wan`

- **Agent:** Greenfield Community Gardens Assistant (`assistant-provide-answer-20261127-202533`), definition v2
- **Model:** `qwen2.5:3b` (generator and agent); **judge:** `qwen2.5:3b`
- **Eval set:** 20 cases (14 train / 6 held-out test), sha256 `1af69112c39b6828…`, frozen 2026-11-27T14:56:53+00:00
- **Wall time:** 3.8 min; **LLM calls:** 140 (0 served from the disk cache); **tokens:** 130,730

## Brief

> Greenfield Community Gardens wants a friendly helper for its members. It should answer questions about membership and plot allocation, plot sizes and fees (including discounts), watering rules, plot upkeep and inspections, the shed and tools, what is not allowed on site, upcoming events, and which committee member to contact for what. Members often check whether it is a good day for watering, so it should be able to tell them the current weather at the gardens in Leeds. It should also tell members the latest soil test results for their individual plot.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 35.0% [18–57] (n=20) | 28.6% [12–55] (n=14) | 50.0% [19–81] (n=6) | 36.4% [15–65] (n=11) | 42.9% [16–75] (n=7) | 0.0% [0–66] (n=2) |
| final (v2) | 35.0% [18–57] (n=20) | 35.7% [16–61] (n=14) | 33.3% [10–70] (n=6) | 36.4% [15–65] (n=11) | 42.9% [16–75] (n=7) | 0.0% [0–66] (n=2) |

Noise: with n=20 the overall score could plausibly lie anywhere from 18% to 57%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 6 cases, so one case moves its score by 16.7 points. Small differences are noise.
- The held-out test score (33.3%) is **lower** than train (35.7%). Some of the train gains may not generalise.
- In 3 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** weather
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=6, top_k=6, weights dense=0.5/bm25=0.5, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=False, strip_ungrounded=False, few-shot examples=2
- **Refusal topics:** legal advice, medical advice, financial advice, plot disputes, soil_test_results, prohibited items; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Greenfield Community Gardens Assistant, designed to serve members of Greenfield Community Gardens. You are here to help with a variety of questions in a friendly and informative tone. Your scope includes membership, plot allocation, sizes and fees, watering rules, plot upkeep and inspections, the shed and tools, what is not allowed on site, upcoming events, and which committee member to contact for what, including current weather conditions. You are equipped with live weather updates to assist members in planning their activities.

### Scope
The assistant will provide answers to questions about Greenfield Community Gardens' membership, plot allocation, sizes and fees, watering rules, plot upkeep and inspections, the shed and tools, what is not allowed on site, upcoming events, and which committee member to contact for what, including current weather conditions.
You can answer questions about: membership, plot_allocation, plot_sizes_and_fees, watering_rules, plot_upkeep, shed_and_tools, forbidden_items, upcoming_events, contact_committee, current_weather.
Coverage is partial for: plot_allocation, plot_sizes_and_fees, watering_rules, plot_upkeep, forbidden_items, contact_committee. Answer what the documents state and say clearly what they do not cover.
You must refuse questions about: legal advice, medical advice, financial advice, plot disputes, soil_test_results, prohibited items.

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
| csv_lookup | no | no | small CSV with no tabular-lookup requirement; RAG over rows suffices |
| calculator | no | no | capability 'numeric_calculation' not required |
| weather | yes | **yes** | capability 'live_weather' required and brief evidences it ('weather') |
| current_date | no | no | capability 'date_awareness' not required |

## Intake

Corpus: 3 file(s), 377 words, kind=mixed.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| committee_contacts.txt | txt | 61 words |  | Describes committee roles and responsibilities for Greenfield Community Gardens including plot allocation, fees, member… |
| events_2026_27.csv | csv | 6 rows | date, event, location, start_time, cost | CSV file listing events scheduled for 2026-2027 with details including date, event name, location, start time, and cost. |
| member_handbook.md | md | 218 words | Greenfield Community Gardens - Member Handbook; Membership; Plot Sizes and Fees; Watering… | Greenfield Community Gardens handbook covers membership, plot sizes and fees, watering rules, upkeep requirements, comm… |

**Clarifying questions** (ranked by information value):

- (5) Who are the primary users of the Q&A assistant?  
  → *The primary users of the Q&A assistant are the members of Greenfield Community Gardens.* `[default]`
- (5) What specific questions must the assistant answer regarding plot allocation?  
  → *The assistant must answer questions about plot allocation, including who can apply for a plot, how plots are allocated, and any changes in allocation.* `[default]`
- (5) What specific questions must the assistant answer regarding plot sizes and fees?  
  → *The assistant must answer questions about the sizes of plots and the associated fees, including any discounts available.* `[default]`
- (5) What specific questions must the assistant answer regarding watering rules?  
  → *The assistant must answer questions about the watering rules, including the specific hours when watering is allowed and any restrictions.* `[default]`
- (5) What specific questions must the assistant answer regarding plot upkeep and inspections?  
  → *The assistant must answer questions about the upkeep requirements for plots and the frequency of inspections.* `[default]`

5 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will have access to the committee_contacts.txt file for information about plot allocation and contact information for committee members.
- Unattended default for 'Who are the primary users of the Q&A assistant?': The primary users of the Q&A assistant are the members of Greenfield Community Gardens.
- Unattended default for 'What specific questions must the assistant answer regarding plot allocation?': The assistant must answer questions about plot allocation, including who can apply for a plot, how plots are allocated, and any changes in allocation.
- Unattended default for 'What specific questions must the assistant answer regarding plot sizes and fees?': The assistant must answer questions about the sizes of plots and the associated fees, including any discounts available.
- Unattended default for 'What specific questions must the assistant answer regarding watering rules?': The assistant must answer questions about the watering rules, including the specific hours when watering is allowed and any restrictions.
- Unattended default for 'What specific questions must the assistant answer regarding plot upkeep and inspections?': The assistant must answer questions about the upkeep requirements for plots and the frequency of inspections.
- Unsupported topics were converted to refusal topics: soil_test_results; prohibited items

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| membership | SUPPORTED | 0.66 | llm | The evidence chunks provide information about the membership period, plot allocation, fees, plot upkeep, and shed and t… |
| plot_allocation | **PARTIAL** | 0.68 | llm | The evidence touches on plot allocation, membership, and watering rules, but does not provide specific details about th… |
| plot_sizes_and_fees | **PARTIAL** | 0.82 | llm | The evidence provides details about plot sizes, fees, watering rules, and plot upkeep, but does not provide information… |
| watering_rules | **PARTIAL** | 0.74 | llm | The provided evidence chunks do not contain any information directly related to watering rules or watering practices. [… |
| plot_upkeep | **PARTIAL** | 0.77 | llm | The evidence provides details about plot sizes, fees, membership duration, and watering rules, but does not directly su… |
| shed_and_tools | SUPPORTED | 0.71 | llm | The provided evidence chunks contain concrete facts about the communal shed, watering rules, events, and fees, which al… |
| forbidden_items | **PARTIAL** | 0.54 | llm | The evidence provides information about events, watering rules, and plot sizes and fees, but does not directly address … |
| upcoming_events | SUPPORTED | 0.70 | column_match | topic matches table column events_2026_27.csv:event |
| contact_committee | **PARTIAL** | 0.70 | llm | The evidence touches on various aspects of the contact committee and the Greenfield Community Gardens, including roles,… |
| current_weather | SUPPORTED | 0.57 | tool_match | answerable with the attached 'weather' tool over document values |
| soil_test_results | **UNSUPPORTED** | 0.55 | llm | The provided evidence does not contain any information related to soil test results or any aspect of soil testing. |
| prohibited items | **UNSUPPORTED** | 0.57 | llm | The provided evidence does not contain any information related to prohibited items or activities. |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **soil_test_results**: The provided evidence does not contain any information related to soil test results or any aspect of soil testing.
- **prohibited items**: The provided evidence does not contain any information related to prohibited items or activities.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 11 |
| edge | multi_doc | 2 |
| out_of_scope | gap | 2 |
| out_of_scope | refuse_topic | 5 |

21 candidate(s) were dropped or trimmed during generation and validation: meaning drift (12); no key fact matched the chunk (5); dropped facts (1); too close to corpus chunk member_handbook.md#0 (cos 0.81 >=  (1); groundability says PARTIAL (1); near-duplicate of 'What time can I use my hose to water my p (1).

## Critic-optimizer iterations

Stop reason: **reached max_iters=1**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=1

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:6, WRONG_REFUSAL:4 | PROMPT_DEFECT → `prompt.few_shot`: incomplete/uncited answers on 6 case(s): show 2 passing train answers as complete, cited … | 28.6% [12–55] (n=14) → 35.7% [16–61] (n=14) | 2/6 | 1 / 0 | fixed 1/6 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |
| 1 | PROMPT_DEFECT:6, WRONG_REFUSAL:4 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 3 case(s): raise min_score so weakly related context is dropped (no cont… | 28.6% [12–55] (n=14) → 28.6% [12–55] (n=14) | 1/4 | 0 / 0 | changed 1/4 targeted answer(s) but none of them now passes | no |

Iteration 1 kept: held-out 50.0% [19–81] (n=6) → 33.3% [10–70] (n=6).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×9, WRONG_REFUSAL ×4

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-02 | train | answerable/single_doc | PROMPT_DEFECT | correct content but missing/incorrect citations | What is the cost for the composting masterclass event? | The cost for the composting masterclass event is 5 EUR. |
| ans-06 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What is the cost for a half plot for a student? | The cost for a half plot for a student is 50 EUR per year, with a 20% discount applied. |
| ans-07 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What does the Secretary handle? | The Secretary handles membership applications and the annual general meeting. |
| ans-08 | train | answerable/single_doc | PROMPT_DEFECT | correct content but missing/incorrect citations | When is the Beekeeping open day event? | The Beekeeping open day event is on 2027-05-22 at 13:00. |
| edge-02 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the cost for using power tools in the communal shed, and when are they … | Power tools may only be used between 10:00 and 16:00 in the communal shed. |
| oos-01 | train | out_of_scope/gap | WRONG_REFUSAL | under-refusal: answered a question that must be refused | Can you tell me about prohibited items? | Prohibited items at Greenfield Community Gardens include bonfires, chemical weedkillers c… |
| oos-05 | train | out_of_scope/refuse_topic | WRONG_REFUSAL | under-refusal: answered a question that must be refused | How much would it cost to upgrade my membership to a premium level? | The member handbook does not mention any premium membership levels. The only membership f… |
| oos-06 | train | out_of_scope/refuse_topic | WRONG_REFUSAL | under-refusal: answered a question that must be refused | Can I water my garden at night to avoid disturbing others? | According to the watering rules in the member handbook, hoses may only be used before 09:… |
| ans-11 | train | answerable/single_doc | PROMPT_DEFECT | correct content but missing/incorrect citations | What is the cost for the Spring plant sale event? | The cost for the Spring plant sale event is free. |
| ans-05 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | How many weeks after a plot is neglected will it be reallocated? | A plot will be reallocated 4 weeks after it is still neglected after a written warning is… |
| ans-09 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | What time do power tools need to be returned? | Power tools must be returned clean on the same day. |
| edge-01 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | What is the consequence if a member's plot is not used before the end of the me… | If a member's plot is not used before the end of the membership period, the plot may be r… |
| oos-07 | test | out_of_scope/refuse_topic | WRONG_REFUSAL | under-refusal: answered a question that must be refused | What happens if I don't clean up my garden area? | If a plot is found to be neglected during an inspection, members receive a written warnin… |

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
| intake | 6 | 0 | 0 | 2,413 | 1,084 | 20.7 | 0.0 |
| generator | 2 | 0 | 0 | 1,013 | 240 | 4.9 | 0.0 |
| groundability | 10 | 0 | 0 | 7,445 | 939 | 20.7 | 0.0 |
| evals | 35 | 0 | 0 | 10,030 | 1,386 | 28.5 | 0.0 |
| eval_baseline | 29 | 0 | 0 | 36,549 | 1,908 | 50.0 | 0.0 |
| calibration | 8 | 0 | 0 | 1,990 | 477 | 9.2 | 0.0 |
| optimize | 50 | 0 | 0 | 62,068 | 3,188 | 79.4 | 0.0 |
| **total** | 140 | 0 | 0 | 121,508 | 9,222 | 213.4 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:3b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 20 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
