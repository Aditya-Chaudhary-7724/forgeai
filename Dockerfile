# ForgeAI API image: slim, non-root, CPU-only torch (for bge-small embeddings).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/.cache/hf \
    FORGEAI_CACHE_DIR=/app/.cache \
    FORGEAI_RUNS_DIR=/app/runs

WORKDIR /app

# CPU wheel first so requirements.txt doesn't pull multi-GB CUDA wheels on x86_64.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0"
COPY requirements.txt .
RUN grep -v -E '^(torch|streamlit|pydeck|altair)==' requirements.txt > /tmp/req.txt \
    && pip install -r /tmp/req.txt

COPY pyproject.toml README.md alembic.ini ./
COPY forgeai ./forgeai
COPY prompts ./prompts
COPY migrations ./migrations
RUN pip install --no-deps -e . \
    && useradd --create-home --uid 10001 forge \
    && mkdir -p /app/runs /app/uploads /app/.cache \
    && chown -R forge:forge /app

USER forge
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Apply migrations, then serve. (The embedding model downloads on first use into the hfcache volume.)
CMD ["sh", "-c", "alembic upgrade head && uvicorn forgeai.api.main:app --host 0.0.0.0 --port 8000"]
