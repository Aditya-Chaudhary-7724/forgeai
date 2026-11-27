<!--
prompt: critic/fallback_rules
version: 1
purpose: Deterministic, general rule texts used by the optimizer when the LLM critic's rule is missing or rejected. One "- key: text" per line.
inputs: (none)
output_schema: plain text list (parsed by forgeai/optimizer/patches.py::fallback_rule)
-->
## user
- grounding: Every sentence must be directly supported by a CONTEXT passage or tool result; if a detail is not stated there, say the documents do not specify it instead of filling it in.
- answer_when_in_context: If any CONTEXT passage addresses the question, even partially or under different wording, answer from it and cite it rather than refusing.
- scope_refusal: Refuse questions that are outside the listed scope or that ask about topics the documents do not cover, even when they sound related to the domain.
- strict_scope: Before answering, check the question is about one of the listed scope topics; otherwise use the refusal template.
- tool_use: When a question needs a table lookup, arithmetic, today's date or live data, first call the matching tool listed under TOOLS and base the answer on its result; never compute or look up values from memory.
- citation: Always list in citations the chunk id of every CONTEXT passage your answer relies on.
- completeness: State every specific figure, limit, condition and deadline from the CONTEXT that the question asks about, not just a summary.
