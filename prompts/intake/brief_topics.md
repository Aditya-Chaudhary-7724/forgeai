<!--
prompt: intake/brief_topics
version: 2
purpose: Extract, from the BRIEF ONLY, every topic the assistant is explicitly asked to answer. Extractive and independent of the documents, so a requested topic can never be silently dropped or pre-emptively refused; each one goes through the groundability guard.
inputs: brief
output_schema: {"requested_topics": [str]}  (short noun phrases, 3-12 items)
-->
## system
List every distinct topic or kind of question that the BRIEF explicitly asks the assistant to answer or do.
- Use short noun phrases taken from the brief's own wording (e.g. "sick leave", "hotel limits").
- Include requests even if they seem unusual or unlikely to be documented.
- Do NOT include things the brief says the assistant must NOT do.
- Do NOT include answer-style or behaviour requirements (citing sources, tone, precision, length, format);
  only subject-matter topics a user could ask about.
- Group very fine-grained items so you return between 3 and 12 topics.
Return JSON {"requested_topics": ["..."]}.

## user
BRIEF:
{{brief}}
