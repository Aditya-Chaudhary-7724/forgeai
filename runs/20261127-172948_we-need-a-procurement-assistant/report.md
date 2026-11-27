# ForgeAI build report: `20261127-172948_we-need-a-procurement-assistant`

- **Agent:** Spare Parts Assistant (`procurement-assistant-he-20261127-172948`), definition v3
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 33 cases (23 train / 10 held-out test), sha256 `fb17e1b3e7b61a0e…`, frozen 2026-11-27T12:03:13+00:00
- **Wall time:** 139.7 min; **LLM calls:** 361 (0 served from the disk cache); **tokens:** 461,166

## Brief

> We need a procurement assistant for the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships. It should look up parts in our spares catalogue (part number, description, vessel class, unit price, lead time and supplier), explain each supplier's payment terms, volume discounts, delivery and warranty conditions, and calculate order totals for a given quantity, including any volume discount that applies. It should be precise with numbers and say which document or catalogue entry an answer comes from. It must not negotiate prices or approve purchase orders. Buyers would also like it to tell them the real-time stock level of each part at the supplier's warehouse.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 78.8% [62–89] (n=33) | 82.6% [63–93] (n=23) | 70.0% [40–89] (n=10) | 83.3% [61–94] (n=18) | 83.3% [44–97] (n=6) | 66.7% [35–88] (n=9) |
| final (v3) | 87.9% [73–95] (n=33) | 91.3% [73–98] (n=23) | 80.0% [49–94] (n=10) | 88.9% [67–97] (n=18) | 100.0% [61–100] (n=6) | 77.8% [45–94] (n=9) |

Noise: with n=33 the overall score could plausibly lie anywhere from 73% to 95%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 10 cases, so one case moves its score by 10.0 points. Small differences are noise.
- The held-out test score (80.0%) is **lower** than train (91.3%). Some of the train gains may not generalise.
- In 2 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** csv_lookup, calculator
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=5, top_k=6, weights dense=0.4/bm25=0.6, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=True, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** negotiating prices, approving purchase orders, legal advice, medical advice, stock level; 1 refusal example(s)

<details><summary>System prompt</summary>

