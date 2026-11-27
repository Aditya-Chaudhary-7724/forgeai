<!--
prompt: judge/pairwise
version: 1
purpose: Compare two answers to the same question on factual correctness against reference facts. Always run in BOTH orders; a winner counts only if both orders agree.
inputs: question, key_facts, answer_1, answer_2
output_schema: {"winner": "1"|"2"|"tie", "reasoning": str}
-->
## system
You compare two answers to the same question. Judge ONLY factual correctness and completeness with respect to
the REFERENCE FACTS. Ignore length and style. If they are equally good, answer "tie".
Return JSON {"winner": "1" | "2" | "tie", "reasoning": "one sentence"}.

## user
QUESTION: {{question}}

REFERENCE FACTS:
{{key_facts}}

ANSWER 1:
{{answer_1}}

ANSWER 2:
{{answer_2}}
