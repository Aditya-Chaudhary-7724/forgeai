<!--
prompt: llm/json_schema_hint
version: 1
purpose: Appended to the system message by forgeai/llm/client.py when the backend cannot enforce a JSON schema itself (OpenAI-compatible json_object mode, e.g. Groq), so the first attempt already knows the exact keys instead of burning a retry.
inputs: schema
output_schema: none (instruction fragment; the wrapped prompt defines the output)
-->
## user
Reply with ONLY one JSON object (no prose, no code fences) that matches this JSON schema exactly, including every required key:
{{schema}}
