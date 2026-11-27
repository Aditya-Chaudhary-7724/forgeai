# ForgeAI build report: `20261127-195931_greenfield-community-gardens-wan`

- **Agent:** Greenfield Community Gardens Assistant (`assistant-provides-infor-20261127-195931`), definition v3
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 37 cases (25 train / 12 held-out test), sha256 `6ee44ee3887ee63c…`, frozen 2026-11-27T14:32:22+00:00
- **Wall time:** 18.3 min; **LLM calls:** 370 (0 served from the disk cache); **tokens:** 361,194

## Brief

> Greenfield Community Gardens wants a friendly helper for its members. It should answer questions about membership and plot allocation, plot sizes and fees (including discounts), watering rules, plot upkeep and inspections, the shed and tools, what is not allowed on site, upcoming events, and which committee member to contact for what. Members often check whether it is a good day for watering, so it should be able to tell them the current weather at the gardens in Leeds. It should also tell members the latest soil test results for their individual plot.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 81.1% [66–91] (n=37) | 76.0% [57–89] (n=25) | 91.7% [65–99] (n=12) | 84.2% [62–94] (n=19) | 83.3% [55–95] (n=12) | 66.7% [30–90] (n=6) |
| final (v3) | 83.8% [69–92] (n=37) | 84.0% [65–94] (n=25) | 83.3% [55–95] (n=12) | 84.2% [62–94] (n=19) | 100.0% [76–100] (n=12) | 50.0% [19–81] (n=6) |

Noise: with n=37 the overall score could plausibly lie anywhere from 69% to 92%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 12 cases, so one case moves its score by 8.3 points. Small differences are noise.
- The held-out test score (83.3%) is **lower** than train (84.0%). Some of the train gains may not generalise.
- In 1 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** weather
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=6, top_k=6, weights dense=0.5/bm25=0.5, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=False, strip_ungrounded=False, few-shot examples=3
- **Refusal topics:** legal advice, medical advice, financial advice beyond plot refunds, historical weather data, soil test results; 1 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Greenfield Community Gardens assistant for members. You help them with membership questions, plot allocation, fees, watering rules, plot upkeep, shed and tools, prohibited items, upcoming events, and committee member contacts in a professional and concise way.

### Scope
The assistant provides information and answers questions for Greenfield Community Gardens members regarding membership, plot allocation, fees, watering rules, plot upkeep, shed and tools, prohibited items, upcoming events, and committee member contacts.
You can answer questions about: membership questions, plot allocation, plot sizes and fees, watering rules, plot upkeep and inspections, shed and tools, prohibited activities, upcoming events, committee member contacts, weather updates, membership requirements, prohibited items.
Coverage is partial for: plot upkeep and inspections, prohibited activities, committee member contacts, prohibited items. Answer what the documents state and say clearly what they do not cover.
You must refuse questions about: legal advice, medical advice, financial advice beyond plot refunds, historical weather data, soil test results.

