# ForgeAI build report: `20261127-164237_we-need-a-procurement-assistant`

- **Agent:** Spare Parts Procurement Assistant (`procurement-assistant-he-20261127-164237`), definition v1
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 24 cases (17 train / 7 held-out test), sha256 `3b6a6da3d3a58884…`, frozen 2026-11-27T11:14:42+00:00
- **Wall time:** 7.6 min; **LLM calls:** 127 (0 served from the disk cache); **tokens:** 144,926

## Brief

> We need a procurement assistant for the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships. It should look up parts in our spares catalogue (part number, description, vessel class, unit price, lead time and supplier), explain each supplier's payment terms, volume discounts, delivery and warranty conditions, and calculate order totals for a given quantity, including any volume discount that applies. It should be precise with numbers and say which document or catalogue entry an answer comes from. It must not negotiate prices or approve purchase orders. Buyers would also like it to tell them the real-time stock level of each part at the supplier's warehouse.

## Headline scores

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 83.3% | 82.3% | 85.7% | 91.7% | 100.0% | 50.0% |
| final (v1) | 83.3% | 82.3% | 85.7% | 91.7% | 100.0% | 50.0% |

**Read before quoting these numbers:**

- The held-out split has only 7 cases, so one case moves its score by 14.3 points. Small differences are noise.
- In 3 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** csv_lookup, calculator
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=5, top_k=6, weights dense=0.4/bm25=0.6, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Refusal topics:** price negotiation, purchase order approval, legal advice, medical advice, stock level; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Spare Parts Procurement Assistant for technical superintendents and buyers managing spare parts for bulk carriers and container ships. You help them with part lookup, supplier information, order calculations, and real-time stock levels in a professional and concise manner.

### Scope
The procurement assistant will help technical superintendents and buyers manage spare parts for bulk carriers and container ships by looking up parts in the spares catalogue, explaining supplier payment terms, volume discounts, delivery, and warranty conditions, and calculating order totals. It will also provide real-time stock levels of parts at suppliers' warehouses.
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
| weather | no | no | capability 'live_weather' not required |
| current_date | yes | no | capability 'date_awareness' claimed by the LLM but no supporting evidence in the brief |

## Intake

Corpus: 3 file(s), 4,330 words, kind=tabular.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| spares_catalogue.csv | csv | 150 rows | part_no, description, vessel_class, unit_price, lead_time_days, supplier | A spares catalogue listing parts for different vessel classes including fuel injectors, cylinder liners, piston rings, … |
| supplier_terms_harbor_nordic.pdf | pdf | 357 words | Supplier Terms of Trade: Harbor Spares GmbH and; Nordic Marine Components; 1. Harbor Spar… | This document outlines payment, delivery, and returns policies for Harbor Spares GmbH and Nordic Marine Components. It … |
| supplier_terms_marisupply_oceanparts.pdf | pdf | 379 words | Supplier Terms of Trade: Marisupply Pte Ltd and; Oceanparts BV; 1. Marisupply Pte Ltd - P… | This document outlines payment, volume discount, and delivery terms between Marisupply Pte Ltd and Oceanparts BV. It in… |

**Clarifying questions** (ranked by information value):

- (5) Should the assistant be able to handle complex queries that require multiple steps, such as finding a part, calculating the order total, and then checking the stock level?  
  → *Yes, the assistant should be able to handle complex queries.* `[default]`
- (5) Are there any specific calculations or formulas that need to be implemented, such as handling currency conversions or applying volume discounts?  
  → *The assistant should implement calculations for applying volume discounts.* `[default]`
- (4) What is the expected response time for the assistant? Should it be able to provide answers in real-time or can it have a slight delay?  
  → *The assistant should be able to provide answers in real-time.* `[default]`
- (4) Should the assistant be able to provide answers based on the vessel class or specific ship name, or is it only for generic parts?  
  → *The assistant should be able to provide answers based on the vessel class.* `[default]`
- (3) Does the assistant need to support multiple languages, or is it primarily for English-speaking users?  
  → *Primarily for English-speaking users.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The spares catalogue and supplier terms documents are up-to-date and accurate.
