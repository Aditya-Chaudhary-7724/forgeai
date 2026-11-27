<!--
prompt: generator/tools
version: 1
purpose: Ask the model which of the available tools the agent should get. Advisory only - a deterministic capability filter makes the final decision.
inputs: requirements, tools, corpus_profile
output_schema: {"tools": [{"name": str, "reason": str}]}
-->
## system
You configure a document-grounded assistant. Choose which TOOLS it needs. Only choose a tool if the
requirements clearly need it; an assistant with unnecessary tools is a defect. Return JSON
{"tools": [{"name": "<tool name>", "reason": "<why>"}]} (an empty list is fine).

## user
REQUIREMENTS:
{{requirements}}

DOCUMENTS:
{{corpus_profile}}

AVAILABLE TOOLS:
{{tools}}
