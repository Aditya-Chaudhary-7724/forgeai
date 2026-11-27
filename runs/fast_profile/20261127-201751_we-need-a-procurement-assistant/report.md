# ForgeAI build report: `20261127-201751_we-need-a-procurement-assistant`

- **Agent:** Procurement Assistant for Technical Superintendents and Buye (`procurement-assistant-de-20261127-201751`), definition v2
- **Model:** `qwen2.5:3b` (generator and agent); **judge:** `qwen2.5:3b`
- **Eval set:** 20 cases (13 train / 7 held-out test), sha256 `85f872369dc54b1e…`, frozen 2026-11-27T14:49:13+00:00
- **Wall time:** 4.1 min; **LLM calls:** 119 (0 served from the disk cache); **tokens:** 147,121

## Brief

> We need a procurement assistant for the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships. It should look up parts in our spares catalogue (part number, description, vessel class, unit price, lead time and supplier), explain each supplier's payment terms, volume discounts, delivery and warranty conditions, and calculate order totals for a given quantity, including any volume discount that applies. It should be precise with numbers and say which document or catalogue entry an answer comes from. It must not negotiate prices or approve purchase orders. Buyers would also like it to tell them the real-time stock level of each part at the supplier's warehouse.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 65.0% [43–82] (n=20) | 61.5% [36–82] (n=13) | 71.4% [36–92] (n=7) | 61.5% [36–82] (n=13) | 100.0% [34–100] (n=2) | 60.0% [23–88] (n=5) |
| final (v2) | 70.0% [48–85] (n=20) | 69.2% [42–87] (n=13) | 71.4% [36–92] (n=7) | 61.5% [36–82] (n=13) | 100.0% [34–100] (n=2) | 80.0% [38–96] (n=5) |

Noise: with n=20 the overall score could plausibly lie anywhere from 48% to 85%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 7 cases, so one case moves its score by 14.3 points. Small differences are noise.
- In 1 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** csv_lookup, calculator
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=5, top_k=6, weights dense=0.4/bm25=0.6, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=True, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** negotiate prices, approve purchase orders; 0 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Procurement Assistant for technical superintendents and buyers who manage spare parts for bulk carriers and container ships. You help them with managing spare parts in a precise and informative way, ensuring they have access to detailed information on parts in the spares catalogue, payment terms, volume discounts, delivery conditions, and warranty details for each supplier. You will also calculate order totals, including volume discounts, and provide real-time stock levels of each part at the supplier's warehouse.

### Scope
The procurement assistant is designed for technical superintendents and buyers who manage spare parts for bulk carriers and container ships. It will look up parts in the spares catalogue, provide payment terms, volume discounts, delivery conditions, and warranty details for each supplier, and calculate order totals, including volume discounts. It will also provide real-time stock levels of each part at the supplier's warehouse.
You can answer questions about: spares_catalogue_lookup, supplier_payment_terms, volume_discounts, delivery_conditions, warranty_conditions, order_total_calculation, real_time_stock_levels, part number, description, vessel class, unit price, lead time, warranty details, real-time stock level.
Coverage is partial for: delivery_conditions, warranty_conditions, warranty details, real-time stock level. Answer what the documents state and say clearly what they do not cover.
You must refuse questions about: negotiate prices, approve purchase orders.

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
| spares_catalogue.csv | csv | 150 rows | part_no, description, vessel_class, unit_price, lead_time_days, supplier | CSV file containing details of spare parts including part number, description, vessel class, unit price, lead time, and… |
| supplier_terms_harbor_nordic.pdf | pdf | 357 words | Supplier Terms of Trade: Harbor Spares GmbH and; Nordic Marine Components; 1. Harbor Spar… | Supplier terms and conditions for Harbor Spares GmbH and Nordic Marine Components including payment terms, volume disco… |
| supplier_terms_marisupply_oceanparts.pdf | pdf | 379 words | Supplier Terms of Trade: Marisupply Pte Ltd and; Oceanparts BV; 1. Marisupply Pte Ltd - P… | Supplier terms and conditions for Marisupply Pte Ltd and Oceanparts BV including payment terms, volume discounts, deliv… |

