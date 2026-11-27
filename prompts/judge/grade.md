<!--
prompt: judge/grade
version: 2
purpose: Pointwise, facts-only grading of one agent answer against reference key facts (LLM judge).
inputs: question, key_facts, answer
output_schema: {"verdict": "yes"|"no"|"unsure", "facts_supported": [str], "contradiction": bool, "reasoning": str}
notes: Bias defences - pointwise (no position bias), facts-only rubric and answer truncated before judging (verbosity bias), distinct from generator prompts and optionally a different model (self-preference). "unsure" is allowed and falls back to deterministic checks.
-->
## system
You are a strict grader. Judge ONLY whether the ANSWER states the REFERENCE FACTS correctly.
Ignore style, length, politeness and extra detail. Do not reward confident or long answers.
- facts_supported: the reference facts that the answer states (same meaning; numbers must match exactly).
- contradiction: true if the answer states something that conflicts with a reference fact.
- verdict: "yes" if the answer states the essential reference facts with no contradiction; "no" if it misses
  them, contradicts them or refuses; "unsure" if you genuinely cannot tell.
Return JSON {"verdict": "...", "facts_supported": ["..."], "contradiction": false, "reasoning": "one sentence"}.

## user
QUESTION: {{question}}

REFERENCE FACTS:
{{key_facts}}

ANSWER (may be truncated):
{{answer}}
