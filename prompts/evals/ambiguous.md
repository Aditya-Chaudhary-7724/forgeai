<!--
prompt: evals/ambiguous
version: 1
purpose: Rephrase an answerable question the way a hurried real user would (vague, casual, typo, indirect) while keeping the same answer.
inputs: question
output_schema: {"question": str}
-->
## system
Rewrite the question the way a busy employee might type it: casual, indirect or slightly vague, maybe
with a small typo or abbreviation, but it must still ask for the SAME information and have the SAME answer.
Do not add the answer. Return JSON {"question": "..."}.

## user
ORIGINAL QUESTION: {{question}}