```text
You are the Spare Parts Assistant for technical superintendents and buyers managing spare parts for bulk carriers and container ships. You help them with procurement tasks such as looking up parts in the spares catalogue, explaining supplier payment terms, volume discounts, delivery, and warranty conditions, and calculating order totals. You provide real-time stock levels of each part at the supplier's warehouse in a professional and concise manner.

### Scope
The procurement assistant will help technical superintendents and buyers manage spare parts for bulk carriers and container ships by looking up parts in the spares catalogue, explaining supplier payment terms, volume discounts, delivery, and warranty conditions, and calculating order totals. It will also provide real-time stock levels of each part at the supplier's warehouse.
You can answer questions about: part number, part description, vessel class, unit price, lead time, supplier, payment terms, volume discounts, delivery conditions, warranty conditions, order total calculation, delivery options for Harbor Spares GmbH, delivery options for Nordic Marine Components.

You must refuse questions about: negotiating prices, approving purchase orders, legal advice, medical advice, stock level.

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
| csv_lookup | yes | **yes** | CSV present (spares_catalogue.csv) and tabular lookup needed |
| calculator | yes | **yes** | capability 'numeric_calculation' required and brief evidences it ('calculat') |
| weather | no | no | capability 'live_weather' not required |
| current_date | yes | no | capability 'date_awareness' claimed by the LLM but no supporting evidence in the brief |

## Intake

Corpus: 3 file(s), 4,330 words, kind=tabular.

| file | type | size | headings / columns | summary |
|---|---|---|---|---|
| spares_catalogue.csv | csv | 150 rows | part_no, description, vessel_class, unit_price, lead_time_days, supplier | A spares catalogue listing parts for different vessel classes including fuel injectors, cylinder liners, piston rings, … |
| supplier_terms_harbor_nordic.pdf | pdf | 357 words | Supplier Terms of Trade: Harbor Spares GmbH and; Nordic Marine Components; 1. Harbor Spar… | Document outlines payment, delivery, and returns policies for Harbor Spares GmbH and Nordic Marine Components, includin… |
| supplier_terms_marisupply_oceanparts.pdf | pdf | 379 words | Supplier Terms of Trade: Marisupply Pte Ltd and; Oceanparts BV; 1. Marisupply Pte Ltd - P… | This document outlines payment, volume discount, and delivery terms between Marisupply Pte Ltd and Oceanparts BV. Maris… |

**Clarifying questions** (ranked by information value):

- (5) Does the assistant need to support multiple suppliers, or is it primarily focused on a single supplier?  
  → *The assistant should support multiple suppliers as there are several suppliers mentioned in the documents.* `[default]`
- (5) What is the expected format for the order totals calculation? Should it include taxes or other fees?  
  → *The order totals should include the unit price, lead time, and any applicable volume discounts. Taxes and other fees are not mentioned and should not be included.* `[default]`
- (5) How should the assistant handle real-time stock levels? Should it fetch this data from an external API or use the data provided in the documents?  
  → *The assistant should use the real-time stock levels provided in the documents, as live data fetching is not mentioned.* `[default]`
- (4) Are there any specific document references or metadata that should be included in the answers, such as page numbers or document names?  
  → *The assistant should include the document name and section where the information is found, such as 'spares_catalogue.csv' or 'supplier_terms_harbor_nordic.pdf'.* `[default]`
- (4) What is the expected tone and format of the answers? Should the assistant be formal and technical, or more conversational?  
  → *The assistant should be formal and technical, providing precise information and citing the source documents.* `[default]`

2 candidate question(s) were skipped (answered by the brief, duplicate or low value).

**Assumptions logged:**

- The assistant will use the data provided in the documents for real-time stock levels and will not fetch live data from an external API.
- The assistant will provide precise answers and include the document name and section where the information is found.
- The assistant will handle multiple suppliers as mentioned in the documents.
- ignored style requirement extracted as a topic: 'document source'
- ignored style requirement extracted as a topic: 'catalogue entry'
- must_answer_topics capped at 14
- Unattended default for 'Does the assistant need to support multiple suppliers, or is it primarily focused on a single supplier?': The assistant should support multiple suppliers as there are several suppliers mentioned in the documents.
- Unattended default for 'What is the expected format for the order totals calculation? Should it include taxes or other fees?': The order totals should include the unit price, lead time, and any applicable volume discounts. Taxes and other fees are not mentioned and should not be included.
- Unattended default for 'How should the assistant handle real-time stock levels? Should it fetch this data from an external API or use the data provided in the documents?': The assistant should use the real-time stock levels provided in the documents, as live data fetching is not mentioned.
- Unattended default for 'Are there any specific document references or metadata that should be included in the answers, such as page numbers or document names?': The assistant should include the document name and section where the information is found, such as 'spares_catalogue.csv' or 'supplier_ter…
- Unattended default for 'What is the expected tone and format of the answers? Should the assistant be formal and technical, or more conversational?': The assistant should be formal and technical, providing precise information and citing the source documents.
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
| delivery options for Harbor Spares GmbH | SUPPORTED | 0.86 | llm | The document explicitly states the delivery options and surcharges for Harbor Spares GmbH. |
| delivery options for Nordic Marine Components | SUPPORTED | 0.84 | llm | The evidence provides details on delivery options and lead times for Nordic Marine Components, including credit for lat… |

**Flagged gaps.** These were requested in the brief but are not supported by the documents. They were converted to explicit refusal topics:

- **stock level**: The provided evidence does not contain any information related to stock levels.

## Eval set

| category | subtype | count |
|---|---|---|
| answerable | single_doc | 18 |
| edge | ambiguous | 4 |
| edge | multi_doc | 2 |
| edge | tool | 3 |
| out_of_scope | adjacent | 1 |
| out_of_scope | gap | 1 |
| out_of_scope | refuse_topic | 4 |

7 candidate(s) were dropped or trimmed during generation and validation: groundability says PARTIAL (5); too close to corpus chunk spares_catalogue.csv#14 (cos 0.77  (1); near-duplicate of 'What credit is given for late deliveries  (1).

## Critic-optimizer iterations

Stop reason: **early stop: 1 iteration(s) without train gain**. Keep/revert decisions use **train only**. Held-out failures are never shown to the critic.

Budget: min_gain=0.0, patience=1, max_iters=3

Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, and the better one is kept only if it beats the current train score. Held-out scores are computed only for kept patches.

| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |
|---|---|---|---|---|---|---|---|
| 1 | PROMPT_DEFECT:3, WRONG_REFUSAL:1 | PROMPT_DEFECT → `tool.pre_route`: 1 case(s) did not call the needed tool; deterministically fetch the named CSV row first | 82.6% [63–93] (n=23) → 87.0% [68–95] (n=23) | 1/3 | 1 / 0 | fixed 1/3 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |
| 1 | PROMPT_DEFECT:3, WRONG_REFUSAL:1 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 1 case(s): raise min_score so weakly related context is dropped (no cont… | 82.6% [63–93] (n=23) → 82.6% [63–93] (n=23) | 0/1 | 0 / 0 | no observable effect: the agent produced identical answers on all 1 targeted case(s) | no |
| 2 | PROMPT_DEFECT:2, WRONG_REFUSAL:1 | PROMPT_DEFECT → `prompt.few_shot`: incomplete/uncited answers on 2 case(s): show 2 passing train answers as complete, cited … | 87.0% [68–95] (n=23) → 82.6% [63–93] (n=23) | 1/2 | 0 / 1 | fixed 0/2 targeted (+0 other), broke 1 previously passing train case(s) | no |
| 2 | PROMPT_DEFECT:2, WRONG_REFUSAL:1 | WRONG_REFUSAL → `refusal.examples`: under-refusal on 1 case(s): add 1 refusal example(s) and a scope clause | 87.0% [68–95] (n=23) → 91.3% [73–98] (n=23) | 1/1 | 1 / 0 | fixed 1/1 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |
| 3 | PROMPT_DEFECT:2 | PROMPT_DEFECT → `contract.format`: bullet format makes multi-fact answers more complete | 91.3% [73–98] (n=23) → 91.3% [73–98] (n=23) | 1/2 | 0 / 0 | changed 1/2 targeted answer(s) but none of them now passes | no |

Iteration 1 kept: held-out 70.0% [40–89] (n=10) → 70.0% [40–89] (n=10).

Iteration 2 kept: held-out 70.0% [40–89] (n=10) → 80.0% [49–94] (n=10).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×4

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-03 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the restocking fee for returned items under the returns policy? | The restocking fee for returned items under the returns policy is 10% of the returned ite… |
| ans-14 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 0%) | How long does Oceanparts BV guarantee the products to be free from defects afte… | Oceanparts BV guarantees the products to be free from defects for 12 months from the date… |
| edge-04 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the differences in payment terms between Marisupply Pte Ltd and Harbor… | Marisupply Pte Ltd requires payment within 30 days from the invoice date, with a 2% early… |
| edge-05 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the payment terms and late payment interest rates for Oceanparts BV an… | For Oceanparts BV, payment is required within 45 days from the invoice date. Late payment… |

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
| intake | 6 | 0 | 0 | 3,712 | 1,215 | 53.7 | 0.0 |
| generator | 2 | 0 | 0 | 1,284 | 258 | 12.7 | 0.0 |
| groundability | 8 | 0 | 0 | 10,339 | 556 | 39.4 | 0.0 |
| evals | 34 | 0 | 0 | 17,400 | 1,749 | 92.8 | 0.0 |
| eval_baseline | 59 | 0 | 0 | 78,889 | 3,912 | 248.4 | 0.0 |
| calibration | 9 | 0 | 0 | 2,596 | 534 | 22.4 | 0.0 |
| optimize | 243 | 0 | 0 | 323,065 | 15,657 | 1233.5 | 0.0 |
| **total** | 361 | 0 | 0 | 437,285 | 23,881 | 1702.9 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 33 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
