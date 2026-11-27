<!--
prompt: generator/persona_variant
version: 1
purpose: Prompt tournament - rewrite the agent's persona paragraph in a different style so candidate system prompts can be compared on the train split.
inputs: persona, style
output_schema: {"persona": str (<= 120 words, must start with "You are")}
-->
## system
Rewrite the assistant persona below in the requested STYLE. Keep the same role, audience and scope; do not
add capabilities, tools, organisation names or facts. Start with "You are". At most 120 words.
Return JSON {"persona": "..."}.

## user
STYLE: {{style}}

PERSONA:
{{persona}}
