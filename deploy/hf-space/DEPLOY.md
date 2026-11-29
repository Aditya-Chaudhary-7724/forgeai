# Deploying ForgeAI to a Hugging Face Space

These steps produce a public Docker Space that runs ForgeAI with Groq as the LLM, on free CPU hardware.
They take about 15 minutes, most of it spent waiting for the first image build.

Replace `<hf-user>` with your Hugging Face username throughout.

## What gets deployed

```
Space container (port 7860 public)
├── start.sh       seeds the demo agents, starts the API, then the UI; exits if either dies
├── uvicorn        forgeai.api.main:app on 127.0.0.1:8000 (private, bearer-protected)
└── streamlit      ui/app.py on 0.0.0.0:7860, which calls the API internally
```

- **Storage:** SQLite (no Postgres). It lives in `/data` if you enable persistent storage, otherwise on
  the container's ephemeral disk.
- **Embeddings:** `BAAI/bge-small-en-v1.5` on CPU, downloaded during `docker build`. At runtime the Hub is
  never contacted (`HF_HUB_OFFLINE=1`).
- **Demo agents:** the three committed demo agents (HR policy, ship spares, community garden) from
  `runs/fast_profile_7b/`, i.e. the leak-free builds. Their retrieval indexes are built in memory at
  startup, so the Chat tab works immediately.
- **Secrets:** read only from the environment (Space secrets). Nothing is baked into the image.

## 1. Prerequisites (one time)

1. **Groq API key.** Create one at <https://console.groq.com/keys>.
2. **Hugging Face token.** Create one with **write** access at <https://huggingface.co/settings/tokens>.
3. **The `hf` CLI.** It is already in this repo's venv (`huggingface_hub`). Log in yourself; the
   command is interactive:
   ```bash
   cd ~/forgeai && source .venv/bin/activate
   hf auth login          # paste the write token
   hf auth whoami         # check
   ```

## 2. Create the Space

```bash
hf repos create <hf-user>/forgeai --repo-type space --space-sdk docker --public
```

You can also use the web UI: <https://huggingface.co/new-space>. Choose SDK **Docker**, template
**Blank** and hardware **CPU basic (free)**.

## 3. Add the secrets

`GROQ_API_KEY` is required. `FORGEAI_API_KEY` is optional: if it is missing, `start.sh` generates a
random key at every boot. That is safe because only the UI inside the container calls the API.

```bash
read -rs GROQ_API_KEY && export GROQ_API_KEY           # paste the key; it is not echoed or saved in history
hf spaces secrets add <hf-user>/forgeai -s GROQ_API_KEY
unset GROQ_API_KEY
```

You can also add it in the web UI: Space → **Settings** → **Variables and secrets** → **New secret**.
Add it as a *secret*, not a variable: variables are visible to anyone who can see the Space.

## 4. Stage the Space folder

```bash
cd ~/forgeai
deploy/hf-space/prepare_space.sh ~/forgeai-space
```

This copies `forgeai/`, `prompts/`, `ui/`, `pyproject.toml`, `requirements.txt` and the files in
`deploy/hf-space/` into the folder. It copies the three demo agents into `demo_agents/`. The result is
about 1.6 MB.

## 5. Optional: test the image locally first

```bash
cd ~/forgeai-space
docker build -t forgeai-space .                                   # ~2-5 min the first time
docker run --rm -p 7860:7860 -e GROQ_API_KEY="$GROQ_API_KEY" forgeai-space
# open http://localhost:7860
```

With `-e GROQ_API_KEY=dummy` the app still starts and lists the three agents. Chat then answers with a
clear "rejected the request (HTTP 401: Invalid API Key)" error, which is expected.

## 6. Upload

```bash
cd ~/forgeai && source .venv/bin/activate
hf upload <hf-user>/forgeai ~/forgeai-space . --repo-type space --commit-message "Deploy ForgeAI"
```

The demo documents include PDFs. `hf upload` stores binary files correctly by itself. If you prefer
`git push` to the Space repo, run `git lfs install && git lfs track "*.pdf"` first. Without that, the
Hub rejects the binary files.

## 7. Watch it build and check it

```bash
hf spaces logs <hf-user>/forgeai --build -f     # image build (~5-10 min on the first deploy)
hf spaces logs <hf-user>/forgeai -f             # runtime: expect "seeded demo-…" x3, then Streamlit
```

Then open `https://huggingface.co/spaces/<hf-user>/forgeai`:

1. **Chat:** pick `demo-hr-policy` and ask *"How many days of annual leave do I get?"*. Pick
   `demo-ship-spares` and ask for the price of a part number from its catalogue. Ask something
   out of scope; it should be refused.
2. **Build:** paste a brief, upload 1–5 small documents, then click **Start build**. Follow it in
   **Builds & report**. Expect several minutes on the free tier (see limits below).

## Configuration (Space *variables*, all optional)

