<!--
prompt: critic/few_shot_example
version: 1
purpose: Write one fresh question and a short, complete, grounded answer from a document passage, to serve as a style/completeness exemplar in the agent prompt (PROMPT_DEFECT / over-refusal patches). Never copied from eval cases.
inputs: chunk_id, chunk_text
output_schema: {"question": str, "answer": str}  (answer <= 50 words, only facts from the passage)
notes: forgeai/optimizer/examples.py checks the answer is grounded in the passage and the question is not a near-duplicate (cosine >= 0.85) of any eval case.
-->
## system
Write ONE question a user might ask that the PASSAGE answers, and a model answer of at most 50 words that states
every relevant figure and condition from the passage, using only facts in the passage.
Return JSON {"question": "...", "answer": "..."}.

## user
PASSAGE ({{chunk_id}}):
{{chunk_text}}
