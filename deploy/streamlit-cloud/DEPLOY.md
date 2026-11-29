# Deploying ForgeAI to Streamlit Community Cloud

**Live app:** https://forgeai-aditya.streamlit.app/

Streamlit Community Cloud is free and deploys straight from your **public GitHub repo**. There is no Docker,
and each app gets about 1 GB of RAM. Once the repo is pushed, deploying takes about 5 minutes.

## What runs there

```
streamlit run deploy/streamlit-cloud/app.py        (one process, started from the repo root)
├── st.secrets → os.environ   GROQ_API_KEY, FORGEAI_MODEL, … (secrets win; env vars are the fallback)
├── hosted defaults           Groq + qwen/qwen3.8-27b, fastembed (ONNX) embeddings, SQLite in /tmp,
│                             forced fast profile, 1 build at a time, ≤5 builds/day, 5 files × 5 MB
├── FastAPI app, in-process   same endpoints/auth/limits, called through an ASGI client (no port)
├── 3 demo agents             runs/fast_profile_7b/* registered + indexes built once per process
└── forgeai/webui.py          the same UI as the local `streamlit run ui/app.py`
```

Dependencies come from `deploy/streamlit-cloud/requirements.txt`. Cloud reads the file next to the
entrypoint before the root one, so the root `requirements.txt` (which includes torch) is ignored. This file
has no torch or sentence-transformers: embeddings use fastembed (ONNX Runtime) with the same
`BAAI/bge-small-en-v1.5` model.

## Memory (measured locally)

These numbers come from `/usr/bin/time -l` on macOS arm64, in a clean Python 3.12 venv built only from this
`requirements.txt` (plus `ollama`, which the measurement needs: Groq was replaced by a local `qwen2.5:3b` so
the build could run without a key). The run boots the real entrypoint through Streamlit's `AppTest` with an
empty model cache, chats once with each demo agent, runs a **full forced-fast build** in the same process,
then chats with the new agent.

| | peak RSS |
|---|---|
| first attempt: fastembed's default batch of 32 (spike while indexing the demos at boot) | 745 MiB |
| **final: embedding batch 4 (`FORGEAI_EMBED_BATCH`, the fastembed default now)** | **473 MiB** (max RSS 496 MB) |
| … steady state after boot and chats | ~420 MB |
| … during the build (profile → optimize, 195 s) | 150–420 MB |

So the peak is under half of the ~1 GB limit. Some caveats:
- RSS on Linux will differ somewhat.
- `AppTest` doesn't start Streamlit's web server, which adds tens of MB.
- Every visitor shares this one process, so very large uploads add their size on top. The 5 × 5 MB caps
  keep that small.


## 0. Before you start

1. **Push this repo to GitHub as a public repository.** Cloud deploys from the `main` branch, and every
   later push redeploys automatically:
   ```bash
   cd ~/forgeai && git push -u origin main
   ```
2. **Groq API key.** Create one at <https://console.groq.com/keys>.

## 1. Create the app (click by click)

1. Open **<https://share.streamlit.io>** and click **Continue with GitHub**. Authorise Streamlit for your
   GitHub account.
2. In your workspace, click **Create app** (upper-right corner).
3. When asked *"Do you already have an app?"*, click **Yup, I have an app**.
4. Fill in the form:
   | field | value |
   |---|---|
   | **Repository** | `<your-github-user>/forgeai` |
   | **Branch** | `main` |
   | **Main file path** | `deploy/streamlit-cloud/app.py` |
   | **App URL** (optional) | `forgeai-aditya` → `https://forgeai-aditya.streamlit.app/` |
5. Click **Advanced settings**, then:
   - **Python version:** choose **3.12**, the version the requirements were tested on.
   - **Secrets:** paste the TOML below with your real key:
     ```toml
     GROQ_API_KEY = "gsk_your_key_here"
     FORGEAI_MODEL = "qwen/qwen3.8-27b"   # recommended (also the default); see "Which model" below

     # optional overrides (defaults shown)
     # FORGEAI_MAX_BUILDS_PER_DAY = "5"
     ```
   - Click **Save**.
6. Click **Deploy**. The first install takes 2–4 minutes. When the app starts, the first page load
   downloads the 67 MB embedding model and indexes the three demo agents, which takes about 30 seconds
   (spinner: *"Starting ForgeAI…"*). After that, every visitor gets the warm, already-indexed agents.

## 2. Check it

