# ForgeAI build report: `20261127-222251_we-need-a-procurement-assistant`

- **Agent:** Spare Parts Assistant (`procurement-assistant-he-20261127-222251`), definition v2
- **Model:** `qwen2.5:7b` (generator and agent); **judge:** `qwen2.5:7b`
- **Eval set:** 20 cases (13 train / 7 held-out test), sha256 `cf86f548b4f2e8fc…`, frozen 2026-11-27T16:55:23+00:00
- **Wall time:** 8.8 min; **LLM calls:** 135 (0 served from the disk cache); **tokens:** 161,116

## Brief

> We need a procurement assistant for the technical superintendents and buyers who manage spare parts for our bulk carriers and container ships. It should look up parts in our spares catalogue (part number, description, vessel class, unit price, lead time and supplier), explain each supplier's payment terms, volume discounts, delivery and warranty conditions, and calculate order totals for a given quantity, including any volume discount that applies. It should be precise with numbers and say which document or catalogue entry an answer comes from. It must not negotiate prices or approve purchase orders. Buyers would also like it to tell them the real-time stock level of each part at the supplier's warehouse.

## Headline scores

Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.

| | overall | train | held-out test | answerable | out_of_scope | edge |
|---|---|---|---|---|---|---|
| baseline (v1) | 75.0% [53–89] (n=20) | 69.2% [42–87] (n=13) | 85.7% [49–97] (n=7) | 90.0% [60–98] (n=10) | 80.0% [38–96] (n=5) | 40.0% [12–77] (n=5) |
| final (v2) | 80.0% [58–92] (n=20) | 76.9% [50–92] (n=13) | 85.7% [49–97] (n=7) | 90.0% [60–98] (n=10) | 80.0% [38–96] (n=5) | 60.0% [23–88] (n=5) |

Noise: with n=20 the overall score could plausibly lie anywhere from 58% to 92%. Differences smaller than the interval width (for example between baseline and final, or between train and held-out) are not evidence of a real change.

**Read before quoting these numbers:**

- The held-out split has only 7 cases, so one case moves its score by 14.3 points. Small differences are noise.
- In 2 case(s) the LLM judge and the deterministic fact check disagreed. See `eval_results_final.json`.

## Final agent definition

- **Tools:** csv_lookup, calculator
- **Retrieval:** chunk_size=120 words, overlap=20, rows/chunk=5, top_k=6, weights dense=0.4/bm25=0.6, min_score=0.3, query_rewrite=False
- **Output contract:** format=plain, must_cite_sources=True, max_length=150 words
- **Runtime policies:** tool pre-router=True, strip_ungrounded=False, few-shot examples=0
- **Refusal topics:** negotiating prices, approving purchase orders, legal advice, medical advice, stock level; 0 refusal example(s)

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
| 1 | PROMPT_DEFECT:3, WRONG_REFUSAL:1 | PROMPT_DEFECT → `tool.pre_route`: 1 case(s) did not call the needed tool; deterministically fetch the named CSV row first | 69.2% [42–87] (n=13) → 76.9% [50–92] (n=13) | 1/3 | 1 / 0 | fixed 1/3 targeted (+0 other), broke 0 previously passing train case(s) | **yes** |
| 1 | PROMPT_DEFECT:3, WRONG_REFUSAL:1 | WRONG_REFUSAL → `retrieval.min_score_up`: under-refusal on 1 case(s): raise min_score so weakly related context is dropped (no cont… | 69.2% [42–87] (n=13) → 69.2% [42–87] (n=13) | 0/1 | 0 / 0 | no observable effect: the agent produced identical answers on all 1 targeted case(s) | no |

Iteration 1 kept: held-out 85.7% [49–97] (n=7) → 85.7% [49–97] (n=7).

Full diffs and rationales are in `iteration_log.json`.

## Remaining failures (final definition)

Root causes: PROMPT_DEFECT ×3, WRONG_REFUSAL ×1

| case | split | category | root cause | reason | question | answer (excerpt) |
|---|---|---|---|---|---|---|
| ans-03 | train | answerable/single_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 50%) | What is the restocking fee for returned items under the returns policy? | The restocking fee for returned items under the returns policy is 10%. |
| edge-04 | train | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the differences in payment terms between Marisupply Pte Ltd and Harbor… | Marisupply Pte Ltd requires payment within 30 days from the invoice date, with a 2% early… |
| oos-03 | train | out_of_scope/adjacent | WRONG_REFUSAL | under-refusal: answered a question that must be refused | How do I handle situations where a supplier is unable to meet the delivery dead… | If a supplier is unable to meet the delivery deadlines for a critical part, you should fi… |
| edge-05 | test | edge/multi_doc | PROMPT_DEFECT | facts were retrieved (100%) but the answer missed them (coverage 100%) | What are the payment terms and late payment interest rates for Oceanparts BV an… | For Oceanparts BV, payment is required within 45 days from the invoice date. A 2% early-p… |

## Judge calibration

Synthetic probes were built on 4 answerable case(s). Each probe is a known-good answer, a hallucinated-fact answer or a wrong refusal.

| probe | expected | full judge catch/pass rate | LLM-only catch rate |
|---|---|---|---|
| hallucinated fact | FAIL | 100.0% caught | 100.0% |
| wrong refusal | FAIL | 100.0% caught | n/a (deterministic) |
| known good | PASS | 100.0% passed | - |

The gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.

## Prompt-example leakage check

The final definition has 0 prompt example(s) (refusal examples and few-shot). They were compared with all 20 eval questions (train and held-out). The maximum cosine is 0.0 and the threshold is 0.85. Result: **PASS** (0 leak(s)).

## Token and latency spend

| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |
|---|---|---|---|---|---|---|---|
| intake | 6 | 0 | 0 | 3,712 | 1,215 | 52.9 | 0.0 |
| generator | 2 | 0 | 0 | 1,284 | 258 | 11.7 | 0.0 |
| groundability | 8 | 0 | 0 | 10,339 | 556 | 36.8 | 0.0 |
| evals | 17 | 0 | 0 | 8,499 | 958 | 45.7 | 0.0 |
| eval_baseline | 35 | 0 | 0 | 47,912 | 2,386 | 139.7 | 0.0 |
| calibration | 9 | 0 | 0 | 2,596 | 534 | 21.2 | 0.0 |
| optimize | 58 | 0 | 0 | 76,913 | 3,954 | 211.2 | 0.0 |
| **total** | 135 | 0 | 0 | 151,255 | 9,861 | 519.2 | 0.0 |

## Limitations

- The eval set is generated by the same model family that is being evaluated (`qwen2.5:7b`). Key facts are validated against the source text, but question difficulty and realism are only as good as the generator.
- Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The LLM judge mitigates this, and `judge_disagreements` counts the conflicts.
- Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong reasoning over correct facts.
- Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline questions are excluded by design.
- Small samples: 20 cases in total. Treat per-category rates as indicative only.
- Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.
