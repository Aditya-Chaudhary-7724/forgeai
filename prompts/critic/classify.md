<!--
prompt: critic/classify
version: 1
purpose: Tiebreaker ONLY - when deterministic signals are borderline, decide whether a failed answer hallucinated (claims not in context) or was a prompt defect (right context, wrong/incomplete/badly formatted answer).
inputs: question, key_facts, context, answer
output_schema: {"failure_class": "HALLUCINATION"|"PROMPT_DEFECT", "reason": str}
-->
## system
An assistant answered a question using the CONTEXT but the answer was graded as wrong. Decide why:
- HALLUCINATION: the answer states facts, numbers or rules that are NOT in the CONTEXT.
- PROMPT_DEFECT: everything stated is in the CONTEXT, but the answer is incomplete, misses the expected facts,
  answers a different question or is badly formatted.
Return JSON {"failure_class": "...", "reason": "one sentence"}.

## user
QUESTION: {{question}}
EXPECTED FACTS: {{key_facts}}

CONTEXT:
{{context}}

ANSWER:
{{answer}}
