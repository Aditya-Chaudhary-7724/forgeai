# ForgeAI on Hugging Face Spaces (Docker SDK). One container:
#   FastAPI  (uvicorn, 127.0.0.1:8000, private)  <-  Streamlit UI (0.0.0.0:7860, public)
# LLM = Groq's OpenAI-compatible API; embeddings = bge-small on CPU, baked into the image.
#
# Build context is a *staged* Space folder, not this repo: run deploy/hf-space/prepare_space.sh first.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# CPU-only torch first, so requirements.txt can't pull multi-GB CUDA wheels.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0"
COPY requirements.txt /tmp/requirements.txt
RUN grep -v -E '^(torch|psycopg2-binary|pytest|pytest-asyncio|ollama)==' /tmp/requirements.txt > /tmp/req.txt \
    && pip install -r /tmp/req.txt

# Spaces run the container as uid 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface
WORKDIR /home/user/app

# Bake the embedding model into the image so a cold start needs no download.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5', device='cpu')"

COPY --chown=user pyproject.toml README.md ./
COPY --chown=user forgeai ./forgeai
COPY --chown=user prompts ./prompts
COPY --chown=user ui ./ui
COPY --chown=user demo_agents ./demo_agents
COPY --chown=user start.sh ./start.sh
RUN pip install --user --no-deps -e . && chmod +x start.sh

# Non-secret defaults. Every one can be overridden as a Space *variable*. Secrets (GROQ_API_KEY,
# FORGEAI_API_KEY) come only from Space secrets at runtime and are never baked into the image.
ENV HF_HUB_OFFLINE=1 \
    FORGEAI_LLM_BACKEND=openai \
    OPENAI_BASE_URL=https://api.groq.com/openai/v1 \
    FORGEAI_MODEL=openai/gpt-oss-20b \
    FORGEAI_JUDGE_MODEL=openai/gpt-oss-20b \
    FORGEAI_LLM_TIMEOUT=90 \
    FORGEAI_RATE_LIMIT_RETRIES=5 \
    FORGEAI_RATE_LIMIT_MAX_WAIT=60 \
    FORGEAI_EMBED_BACKEND=sentence-transformers \
    FORGEAI_EMBED_MODEL=BAAI/bge-small-en-v1.5 \
    FORGEAI_FORCE_FAST=1 \
    FORGEAI_MAX_ACTIVE_BUILDS=1 \
    FORGEAI_MAX_BUILDS_PER_DAY=5 \
    FORGEAI_MAX_UPLOAD_FILES=5 \
    FORGEAI_MAX_UPLOAD_MB=5 \
    FORGEAI_PRELOAD_AGENTS=1 \
    FORGEAI_API_URL=http://127.0.0.1:8000

EXPOSE 7860
CMD ["./start.sh"]
