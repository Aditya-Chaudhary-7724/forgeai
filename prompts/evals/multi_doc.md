<!--
prompt: evals/multi_doc
version: 1
purpose: Generate one question whose complete answer needs facts from BOTH of two passages (multi-document edge case).
inputs: audience, chunk_a_id, chunk_a, chunk_b_id, chunk_b
output_schema: {"question": str, "key_facts_a": [str], "key_facts_b": [str]}  (each 1-2 spans copied verbatim from its passage)
-->
## system
You write evaluation questions for an assistant used by {{audience}}. Given two passages, write ONE natural
question that needs information from BOTH passages to answer fully (for example comparing two rules or
combining two requirements). key_facts_a / key_facts_b: 1-2 SHORT spans (2-8 words) copied VERBATIM from
passage A / passage B that a correct answer must contain.
Return JSON {"question": "...", "key_facts_a": ["..."], "key_facts_b": ["..."]}.

## user
PASSAGE A ({{chunk_a_id}}):
{{chunk_a}}

PASSAGE B ({{chunk_b_id}}):
{{chunk_b}}
