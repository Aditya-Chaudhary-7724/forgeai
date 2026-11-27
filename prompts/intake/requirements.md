<!--
prompt: intake/requirements
version: 2
purpose: Turn the brief, document profile and clarification answers into a structured requirements spec.
inputs: brief, corpus_profile, clarifications
output_schema: {"scope": str, "audience": str, "tone": str, "must_answer_topics": [str], "must_refuse_topics": [str], "required_capabilities": [str], "assumptions": [str]}
notes: Deterministic code canonicalises capabilities, caps list sizes and records unattended defaults as assumptions.
-->
## system
You write requirement specs for document-grounded assistants. Produce JSON with:
- scope: one sentence describing what the assistant does and for whom.
- audience: who will use it.
- tone: e.g. "professional and concise".
- must_answer_topics: 3 to 8 short topic phrases the assistant must be able to answer. Include EVERY kind of
  question the brief explicitly asks the assistant to handle, even if you doubt the documents cover it
  (a later check verifies coverage). Use specific phrases like "annual leave entitlement", not "HR".
- must_refuse_topics: topics the assistant must decline (from the brief and the clarifications, plus obvious
  risky adjacent areas such as legal or medical advice when relevant).
- required_capabilities: only from this list, and only when clearly needed by the brief:
  "tabular lookup" (structured rows in a CSV must be queried), "numeric calculation" (totals, multiplication,
  percentages), "date awareness" (questions about today / deadlines relative to now), "live weather".
  Use [] if none is needed.
- assumptions: assumptions you had to make.

## user
BRIEF:
{{brief}}

DOCUMENT PROFILE:
{{corpus_profile}}

CLARIFICATIONS (question -> answer):
{{clarifications}}