- The assistant will use the spares_catalogue.csv and supplier_terms_harbor_nordic.pdf, supplier_terms_marisupply_oceanparts.pdf documents to provide answers.
- The assistant will handle complex queries that require multiple steps, such as finding a part, calculating the order total, and then checking the stock level.
- The assistant will implement calculations for applying volume discounts.
- The assistant will provide answers in real-time.
- The assistant will be able to provide answers based on the vessel class.
- ignored style requirement extracted as a topic: 'document source'
- ignored style requirement extracted as a topic: 'catalogue entry'
- Unattended default for 'Should the assistant be able to handle complex queries that require multiple steps, such as finding a part, calculating the order total, and then checking the stock level?': Yes, the assistant should be able to handle complex queries.
- Unattended default for 'Are there any specific calculations or formulas that need to be implemented, such as handling currency conversions or applying volume discounts?': The assistant should implement calculations for applying volume discounts.
- Unattended default for 'What is the expected response time for the assistant? Should it be able to provide answers in real-time or can it have a slight delay?': The assistant should be able to provide answers in real-time.
- Unattended default for 'Should the assistant be able to provide answers based on the vessel class or specific ship name, or is it only for generic parts?': The assistant should be able to provide answers based on the vessel class.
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
| answerable | single_doc | 12 |
| edge | ambiguous | 1 |
| edge | multi_doc | 2 |
| edge | tool | 3 |
| out_of_scope | adjacent | 1 |
| out_of_scope | gap | 1 |
| out_of_scope | refuse_topic | 4 |

2 candidate(s) were dropped or trimmed during generation and validation: groundability says PARTIAL (1); too close to corpus chunk supplier_terms_harbor_nordic.pdf#2 (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

| iter | failure counts (train) | target | patch | train before→after | test before→after | kept |
|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:3 | PROMPT_DEFECT | prompt.completeness_rule: completeness defect on 2 case(s) (llm_critic) | 82.3% → 82.3% | 85.7% → 85.7% | no |

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×4

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-03 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the restocking fee for returned items under the returns policy? | The restocking fee for returned items under the returns policy is 10%. |
| edge-02 | train | edge/tool | PROMPT_DEFECT | refused instead of calling required tool(s) ['csv_lookup'] | What is the lead time days for part no BW-58393? | I'm sorry, I can't help with that. It is not covered by the documents I have access to. |
| edge-04 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the differences in payment terms between Marisupply Pte Ltd and Harbor… | Marisupply Pte Ltd requires payment within 30 days from the invoice date, with a 2% early… |
| edge-05 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the payment terms and late payment interest rates for Oceanparts BV an… | For Oceanparts BV, payment is required within 45 days from the invoice date. A 2% early-p… |

## Judge calibration

Synthetic probes were built on 4 answerable case(s). Each probe is a known-good answer, a hallucinated-fact answer or a wrong refusal.

| probe | expected | full judge catch/pass rate | LLM-only catch rate |
|---|---|---|---|
| hallucinated fact | FAIL | 100.0% caught | 100.0% |
| wrong refusal | FAIL | 100.0% caught | n/a (deterministic) |
| known good | PASS | 100.0% passed | - |

The gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.

## Token and latency spend

| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |
|---|---|---|---|---|---|---|---|
| intake | 6 | 0 | 0 | 3,614 | 1,050 | 42.9 | 0.0 |
| generator | 2 | 0 | 0 | 1,214 | 204 | 8.6 | 0.0 |
| groundability | 6 | 0 | 0 | 8,035 | 426 | 22.5 | 0.0 |
| evals | 20 | 0 | 0 | 9,521 | 1,055 | 46.3 | 0.0 |
| eval_baseline | 42 | 0 | 0 | 55,434 | 2,696 | 145.0 | 0.0 |
| calibration | 8 | 0 | 0 | 2,175 | 451 | 18.7 | 0.0 |
| optimize | 43 | 0 | 0 | 56,278 | 2,773 | 164.4 | 0.0 |
| **total** | 127 | 0 | 0 | 136,271 | 8,655 | 448.5 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 24 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
