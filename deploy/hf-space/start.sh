#!/usr/bin/env bash
# Start the private API, register the bundled demo agents, then serve the public Streamlit UI.
# If either process exits, the container exits, so the Space restarts instead of half-working.
set -euo pipefail
cd "$(dirname "$0")"

# Persistent storage (/data) if the Space has it, else the container's ephemeral disk.
if [ -d /data ] && [ -w /data ]; then DATA=/data/forgeai; else DATA="$PWD/data"; fi
mkdir -p "$DATA"
export DATABASE_URL="${DATABASE_URL:-sqlite:///$DATA/forgeai.db}"
export FORGEAI_RUNS_DIR="${FORGEAI_RUNS_DIR:-$DATA/runs}"
export FORGEAI_CACHE_DIR="${FORGEAI_CACHE_DIR:-$DATA/cache}"
# gpt-oss models only: low reasoning effort keeps latency and token spend down (other models reject the field).
case "${FORGEAI_MODEL:-}" in
  openai/gpt-oss*) if [ -z "${FORGEAI_OPENAI_EXTRA_BODY+x}" ]; then export FORGEAI_OPENAI_EXTRA_BODY='{"reasoning_effort":"low"}'; fi ;;
esac

if [ -z "${GROQ_API_KEY:-}${OPENAI_API_KEY:-}" ]; then
  echo "WARNING: GROQ_API_KEY is not set (add it as a Space secret). The UI will start, but chat and builds will fail."
fi
if [ -z "${FORGEAI_API_KEY:-}" ]; then
  # The API only listens on 127.0.0.1 and only the UI calls it, so a per-boot random key is safe.
  FORGEAI_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export FORGEAI_API_KEY
  echo "FORGEAI_API_KEY not set: generated an ephemeral one for this boot."
fi

python -m forgeai.api.seed \
  --id demo-hr-policy   --run demo_agents/hr_policy \
  --id demo-ship-spares --run demo_agents/ship_spares \
  --id demo-garden      --run demo_agents/greenfield_garden

uvicorn forgeai.api.main:app --host 127.0.0.1 --port 8000 --workers 1 --log-level info &
API_PID=$!
for _ in $(seq 1 60); do
  if python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" 2>/dev/null; then
    break
  fi
  sleep 1
done

# XSRF/CORS off: Spaces serve the app inside an iframe on another origin, where Streamlit's XSRF cookie
# breaks file uploads (HTTP 403). The API behind it is private and bearer-protected.
streamlit run ui/app.py \
  --server.address 0.0.0.0 --server.port 7860 --server.headless true \
  --server.maxUploadSize "${FORGEAI_MAX_UPLOAD_MB:-5}" \
  --server.enableXsrfProtection false --server.enableCORS false \
  --browser.gatherUsageStats false &
UI_PID=$!

trap 'kill $API_PID $UI_PID 2>/dev/null || true' TERM INT
set +e
wait -n $API_PID $UI_PID
EXIT=$?
kill $API_PID $UI_PID 2>/dev/null || true
exit $EXIT