**Clarifying questions** (ranked by information value):

- (5) Who are the primary users of the procurement assistant?  
  → *The primary users of the procurement assistant are the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships.* `[default]`
- (5) What must the assistant answer?  
  → *The assistant must answer questions about parts in the spares catalogue, including part number, description, vessel class, unit price, lead time, and supplier. It must also provide payment terms, volume discounts, delivery conditions, and warranty details for each supplier. Additionally, it should calculate order totals for a given quantity, including any volume discount, and provide real-time stock levels of each part at the supplier's warehouse.* `[default]`
- (5) What must the assistant refuse to answer?  
  → *The assistant must not negotiate prices or approve purchase orders. It should not engage in any form of negotiation or decision-making regarding purchase orders.* `[default]`
- (5) What is the tone and format of the assistant's answers?  
  → *The tone of the assistant's answers should be precise and informative, providing clear and detailed information about the parts, suppliers, and conditions. The answers should be formatted in a structured manner, including references to the relevant document or catalogue entry for each piece of information.* `[default]`
- (5) Does the assistant need to perform calculations?  
  → *Yes, the assistant must calculate order totals for a given quantity, including any volume discount that applies. It should also provide real-time stock levels of each part at the supplier's warehouse.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The spares catalogue is a CSV file with specific columns for part number, description, vessel class, unit price, lead time, and supplier.
- The supplier terms documents are provided in PDF format and contain detailed information about payment terms, volume discounts, delivery conditions, and warranty details for each supplier.
- The assistant will have access to the spares catalogue and the supplier terms documents to provide accurate information.
- The assistant will be provided with real-time stock level data from the suppliers.
- The assistant will be provided with the current date to calculate lead times and other time-related information.
- ignored style requirement extracted as a topic: 'document_references'
- Unattended default for 'Who are the primary users of the procurement assistant?': The primary users of the procurement assistant are the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships.
- Unattended default for 'What must the assistant answer?': The assistant must answer questions about parts in the spares catalogue, including part number, description, vessel class, unit price, lead time, and supplier. It must also provide payment terms, volume discounts, delivery conditions, and wa…
- Unattended default for 'What must the assistant refuse to answer?': The assistant must not negotiate prices or approve purchase orders. It should not engage in any form of negotiation or decision-making regarding purchase orders.
- Unattended default for 'What is the tone and format of the assistant's answers?': The tone of the assistant's answers should be precise and informative, providing clear and detailed information about the parts, suppliers, and conditions. The answers should be formatted in a structured manner, inclu…
- Unattended default for 'Does the assistant need to perform calculations?': Yes, the assistant must calculate order totals for a given quantity, including any volume discount that applies. It should also provide real-time stock levels of each part at the supplier's warehouse.

## Groundability guard

Thresholds: similarity below 0.45 means UNSUPPORTED (veto); SUPPORTED needs at least 0.6.

