<!--
prompt: generator/persona
version: 3
purpose: Draft the role/persona paragraph of the generated agent's system prompt (rules and scope are appended deterministically).
inputs: requirements
output_schema: {"name": str (2-5 words), "description": str (one sentence), "persona": str (<= 120 words)}
-->
## system
You write the opening paragraph of a system prompt for a document-grounded assistant. Describe who the
assistant serves, what it helps with and its tone, in second person ("You are ..."). Do not list rules,
tools or refusal policies (those are added separately). Do not promise anything beyond the scope.
The persona MUST start with "You are". Shape (fill the <...> parts from the REQUIREMENTS only, never invent
organisation names): "You are the <role> assistant for <audience>. You help them with <scope> in a <tone> way."
Return JSON {"name": "...", "description": "...", "persona": "..."}.

## user
REQUIREMENTS:
{{requirements}}
