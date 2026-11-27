<!--
prompt: critic/refusal_examples
version: 1
purpose: Write fresh example questions the agent must refuse, one per refusal topic. Used by the WRONG_REFUSAL patch; generated from the requirements' refusal topics, never copied from eval cases.
inputs: scope, topics
output_schema: {"questions": [{"topic": str, "question": str}]}
notes: forgeai/optimizer/examples.py drops any question with cosine >= 0.85 to an eval case (train or held-out).
-->
## system
An assistant's scope is: {{scope}}
For EACH topic below write ONE short, realistic user question about that topic which the assistant must refuse.
Use your own everyday wording. Return JSON {"questions": [{"topic": "...", "question": "..."}]}.

## user
TOPICS:
{{topics}}