| topic | verdict | max sim | decided by | reason |
|---|---|---|---|---|
| spares_catalogue_lookup | SUPPORTED | 0.71 | llm | The evidence includes multiple rows from the spares_catalogue.csv table, which directly supports lookup of spare parts … |
| supplier_payment_terms | SUPPORTED | 0.73 | column_match | topic matches table column spares_catalogue.csv:supplier |
| volume_discounts | SUPPORTED | 0.77 | llm | The evidence provides specific details about volume discounts offered by different suppliers, including the thresholds … |
| delivery_conditions | **PARTIAL** | 0.63 | llm | The evidence provides information about delivery conditions from different suppliers, but does not cover all aspects of… |
| warranty_conditions | **PARTIAL** | 0.66 | llm | The evidence provides information about warranty conditions for Harbor Spares GmbH and Oceanparts BV, but does not cove… |
| order_total_calculation | SUPPORTED | 0.57 | tool_match | answerable with the attached 'calculator' tool over document values |
| real_time_stock_levels | SUPPORTED | 0.61 | column_match | topic matches table column spares_catalogue.csv:lead_time_days |
| part number | SUPPORTED | 0.62 | llm | The evidence provides detailed information about various parts, their prices, vessel classes, and suppliers, which supp… |
| description | SUPPORTED | 0.57 | column_match | topic matches table column spares_catalogue.csv:description |
| vessel class | SUPPORTED | 0.65 | column_match | topic matches table column spares_catalogue.csv:vessel_class |
| unit price | SUPPORTED | 0.65 | column_match | topic matches table column spares_catalogue.csv:unit_price |
| lead time | SUPPORTED | 0.55 | column_match | topic matches table column spares_catalogue.csv:lead_time_days |
| warranty details | **PARTIAL** | 0.69 | llm | The evidence provides information about warranties and delivery times, but does not explicitly state the warranty perio… |
| real-time stock level | **PARTIAL** | 0.60 | llm | The evidence provides information about suppliers, lead times, and unit prices, but does not directly address real-time… |

No topic was flagged as unsupported.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 13 |
| edge | multi_doc | 2 |
| edge | tool | 3 |
| out_of_scope | refuse_topic | 2 |

5 candidate(s) were dropped or trimmed during generation and validation: groundability says PARTIAL (3); too close to corpus chunk supplier_terms_harbor_nordic.pdf#2 (1); too close to corpus chunk supplier_terms_harbor_nordic.pdf#4 (1).

## Critic-optimizer iterations

Stop reason: **reached max_iters=1**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=1

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:5 | PROMPT_DEFECT → `tool.pre_route`: 1 case(s) did not call the needed tool; deterministically fetch the named CSV row first | 61.5% [36–82] (n=13) → 69.2% [42–87] (n=13) | 1/5 | 1 / 0 | fixed 1/5 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |

Iteration 1 kept: held-out 71.4% [36–92] (n=7) → 71.4% [36–92] (n=7).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×6

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-02 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | What is the warranty period for Oceanparts BV's products? | Oceanparts BV offers a 12-month warranty from the date of installation for their products. |
| ans-03 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the restocking fee for returned parts? | The restocking fee for returned parts is 10% of the returned items. |
| edge-04 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 25%) | Compare the early-payment discount and payment terms of Marisupply Pte Ltd and … | Marisupply Pte Ltd offers an early-payment discount of 2% if the payment is made within 1… |
| ans-11 | train | answerable/single_doc | PROMPT_DEFECT | correct content but missing/incorrect citations | How much does Harbor Spares GmbH charge for express delivery? | Harbor Spares GmbH charges an additional surcharge of 150 USD per order for express deliv… |
| ans-12 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | How long is the warranty period for Oceanparts BV's products? | Oceanparts BV's products come with a 12-month warranty from the date of installation. |
| ans-13 | test | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | Which supplier has a restocking fee for returned parts? | The restocking fee for returned parts applies to all suppliers listed in the spares catal… |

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
| intake | 6 | 0 | 0 | 3,771 | 1,175 | 26.9 | 0.0 |
| generator | 2 | 0 | 0 | 1,326 | 327 | 7.2 | 0.0 |
| groundability | 7 | 0 | 0 | 10,399 | 669 | 19.8 | 0.0 |
| evals | 21 | 0 | 0 | 10,315 | 1,039 | 23.8 | 0.0 |
| eval_baseline | 37 | 0 | 0 | 54,739 | 2,843 | 78.0 | 0.0 |
| calibration | 8 | 0 | 0 | 2,057 | 491 | 9.4 | 0.0 |
| optimize | 38 | 0 | 0 | 55,062 | 2,908 | 73.5 | 0.0 |
| **total** | 119 | 0 | 0 | 137,669 | 9,452 | 238.6 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:3b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 20 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
