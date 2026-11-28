#!/usr/bin/env bash
# Stage a Hugging Face Space folder from this repo:  deploy/hf-space/prepare_space.sh <space-dir>
# <space-dir> can be an empty folder or a clone of your Space repo (its .git is left untouched).
set -euo pipefail
OUT="${1:?usage: prepare_space.sh <space-dir>}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/deploy/hf-space"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
[ "$OUT" != "$ROOT" ] || { echo "refusing to stage into the repo root"; exit 1; }

# Paths this script owns in the Space; everything else (e.g. .git, .gitattributes) is left alone.
rm -rf "$OUT/forgeai" "$OUT/prompts" "$OUT/ui" "$OUT/demo_agents"
cp -R "$ROOT/forgeai" "$ROOT/prompts" "$ROOT/ui" "$OUT/"
cp "$ROOT/pyproject.toml" "$ROOT/requirements.txt" "$OUT/"
cp "$HERE/Dockerfile" "$HERE/README.md" "$HERE/start.sh" "$HERE/.dockerignore" "$OUT/"
find "$OUT" -name '__pycache__' -type d -prune -exec rm -rf {} +

# The three committed demo agents (leak-free fast-profile builds): definition, docs and artifacts.
# Indexes are not shipped; the API builds them in memory at startup.
mkdir -p "$OUT/demo_agents"
for pair in hr_policy:hr-policy ship_spares:procurement greenfield_garden:greenfield; do
  name="${pair%%:*}"; pattern="${pair##*:}"
  src="$(ls -d "$ROOT"/runs/fast_profile_7b/*"$pattern"* | tail -1)"
  cp -R "$src" "$OUT/demo_agents/$name"
done
echo "staged Space in $OUT"
du -sh "$OUT" | cut -f1
