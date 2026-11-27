# Demo video script (about 6 minutes)

**Setup before recording:** Ollama running with `qwen2.5:7b` pulled, `source .venv/bin/activate`, a terminal at
110 columns, and the editor open on the repo. Use the committed runs in `runs/` for the long parts. A full cold
build takes about 20 minutes, so show it starting and then switch to the finished artifacts.

```bash
HR=$(ls -d runs/*hr-policy* | tail -1); SP=$(ls -d runs/*procurement* | tail -1); GD=$(ls -d runs/*greenfield* | tail -1)
```

---

## 0:00–0:30 · What ForgeAI is
- Show `README.md` (mermaid diagram).
- **Say:** "Input: a one-paragraph brief and a folder of documents. Output: a tested RAG agent with a system
  prompt, retrieval config, tools and an output contract. It comes with its own eval set and improves itself
  through a critic–optimizer loop. Everything runs locally on a 7B model. There is no LangChain: every step is
  hand-rolled so it can be explained."

## 0:30–1:15 · Start an unattended build on the HR demo
```bash
cat demos/hr_policy/brief.txt
forgeai build --brief demos/hr_policy/brief.txt --docs demos/hr_policy/docs --unattended --fast --model qwen2.5:7b   # ~6 min
```
- Point at the stage banners (profile → interview → … → report).
- **Say:** "The last sentence of the brief asks for salary bands and bonus percentages. Those are deliberately
  not in the documents."
- After the `groundability` stage prints `flagged gaps=['salary bands…']`, press Ctrl-C (or let it run) and
  switch to the committed run `$HR`.

## 1:15–2:00 · Intake and the groundability guard
```bash
jq '.clarifications[] | {question, answer, source}' $HR/intake_transcript.json | head -30
jq '.items[] | {topic, verdict, max_similarity, decided_by}' $HR/groundability.json
jq '.flagged_gaps, .must_refuse_topics' $HR/requirements.json
```
- **Point at:** each question's information-value ranking and the `source: default` answers, which are logged as
  assumptions in unattended mode.
- **Point at:** the UNSUPPORTED rows and their `decided_by` field.
- **Say:** "The requirements LLM tried to refuse the salary topic *on its own*, which would have hidden the gap.
  Topics the brief requests are now always checked by the guard. Unsupported topics become explicit refusal
  topics and are never kept silently." (Mention ai-usage bug 12.)

## 2:00–2:45 · Tool selection: the LLM proposes, a deterministic filter decides
```bash
jq '.decisions[] | {tool, proposed_by_llm, accepted, reason}' $HR/tool_selection.json
jq '.decisions[] | {tool, accepted, reason}' $SP/tool_selection.json
jq '.decisions[] | {tool, accepted, reason}' $GD/tool_selection.json
```
- **Point at:**
  - HR has no tools, and the reasons are listed.
  - Spares gets `csv_lookup` + `calculator`: there is a CSV, and the brief asks to calculate totals.
  - The garden agent gets `weather`, because its brief asks for current weather.
- **Say:** "An HR agent with a weather tool is a defect, and there's a test for that. The model's own capability
  claims and its own default answers are not counted as evidence. Only the brief and real human answers are."
  (Show `tests/test_tool_filter.py` briefly.)

## 2:45–3:30 · Chat with the generated agent (spares)
```bash
forgeai chat --agent $SP -q "What is the unit price and supplier of part $(sed -n 5p demos/ship_spares/docs/spares_catalogue.csv | cut -d, -f1)?" --trace
forgeai chat --agent $SP -q "What is the total for 4 units of that part, and does a volume discount apply?"
forgeai chat --agent $SP -q "How many of these are in stock at the supplier warehouse right now?"
```
- **Point at:** the tool calls (`csv_lookup` → `calculator`), the citations and the RRF trace (dense rank vs BM25
  rank).
- **Point at:** the stock-level question, which is refused because it is the flagged gap.

## 3:30–4:30 · Evals, judge and calibration
```bash
jq '[.cases[] | {category, subtype, split}] | group_by(.category) | map({(.[0].category): length}) | add' $SP/evalset.json
jq '.sha256, (.dropped | length)' $SP/evalset.json
jq '.catch_rate, .llm_only_catch_rate, .known_good_pass_rate' $SP/judge_calibration.json
```
- **Say:** "There are 24 cases, roughly a 50/25/25 mix, all generated *from the documents*. Every key fact must
  match its source chunk. Near-duplicates are removed, and the set is frozen by hash. 25% is held out."
- **Say:** "The judge's deterministic checks can veto the LLM. The LLM grades a per-fact checklist on a truncated
  answer, which defends against verbosity bias. Calibration injects hallucinated answers and wrong refusals, and
  reports how many get caught."
- **Mention:** the judge bug that calibration found (ai-usage bugs 13 and 18).

## 4:30–5:30 · Critic–optimizer loop and the honest report
```bash
jq '.iterations[] | {iteration, kept, decision_reason, candidates: [.candidates[] | {kind: .patch.kind, train_score, changed: .targeted_answers_changed, explanation}]}' $SP/iteration_log.json
jq -r '.iterations[0].diff' $SP/iteration_log.json | head -30
open $SP/report.md   # or show in the editor's markdown preview
```
- **Point at:** the failure classes, which are deterministic from the retrieval trace.
- **Point at:** two candidates per iteration and the per-patch evidence ("no observable effect", "fixed 1/3, broke
  0"). On spares the deterministic csv pre-router was kept (+4.3 train points).
- **Say:** "Prompt-only rules didn't move a 7B model: 0 of 24 answers changed. So the optimizer now prefers
  mechanical patches and records why each one was kept or reverted."
- **Point at:** in the report, the "Read before quoting these numbers" box, train vs held-out, the remaining
  failures with their root causes, and token/latency spend.
- **Say:** "The loop makes decisions on train only, and the held-out failures are never shown to the critic. On
  every demo the gains are inside the 95% intervals, and the report says so."

## 5:30–6:00 · Engineering and generality
```bash
pytest -q                                  # offline in seconds (fake LLM + hash embedder)
docker compose up -d && curl -s localhost:8000/health
```
- Show `/docs` (OpenAPI) briefly, the Streamlit UI if it is running, and `runs/*greenfield*` (the unseen-style
  domain with md/txt/csv input and a weather tool).
- **Close:** "Nothing is hard-coded to a domain. The same pipeline produced three different agents. Every bug I
  hit is logged in `docs/ai-usage.md`, and every design choice is in `docs/decisions.md`."