| variable | default | notes |
|---|---|---|
| `FORGEAI_MODEL` / `FORGEAI_JUDGE_MODEL` | `qwen/qwen3.8-27b` | Any chat model Groq serves; check <https://console.groq.com/docs/models>. |
| `FORGEAI_OPENAI_EXTRA_BODY` | unset (`{"reasoning_effort":"low"}` for gpt-oss models) | Extra request fields. |
| `FORGEAI_OPENAI_JSON_MODE` | `json_object` | `json_schema` = Groq structured outputs (only some models). |
| `OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` | Any OpenAI-compatible endpoint works. |
| `FORGEAI_RATE_LIMIT_RETRIES` / `_MAX_WAIT` | `5` / `60` s | 429 retries. A longer requested wait (e.g. the daily quota) fails fast with a clear message. |
| `FORGEAI_FORCE_FAST` | `1` | Pins every build to 20 evals and 1 optimizer iteration. |
| `FORGEAI_MAX_ACTIVE_BUILDS` | `1` | Concurrent builds; extra requests get HTTP 429. |
| `FORGEAI_MAX_BUILDS_PER_DAY` | `5` | Per rolling 24 h; the demo agents don't count. |
| `FORGEAI_MAX_UPLOAD_FILES` / `_MB` | `5` / `5` | Enforced by the API and the UI. |

Changing a variable restarts the Space; no rebuild is needed.

## Model choice

**Update (phase 12): the default is now `qwen/qwen3.8-27b`.** On the deployed Streamlit Cloud app the
gpt-oss models returned HTTP 400 with ForgeAI's request format, and `llama-3.3-70b-versatile` is no longer
served. The original phase-10 reasoning follows.

### Phase 10: why `openai/gpt-oss-20b` and not a Llama/Qwen 8B instant model

This was checked against Groq's docs on 2026-11-28:

- Groq **retired `llama-3.1-8b-instant` for free and developer tiers on 2026-08-16**. It is now
  enterprise-only, and the deprecations page names `openai/gpt-oss-20b` as its replacement.
- No Llama or Qwen model in the 8B class is still served on the free tier. The only Qwen model is
  `qwen/qwen3.8-27b`, which is a Preview model and about 10× the price of gpt-oss-20b.
- `gpt-oss-20b` is the smallest and fastest production chat model left (about 1000 tok/s), so it is the
  closest fit to "8B-class instant".

If Groq's lineup changes, set `FORGEAI_MODEL`. If you switch to a model that isn't gpt-oss, also set
`FORGEAI_OPENAI_EXTRA_BODY={}`, because `reasoning_effort: low` is specific to gpt-oss. A model Groq
doesn't serve shows up as a clear 404 "rejected the request" error in chat and in builds.

## Free-tier limits

Groq's published base limits for `gpt-oss-20b` are about **30 requests/min, 8K tokens/min and 200K
tokens/day**. Check your own limits at <https://console.groq.com/settings/limits>.

- **Fast builds:** locally, a fast build used 80–160K tokens (`usage.json` in `runs/fast_profile_7b/`).
  So on the free tier:
  - expect **about one hosted build per day per key**;
  - expect it to take **10–20 minutes**, because the per-minute token cap throttles it.
- **Chat:** costs about 1–3K tokens per question.
- **On a 429:** the backend waits for the provider's reset hint and retries. If the wait would exceed
  60 s (the daily quota is gone), the build stops with status `failed` / `RateLimitError`, and the UI
  says the free-tier limit was hit. Chat returns HTTP 429 with the same message.
- **Partial scores:** a rate-limited build is never scored as agent failures. The eval harness re-raises
  provider errors instead of recording them as failed cases.
- **More headroom:** Groq's paid Developer plan raises the limits. You can also run ForgeAI locally
  with Ollama, which has no limits (see the main README).

## Updating the Space

```bash
cd ~/forgeai
deploy/hf-space/prepare_space.sh ~/forgeai-space
hf upload <hf-user>/forgeai ~/forgeai-space . --repo-type space --commit-message "Update ForgeAI"
```

## Troubleshooting

| symptom | cause / fix |
|---|---|
| Banner "No LLM API key is configured" | Add the `GROQ_API_KEY` *secret*, then restart the Space. |
| Chat: "rejected the request (HTTP 401)" | The key is wrong or revoked. Replace the secret. |
| Chat: "rejected the request (HTTP 404)" | The model was retired. Set `FORGEAI_MODEL` (see above). |
| "rate limit reached" | The free-tier limit was hit. Wait a minute; the daily quota can take up to 24 h. |
| "another build is already running" | Only one build at a time (`FORGEAI_MAX_ACTIVE_BUILDS`). |
| Builds disappear after a restart | The disk is ephemeral. Enable persistent storage (`/data` is used automatically). |
| Space is "Sleeping" | Free Spaces sleep after inactivity. The first visit wakes it (allow about a minute). |
| Upload fails with HTTP 403 | `start.sh` disables Streamlit's XSRF check for the Spaces iframe; if you changed `start.sh`, keep that flag. |

## Security notes

- Only port 7860 (Streamlit) is published. The API binds to `127.0.0.1` and still requires the bearer key.
- When the UI reads `FORGEAI_API_KEY` from its environment, it uses the key server-side and never sends
  it to the browser.
- Streamlit's XSRF/CORS checks are off because Spaces embed the app in a cross-origin iframe, where they
  break uploads. The API behind the UI is not reachable from outside.
- Anyone who can open a public Space can spend your Groq quota through it. The build caps above limit
  this. Make the Space private if that matters.
