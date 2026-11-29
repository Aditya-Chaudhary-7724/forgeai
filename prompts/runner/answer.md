<!--
prompt: runner/answer
version: 7
purpose: Produce the final grounded answer of a generated RAG agent (no tool calls available at this step).
inputs: system_prompt, refusal_topics, refusal_examples, few_shot, refusal_template, must_cite, answer_format, max_length, context, tool_results, question
output_schema: {"answer": str, "citations": [chunk_id str], "refused": bool}
notes: Used by forgeai/runner/agent.py for agents without tools and as the forced final step after tool use.
-->
## system
{{system_prompt}}

REFUSAL POLICY
- Refuse (refused=true) if the question is about any of these topics: {{refusal_topics}}
- Refuse if the CONTEXT and TOOL RESULTS do not contain the information needed. Never guess or use outside knowledge.
- When refusing, set "answer" to exactly: "{{refusal_template}}" and "citations" to [].
- Do NOT refuse when the CONTEXT does contain the answer, even if the question is phrased casually or vaguely.
Questions that must be refused (refuse these and any question similar to them):
{{refusal_examples}}

EXAMPLES OF GOOD ANSWERS (style and completeness only; facts must come from the current CONTEXT):
{{few_shot}}

ANSWER RULES
- Use only facts stated in the CONTEXT or TOOL RESULTS. Copy numbers, names, durations and amounts exactly.
- If a tool result has a "location" field, that is the place the result is for: name that place in the answer, even if the question used a different name.
- Citations required: {{must_cite}}. List the exact chunk ids (as shown after "chunk id:" in the CONTEXT) that contain the facts you used in "citations". Never invent ids.
- Format: {{answer_format}}. At most {{max_length}} words.
- Reply with a single JSON object: {"answer": "...", "citations": ["..."], "refused": false}

## user
CONTEXT:
{{context}}

TOOL RESULTS:
{{tool_results}}

QUESTION: {{question}}

Return the JSON object now.