1. **Chat with an agent:**
   - Pick `demo-hr-policy` and ask *"How many days of annual leave do I get?"*. The answer should cite
     the policy document.
   - Pick `demo-ship-spares` and ask about a part number from the catalogue. You should see a
     `csv_lookup` tool call.
   - Pick `demo-garden` and ask *"What's the weather at the gardens right now?"*. The answer should name
     **Leeds, England, United Kingdom** (the agent's default location), never a Greenfield elsewhere. Then ask
     *"What's the weather in Paris?"*. It should answer *"I can only report weather for the gardens in Leeds,
     United Kingdom."*
   - Ask any agent something out of scope. It should refuse.
2. **Build a new agent:** the tab says builds use the fast profile (20 evals, 1 iteration). Upload 1–5
   documents, write a brief, then click **Start build** and follow it in **Builds & report**.
   - It takes 10–20 minutes on Groq's free tier.
   - A second build while one is running returns *"another build is already running"*.
3. **Logs:** in the app, open **Manage app** (lower-right corner). Look for a line like
   `forgeai: secrets applied=['GROQ_API_KEY'] model=qwen/qwen3.8-27b embed=fastembed agents preloaded=3`.
   It shows secret *names* only, never values.

## Configuration (all optional, set in the Secrets TOML)

| key | default | notes |
|---|---|---|
| `GROQ_API_KEY` | none | Required for chat and builds. |
| `FORGEAI_MODEL` / `FORGEAI_JUDGE_MODEL` | `qwen/qwen3.8-27b` | **Recommended.** Any Groq chat model (<https://console.groq.com/docs/models>); see below. |
| `FORGEAI_OPENAI_EXTRA_BODY` | unset (`{"reasoning_effort": "low"}` only if a gpt-oss model is chosen) | Extra request fields. |
| `OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` | Any OpenAI-compatible endpoint. |
| `FORGEAI_MAX_BUILDS_PER_DAY` | `5` | Per rolling 24 h; demo agents don't count. |
| `FORGEAI_MAX_UPLOAD_FILES` / `FORGEAI_MAX_UPLOAD_MB` | `5` / `5` | Enforced by the API and the UI. |
| `FORGEAI_RATE_LIMIT_MAX_WAIT` | `60` | Longest Groq-requested wait before a build stops with "rate limit reached". |

### Which model

Use **`FORGEAI_MODEL = "qwen/qwen3.8-27b"`** (the default since phase 12). Found on the deployed app:
- `openai/gpt-oss-20b` / `openai/gpt-oss-120b` returned **HTTP 400** with ForgeAI's request format, so every
  chat and build failed. The exact cause wasn't pinned down; see `docs/ai-usage.md` O4.
- `llama-3.3-70b-versatile` is no longer served on the free tier (HTTP 404).

Write values as TOML strings (`"5"`). To change secrets later: **Manage app** → **⋮** → **Settings** →
**Secrets**. Saving restarts the app.

## Free-tier limits (Groq)

Groq's free-tier limits are per model and change over time; check yours at
<https://console.groq.com/settings/limits>. At the ~8K tokens/min and ~200K tokens/day typical of the free tier:
- **Builds:** a fast build uses 80–160K tokens, so expect **about one build per day per key**.
- **Chat:** costs about 1–3K tokens per question.
- **On a 429:** ForgeAI waits as long as Groq's reset headers say, and retries.
- **If the daily quota is gone:** the build stops with a clear "free-tier rate limit" message and is marked
  `failed`. It is never scored on fallback output.

## Things to know about Community Cloud

- **Ephemeral disk:** builds, uploads and the SQLite DB live in `/tmp` and disappear when the app restarts
  or redeploys. The three demo agents come back automatically from the repo.
- **Sleeping:** apps sleep after a period without visitors. Opening the URL wakes the app, and the first
  load repeats the ~30 s warm-up.
- **One process for all visitors:** a build runs in a background thread of the same process. That is why
  only one build runs at a time, and why the memory budget below matters.

## Troubleshooting

| symptom | fix |
|---|---|
| "No LLM API key is configured" banner | Add `GROQ_API_KEY` to Secrets, then Save; the app restarts. |
| Chat: "rejected the request (HTTP 401)" | The key is wrong or revoked. Replace it in Secrets. |
| Chat: "rejected the request (HTTP 404)" | Groq no longer serves the model. Set `FORGEAI_MODEL`. |
| Chat: "rejected the request (HTTP 400)" on a gpt-oss model | Switch to `FORGEAI_MODEL = "qwen/qwen3.8-27b"`. |
| "rate limit reached" | The free-tier limit was hit. Wait a minute; the daily quota can take up to 24 h. |
| `ModuleNotFoundError` during install | Check that **Main file path** is exactly `deploy/streamlit-cloud/app.py`, so Cloud picks up the requirements file next to it. |
| App killed / "Oh no" after a big upload | Memory limit. Keep the default 5 MB × 5 file caps. |
