---
title: ForgeAI
emoji: 🛠️
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 7860
pinned: false
short_description: Brief + documents → a tested, self-improving RAG agent
---

# ForgeAI (hosted demo)

ForgeAI turns a one-paragraph brief and a folder of documents into a tested RAG agent: a system prompt,
retrieval config, tools and an output contract. It also auto-generates an eval set and improves the agent
with a critic–optimizer loop.

- **Chat:** three demo agents are bundled and ready: an HR policy assistant, a ship-spares procurement
  assistant and a community-garden assistant. They were built locally on `qwen2.5:7b`; here they are
  served by Groq (`openai/gpt-oss-20b` by default), so answers can differ from the committed eval scores.
- **Build:** upload up to 5 documents (PDF/TXT/MD/CSV, 5 MB each) and a brief. Every hosted build is
  forced onto the fast profile (20 eval cases, 1 optimizer iteration). Only one build runs at a time.
- **Limits:** this Space runs on Groq's free tier. If the rate limit or the daily token quota is hit, the
  UI says so. Wait and retry, or run ForgeAI locally with Ollama (see the main repository).

Architecture: one container runs FastAPI (private, `127.0.0.1:8000`) and Streamlit (public, port 7860).
The UI only talks to the API. Storage is SQLite, and embeddings are `BAAI/bge-small-en-v1.5` on CPU,
baked into the image.
