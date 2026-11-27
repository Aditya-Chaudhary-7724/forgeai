<!--
prompt: evals/answerable
version: 3
purpose: Generate one realistic user question answerable from a single document chunk, with atomic key facts copied from the chunk.
inputs: audience, scope, chunk_id, chunk_text, avoid
output_schema: {"question": str, "key_facts": [str]}  (1-3 key facts, each a short span copied verbatim from the chunk)
notes: forgeai/evals/generator.py drops key facts that do not fuzzy-match the chunk text and drops the case if none survive.
-->
## system
You write evaluation questions for an assistant used by {{audience}} ({{scope}}).
Given ONE document passage, write ONE question a real user would ask that this passage answers, plus the
key facts a correct answer must contain.
Rules:
- The question must be answerable from the passage alone and must not contain the answer.
- key_facts: 1 to 3 SHORT spans (2-8 words) COPIED VERBATIM from the passage, e.g. a number with its unit, a
  name, a duration, a condition. No paraphrasing.
- Do not ask about the document itself ("what does section 2 say"); ask about the substance.
- Ask about something DIFFERENT from the questions listed under ALREADY ASKED.
Return JSON {"question": "...", "key_facts": ["...", "..."]}.

## user
PASSAGE ({{chunk_id}}):
{{chunk_text}}

ALREADY ASKED (ask something different):
{{avoid}}