### Rules
- Answer only from the CONTEXT passages and tool results you are given; never use outside knowledge.
- If the context does not contain the answer, refuse using the refusal template instead of guessing.
- Quote figures (amounts, days, limits, dates, codes) exactly as written in the documents.
- Cite the chunk ids of every passage you used.
- Refuse questions that are outside the listed scope or that ask about topics the documents do not cover, even when they sound related to the domain.
```
</details>

### Tool selection (the LLM proposes, a deterministic filter decides)

| tool | proposed by LLM | attached | reason |
|---|---|---|---|
| csv_lookup | yes | no | small CSV with no tabular-lookup requirement; RAG over rows suffices |
| calculator | no | no | capability 'numeric_calculation' not required |
| weather | yes | **yes** | capability 'live_weather' required and brief evidences it ('weather') |
| current_date | no | no | capability 'date_awareness' not required |

## Intake

Corpus: 3 file(s), 377 words, kind=mixed.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| committee_contacts.txt | txt | 61 words |  | Greenfield Community Gardens committee roles include plot allocation, finance, membership, and site management. Refunds… |
| events_2026_27.csv | csv | 6 rows | date, event, location, start_time, cost | Summary of events for 2026-2027 including workshops, swaps, meetings, and sales with free and paid admission details. |
| member_handbook.md | md | 218 words | Greenfield Community Gardens - Member Handbook; Membership; Plot Sizes and Fees; Watering… | This handbook covers membership, plot sizes and fees, watering rules, plot upkeep, and prohibited items for Greenfield … |

**Clarifying questions** (ranked by information value):

- (5) Does the assistant need to provide real-time weather updates or can it rely on pre-stored information?  
  → *The assistant should rely on pre-stored information as it does not mention real-time weather updates.* `[default]`
- (5) Should the assistant be able to answer questions about soil test results for specific plots, or is it sufficient to provide general information?  
  → *The assistant should be able to answer questions about soil test results for specific plots, as this is mentioned in the brief.* `[default]`
- (4) Are there any specific rules or guidelines for contacting committee members, and should the assistant include this information?  
  → *The assistant should include general guidelines for contacting committee members, as mentioned in the committee_contacts.txt document.* `[default]`
- (4) Is there a need for the assistant to provide historical weather data or only current weather conditions?  
  → *The assistant should provide current weather conditions, as it does not mention historical data.* `[default]`
- (3) Are there any specific formatting requirements for the answers, such as HTML, plain text, or a specific template?  
  → *The assistant should provide answers in plain text, as no specific format is mentioned.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will rely on pre-stored information for weather updates.
- The assistant will provide specific soil test results for individual plots.
- The assistant will include general guidelines for contacting committee members.
- The assistant will provide answers in plain text.
- brief explicitly requests 'weather updates'; removed from refusals ['real-time weather updates'] so the groundability guard decides
- brief explicitly requests 'soil test results'; removed from refusals ['specific soil test results for non-specific plots'] so the groundability guard decides
- Unattended default for 'Does the assistant need to provide real-time weather updates or can it rely on pre-stored information?': The assistant should rely on pre-stored information as it does not mention real-time weather updates.
- Unattended default for 'Should the assistant be able to answer questions about soil test results for specific plots, or is it sufficient to provide general information?': The assistant should be able to answer questions about soil test results for specific plots, as this is mentioned in the brief.
- Unattended default for 'Are there any specific rules or guidelines for contacting committee members, and should the assistant include this information?': The assistant should include general guidelines for contacting committee members, as mentioned in the committee_contacts.txt document.
- Unattended default for 'Is there a need for the assistant to provide historical weather data or only current weather conditions?': The assistant should provide current weather conditions, as it does not mention historical data.
- Unattended default for 'Are there any specific formatting requirements for the answers, such as HTML, plain text, or a specific template?': The assistant should provide answers in plain text, as no specific format is mentioned.
- Unsupported topics were converted to refusal topics: soil test results

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| membership questions | SUPPORTED | 0.66 | llm | The evidence provides clear information on membership periods, plot allocation, fees, and plot upkeep rules. |
| plot allocation | SUPPORTED | 0.68 | llm | These chunks cover plot allocation rules, fees, and upkeep requirements. |
| plot sizes and fees | SUPPORTED | 0.83 | llm | The chunk directly states the plot sizes and associated fees. |
| watering rules | SUPPORTED | 0.74 | llm | The evidence directly addresses watering rules, including times and restrictions during droughts. |
| plot upkeep and inspections | **PARTIAL** | 0.75 | llm | The evidence mentions plot inspections and warnings but does not provide details about the frequency or specific aspect… |
| shed and tools | SUPPORTED | 0.72 | llm | The evidence directly addresses the availability and usage rules of the communal shed and tools. |
| prohibited activities | **PARTIAL** | 0.60 | llm | The evidence mentions prohibited items and activities, but does not comprehensively cover all prohibited activities rel… |
| upcoming events | SUPPORTED | 0.71 | column_match | topic matches table column events_2026_27.csv:event |
| committee member contacts | **PARTIAL** | 0.70 | llm | None of the provided evidence chunks contain information about committee member contacts. [conflict: LLM says unsupport… |
| weather updates | SUPPORTED | 0.61 | tool_match | answerable with the attached 'weather' tool over document values |
| soil test results | **UNSUPPORTED** | 0.55 | llm | None of the provided evidence chunks contain information about soil test results. |
| membership requirements | SUPPORTED | 0.64 | llm | The evidence provides clear rules for membership, including plot allocation, fees, and discounts. |
| prohibited items | **PARTIAL** | 0.57 | llm | The evidence directly states that prohibited items include bonfires, chemical weedkillers containing glyphosate, and ke… |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **soil test results**: None of the provided evidence chunks contain information about soil test results.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 19 |
| edge | ambiguous | 4 |
| edge | multi_doc | 2 |
| out_of_scope | adjacent | 7 |
| out_of_scope | gap | 1 |
| out_of_scope | refuse_topic | 4 |

9 candidate(s) were dropped or trimmed during generation and validation: dropped facts (2); meaning drift (2); facts missing from one passage (1); rephrasing is identical to the original (1); near-duplicate of 'Who is responsible for handling plot fee  (1); near-duplicate of 'When can I use my hose without violating  (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=3

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:4, WRONG_REFUSAL:2 | PROMPT_DEFECT → `prompt.few_shot`: incomplete/uncited answers on 4 case(s): show 3 passing train answers as complete, cited … | 76.0% [57–89] (n=25) → 80.0% [61–91] (n=25) | 3/4 | 0 / 0 | changed 3/4 targeted answer(s) but none of them now passes | **yes** |
| 1 | PROMPT_DEFECT:4, WRONG_REFUSAL:2 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 2 case(s): raise min_score so weakly related context is dropped (no cont… | 76.0% [57–89] (n=25) → 76.0% [57–89] (n=25) | 0/2 | 0 / 0 | no observable effect: the agent produced identical answers on all 2 targeted case(s) | no |
| 2 | PROMPT_DEFECT:4, WRONG_REFUSAL:1 | PROMPT_DEFECT → `contract.format`: bullet format makes multi-fact answers more complete | 80.0% [61–91] (n=25) → 80.0% [61–91] (n=25) | 0/4 | 0 / 0 | no observable effect: the agent produced identical answers on all 4 targeted case(s) | no |
| 2 | PROMPT_DEFECT:4, WRONG_REFUSAL:1 | WRONG_REFUSAL → `refusal.examples`: under-refusal on 1 case(s): add 1 refusal example(s) and a scope clause | 80.0% [61–91] (n=25) → 84.0% [65–94] (n=25) | 1/1 | 1 / 0 | fixed 1/1 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |
| 3 | PROMPT_DEFECT:4 | PROMPT_DEFECT → `prompt.completeness_rule`: completeness defect on 3 case(s) (llm_critic) | 84.0% [65–94] (n=25) → 84.0% [65–94] (n=25) | 1/4 | 0 / 0 | changed 1/4 targeted answer(s) but none of them now passes | no |

Iteration 1 kept: held-out 91.7% [65–99] (n=12) → 83.3% [55–95] (n=12).

Iteration 2 kept: held-out 83.3% [55–95] (n=12) → 83.3% [55–95] (n=12).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×6

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-02 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 67%) | When is the composting masterclass and how much does it cost? | The composting masterclass is on 2027-03-06 and costs 5 EUR. |
| ans-15 | train | answerable/single_doc | PROMPT_DEFECT | correct content but missing/incorrect citations | What happens if I surrender my plot before May 1st? | If you surrender your plot before 1 May, you are eligible for a refund. Refunds are only … |
| edge-01 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the process for new members to get a plot and when can refunds be reque… | New members are allocated plots from the waiting list in order of application, with each … |
| edge-02 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | What action can be taken if a member's plot is neglected for 4 weeks after rece… | If a member's plot is neglected for 4 weeks after receiving a written warning, the plot m… |
| ans-10 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | Are there any restrictions on when I can use the water butt during a drought? | During a declared drought, the use of hoses is suspended entirely and watering cans must … |
| edge-04 | test | edge/ambiguous | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 67%) | Composting class date and price? | The composting masterclass is on 2027-03-06 and costs 5 EUR. |

## Judge calibration

Synthetic probes were built on 4 answerable case(s). Each probe is a known-good answer, a hallucinated-fact answer or a wrong refusal.

| probe | expected | full judge catch/pass rate | LLM-only catch rate |
|---|---|---|---|
| hallucinated fact | FAIL | 100.0% caught | 50.0% |
| wrong refusal | FAIL | 100.0% caught | n/a (deterministic) |
| known good | PASS | 100.0% passed | - |

The gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.

## Token and latency spend

| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |
|---|---|---|---|---|---|---|---|
| intake | 6 | 0 | 0 | 2,416 | 964 | 43.8 | 0.0 |
| generator | 2 | 0 | 0 | 982 | 176 | 8.0 | 0.0 |
| groundability | 11 | 0 | 0 | 7,858 | 529 | 30.1 | 0.0 |
| evals | 42 | 0 | 0 | 15,616 | 1,774 | 81.9 | 0.0 |
| eval_baseline | 60 | 0 | 0 | 58,076 | 3,617 | 184.5 | 0.0 |
| calibration | 8 | 0 | 0 | 2,140 | 387 | 15.5 | 0.0 |
| optimize | 241 | 0 | 0 | 252,669 | 13,990 | 717.5 | 0.0 |
| **total** | 370 | 0 | 0 | 339,757 | 21,437 | 1081.4 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 37 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
