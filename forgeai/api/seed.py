"""Register an existing run folder (e.g. a committed demo build) as a finished build, so its agent can be
chatted with through the API without rebuilding it.

    python -m forgeai.api.seed --id demo-hr --run runs/<run_id> [--run ...]   (ids pair with runs, in order)

The run folder is copied under FORGEAI_RUNS_DIR and its agent definition is re-pointed at the *current*
FORGEAI_MODEL, because the committed agents were built on a local model the host may not serve.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from forgeai.config import Settings, get_settings
from forgeai.db import Repository, init_db, session_factory
from forgeai.runner.agent import load_definition, save_definition

SEED_PREFIX = "demo-"


def register_run(repo: Repository, build_id: str, src: Path, settings: Settings) -> Path:
    src = src.resolve()
    summary = json.loads((src / "build_summary.json").read_text(encoding="utf-8"))
    dest = (settings.runs_dir / src.name).resolve()
    if dest != src:
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(src, dest)
    defn_path = dest / "agent_definition.yaml"
    defn = load_definition(defn_path)
    if defn.model != settings.model:
        save_definition(defn.model_copy(update={"model": settings.model}), defn_path)
    brief = (dest / "brief.txt").read_text(encoding="utf-8") if (dest / "brief.txt").exists() else ""
    fields = dict(status="succeeded", stage="done", run_id=summary["run_id"], run_dir=str(dest),
                  agent_id=summary["agent_id"], error=None,
                  scorecard={"baseline": summary["baseline"], "final": summary["final"],
                             "flagged_gaps": summary.get("flagged_gaps", []), "tools": summary.get("tools", [])})
    if repo.get_build(build_id) is None:
        repo.create_build(build_id, brief=brief, docs_dir=str(dest / "docs"),
                          model=f"{summary.get('model', '?')} (built) → {settings.model} (serving)",
                          options={"seeded_from": src.name})
    repo.update_build(build_id, **fields)
    return dest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", action="append", required=True, help=f"build id (convention: {SEED_PREFIX}<name>)")
    ap.add_argument("--run", action="append", required=True, type=Path, help="run folder with build_summary.json")
    args = ap.parse_args(argv)
    if len(args.id) != len(args.run):
        ap.error("--id and --run must be given the same number of times")
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        init_db(settings.database_url)
    repo = Repository(session_factory(settings.database_url))
    for build_id, run in zip(args.id, args.run):
        dest = register_run(repo, build_id, run, settings)
        print(f"seeded {build_id} -> {dest}")


if __name__ == "__main__":
    main()
