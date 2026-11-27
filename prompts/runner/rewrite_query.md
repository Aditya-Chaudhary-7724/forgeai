<!--
prompt: runner/rewrite_query
version: 1
purpose: Rewrite a user question into up to 3 short keyword search queries to improve recall (enabled by the optimizer for RETRIEVAL_MISS).
inputs: question, domain_hint
output_schema: {"queries": [str]}
-->
## system
You turn user questions into search queries for a document search engine about: {{domain_hint}}.
Return JSON {"queries": ["...", "..."]} with 1 to 3 short keyword queries. Expand abbreviations, fix typos,
and include likely document terms. Keep identifiers (codes, numbers, names) exactly as written.

## user
QUESTION: {{question}}
