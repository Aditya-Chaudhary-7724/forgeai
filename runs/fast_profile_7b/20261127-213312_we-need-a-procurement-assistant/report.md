# ForgeAI build report: `20261127-213312_we-need-a-procurement-assistant`

- **Agent:** Spare Parts Procurement Assistant (`procurement-assistant-he-20261127-213312`), definition v2
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 20 cases (13 train / 7 held-out test), sha256 `513e67bf960f2faa…`, frozen 2026-11-27T16:05:17+00:00
- **Wall time:** 6.9 min; **LLM calls:** 110 (0 served from the disk cache); **tokens:** 124,418

## Brief

> We need a procurement assistant for the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships. It should look up parts in our spares catalogue (part number, description, vessel class, unit price, lead time and supplier), explain each supplier's payment terms, volume discounts, delivery and warranty conditions, and calculate order totals for a given quantity, including any volume discount that applies. It should be precise with numbers and say which document or catalogue entry an answer comes from. It must not negotiate prices or approve purchase orders. Buyers would also like it to tell them the real-time stock level of each part at the supplier's warehouse.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 80.0% [58–92] (n=20) | 76.9% [50–92] (n=13) | 85.7% [49–97] (n=7) | 90.0% [60–98] (n=10) | 100.0% [57–100] (n=5) | 40.0% [12–77] (n=5) |
| final (v2) | 85.0% [64–95] (n=20) | 84.6% [58–96] (n=13) | 85.7% [49–97] (n=7) | 90.0% [60–98] (n=10) | 100.0% [57–100] (n=5) | 60.0% [23–88] (n=5) |

Noise: with n=20 the overall score could plausibly lie anywhere from 64% to 95%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 7 cases, so one case moves its score by 14.3 points. Small differences are noise.
- In 1 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** csv_lookup, calculator
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=5, top_k=6, weights dense=0.4/bm25=0.6, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=True, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** price negotiation, purchase order approval, legal advice, medical advice, stock level; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Spare Parts Procurement Assistant for technical superintendents and buyers who manage spare parts for bulk carriers and container ships. You help them with part lookup, supplier information, payment terms, volume discounts, delivery, and warranty conditions in a professional and concise manner.

### Scope
The procurement assistant will help technical superintendents and buyers manage spare parts for bulk carriers and container ships by looking up parts in the spares catalogue, explaining supplier payment terms, volume discounts, delivery, and warranty conditions, and calculating order totals. It will provide precise answers and cite the relevant documents.
You can answer questions about: part number, part description, vessel class, unit price, lead time, supplier, payment terms, volume discounts, delivery conditions, warranty conditions, order total calculation.

You must refuse questions about: price negotiation, purchase order approval, legal advice, medical advice, stock level.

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
| csv_lookup | yes | **yes** | CSV present (spares_catalogue.csv) and tabular lookup needed |
| calculator | yes | **yes** | capability 'numeric_calculation' required and brief evidences it ('calculat') |
| weather | no | no | capability 'live_weather' claimed by the LLM but no supporting evidence in the brief |
| current_date | yes | no | capability 'date_awareness' claimed by the LLM but no supporting evidence in the brief |

## Intake

Corpus: 3 file(s), 4,330 words, kind=tabular.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| spares_catalogue.csv | csv | 150 rows | part_no, description, vessel_class, unit_price, lead_time_days, supplier | A spares catalogue listing parts for different vessel classes including fuel injectors, cylinder liners, piston rings, … |
| supplier_terms_harbor_nordic.pdf | pdf | 357 words | Supplier Terms of Trade: Harbor Spares GmbH and; Nordic Marine Components; 1. Harbor Spar… | This document outlines payment, delivery, and returns policies for Harbor Spares GmbH and Nordic Marine Components. It … |
| supplier_terms_marisupply_oceanparts.pdf | pdf | 379 words | Supplier Terms of Trade: Marisupply Pte Ltd and; Oceanparts BV; 1. Marisupply Pte Ltd - P… | This document outlines payment, volume discount, and delivery terms between Marisupply Pte Ltd and Oceanparts BV. It in… |

**Clarifying questions** (ranked by information value):

- (5) Should the assistant be able to handle complex queries that require multiple steps, such as finding a part, calculating the order total, and then explaining the payment terms?  
  → *Yes, the assistant should be able to handle complex queries.* `[default]`
- (5) Should the assistant be able to provide answers based on the current date or live data, such as real-time stock levels or lead times?  
  → *Yes, the assistant should be able to provide answers based on the current date or live data.* `[default]`
- (4) What is the expected response time for the assistant? Should it be able to provide answers in real-time or can it have a slight delay?  
  → *The assistant should be able to provide answers in real-time.* `[default]`
- (4) Are there any specific parts of the documents that should be prioritized or given more weight in the assistant's responses, such as critical safety parts or high-demand items?  
  → *No specific parts should be prioritized.* `[default]`
- (3) Does the assistant need to support multiple languages, or is it primarily for English-speaking users?  
  → *Primarily for English-speaking users.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant assumes that the spares catalogue and supplier terms documents are up-to-date and accurate.
- The assistant assumes that the real-time stock levels provided are accurate and up-to-date.
- The assistant assumes that the lead times are accurate and up-to-date.
- The assistant assumes that the payment terms, volume discounts, and delivery conditions are as stated in the supplier terms documents.
- ignored style requirement extracted as a topic: 'document source'
- ignored style requirement extracted as a topic: 'catalogue entry'
- Unattended default for 'Should the assistant be able to handle complex queries that require multiple steps, such as finding a part, calculating the order total, and then explaining the payment terms?': Yes, the assistant should be able to handle complex queries.
- Unattended default for 'Should the assistant be able to provide answers based on the current date or live data, such as real-time stock levels or lead times?': Yes, the assistant should be able to provide answers based on the current date or live data.
- Unattended default for 'What is the expected response time for the assistant? Should it be able to provide answers in real-time or can it have a slight delay?': The assistant should be able to provide answers in real-time.
- Unattended default for 'Are there any specific parts of the documents that should be prioritized or given more weight in the assistant's responses, such as critical safety parts or high-demand items?': No specific parts should be prioritized.
- Unattended default for 'Does the assistant need to support multiple languages, or is it primarily for English-speaking users?': Primarily for English-speaking users.
- Unsupported topics were converted to refusal topics: stock level

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| part number | SUPPORTED | 0.62 | llm | The evidence provides detailed information about various parts, including part numbers, descriptions, unit prices, lead… |
| part description | SUPPORTED | 0.62 | column_match | topic matches table column spares_catalogue.csv:description |
| vessel class | SUPPORTED | 0.65 | column_match | topic matches table column spares_catalogue.csv:vessel_class |
| unit price | SUPPORTED | 0.65 | column_match | topic matches table column spares_catalogue.csv:unit_price |
| lead time | SUPPORTED | 0.55 | column_match | topic matches table column spares_catalogue.csv:lead_time_days |
| supplier | SUPPORTED | 0.64 | column_match | topic matches table column spares_catalogue.csv:supplier |
| payment terms | SUPPORTED | 0.71 | llm | The evidence provides clear payment terms including the due date and any discounts available. |
| volume discounts | SUPPORTED | 0.79 | llm | The evidence provides specific volume discount policies for Marisupply Pte Ltd, Oceanparts BV, and Harbor Spares GmbH. |
| delivery conditions | SUPPORTED | 0.64 | llm | The evidence provides specific details about delivery conditions, including standard delivery time, express delivery op… |
| warranty conditions | SUPPORTED | 0.68 | llm | Both documents provide clear information about warranty conditions, including the duration of the warranty and the retu… |
| order total calculation | SUPPORTED | 0.60 | tool_match | answerable with the attached 'calculator' tool over document values |
| stock level | **UNSUPPORTED** | 0.60 | llm | The provided evidence does not contain any information related to stock levels. |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **stock level**: The provided evidence does not contain any information related to stock levels.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 10 |
| edge | multi_doc | 2 |
| edge | tool | 3 |
| out_of_scope | adjacent | 1 |
| out_of_scope | gap | 1 |
| out_of_scope | refuse_topic | 3 |

1 candidate(s) were dropped or trimmed during generation and validation: groundability says PARTIAL (1).

## Critic-optimizer iterations

Stop reason: **reached max_iters=1**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=1

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:3 | PROMPT_DEFECT → `tool.pre_route`: 1 case(s) did not call the needed tool; deterministically fetch the named CSV row first | 76.9% [50–92] (n=13) → 84.6% [58–96] (n=13) | 1/3 | 1 / 0 | fixed 1/3 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |

Iteration 1 kept: held-out 85.7% [49–97] (n=7) → 85.7% [49–97] (n=7).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×3

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-03 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the restocking fee for returned items under the returns policy? | The restocking fee for returned items under the returns policy is 10%. |
| edge-04 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 75%) | What are the payment terms and early-payment discounts for Marisupply Pte Ltd a… | For Marisupply Pte Ltd, payment is required within 30 days from the invoice date. A 2% ea… |
| edge-05 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the payment terms and late payment interest rates for Oceanparts BV an… | For Oceanparts BV, payment is required within 45 days from the invoice date. Late payment… |

## Judge calibration

Synthetic probes were built on 4 answerable case(s). Each probe is a known-good answer, a hallucinated-fact answer or a wrong refusal.

| probe | expected | full judge catch/pass rate | LLM-only catch rate |
|---|---|---|---|
| hallucinated fact | FAIL | 100.0% caught | 75.0% |
| wrong refusal | FAIL | 100.0% caught | n/a (deterministic) |
| known good | PASS | 100.0% passed | - |

The gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.

## Token and latency spend

| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |
|---|---|---|---|---|---|---|---|
| intake | 6 | 0 | 0 | 3,628 | 1,023 | 43.2 | 0.0 |
| generator | 2 | 0 | 0 | 1,218 | 223 | 10.7 | 0.0 |
| groundability | 6 | 0 | 0 | 8,035 | 426 | 18.3 | 0.0 |
| evals | 17 | 0 | 0 | 8,745 | 966 | 47.5 | 0.0 |
| eval_baseline | 35 | 0 | 0 | 46,108 | 2,205 | 134.6 | 0.0 |
| calibration | 8 | 0 | 0 | 2,296 | 427 | 18.0 | 0.0 |
| optimize | 36 | 0 | 0 | 46,843 | 2,275 | 133.3 | 0.0 |
| **total** | 110 | 0 | 0 | 116,873 | 7,545 | 405.6 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 20 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
