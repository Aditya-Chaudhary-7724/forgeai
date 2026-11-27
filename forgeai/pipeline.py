"""The build pipeline. Shared by the CLI (`forgeai build`) and the API (POST /builds).

brief + docs -> profile -> interview -> requirements -> tools -> groundability -> agent
-> evals -> baseline -> judge calibration -> critic/optimizer -> final -> report.
Every artifact is a Pydantic model written to runs/<run_id>/.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from pydantic import BaseModel

from forgeai.config import Settings, get_settings
from forgeai.evals.generator import generate_evalset
from forgeai.evals.harness import evaluate_set
from forgeai.generator.generator import choose_retrieval, generate_agent, select_tools
from forgeai.intake.groundability import apply_groundability
from forgeai.intake.interviewer import Asker, build_requirements, generate_questions, interview
from forgeai.intake.profiler import profile_corpus
from forgeai.judge.calibration import calibrate
from forgeai.llm import UsageTracker, build_client
from forgeai.optimizer.loop import make_classifier, optimize
from forgeai.rag import HybridIndex, chunk_corpus, get_embedder
from forgeai.rag.loaders import SUPPORTED_SUFFIXES
from forgeai.report import build_report
from forgeai.runner.agent import AgentRuntime, save_definition
from forgeai.schemas import EvalRun, IterationRecord, Requirements
from forgeai.textutil import slugify

STAGES = ["profile", "interview", "requirements", "tools", "groundability", "review", "generate", "evals",
          "tournament", "baseline", "calibration", "optimize", "report"]


@dataclass
class BuildHooks:
    stage: Callable[[str], None] = lambda s: None
    log: Callable[[str], None] = lambda m: None
    eval_run: Callable[[EvalRun], None] = lambda r: None
    iteration: Callable[[IterationRecord], None] = lambda r: None


@dataclass
class BuildConfig:
    brief: str
    docs_dir: Path
    unattended: bool = True
    asker: Asker | None = None
    max_iters: int = 3
    n_evals: int = 38
    patience: int = 1
    min_gain: float = 0.0
    run_id: str | None = None
    settings: Settings = field(default_factory=get_settings)
    token_budget: int | None = None  # stop optimising once total tokens exceed this
    time_budget_s: float | None = None
    # stretch: human checkpoint on requirements (ignored when unattended) and prompt tournament
    review: Callable[[Requirements], tuple[Requirements, list[str]]] | None = None
    tournament: bool = False


@dataclass
class BuildResult:
    run_id: str
    run_dir: Path
    baseline: dict
    final: dict
    flagged_gaps: list[str]
    tools: list[str]


def make_run_id(brief: str) -> str:
    words = " ".join(brief.split()[:6])
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_{slugify(words, 32)}"


def write_json(path: Path, obj: BaseModel | dict | list) -> None:
    data = obj.model_dump(mode="json") if isinstance(obj, BaseModel) else obj
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def copy_docs(src: Path, dst: Path) -> list[str]:
    dst.mkdir(parents=True, exist_ok=True)
    copied = []
    for p in sorted(src.rglob("*")):
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES and not p.name.startswith("."):
            rel = p.relative_to(src)
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst / rel)
            copied.append(str(rel))
    return copied


def run_build(cfg: BuildConfig, hooks: BuildHooks | None = None) -> BuildResult:
    hooks = hooks or BuildHooks()
    s = cfg.settings
    t0 = time.time()
    run_id = cfg.run_id or make_run_id(cfg.brief)
    run_dir = s.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "brief.txt").write_text(cfg.brief.strip() + "\n", encoding="utf-8")
    docs_dir = run_dir / "docs"
    if not copy_docs(cfg.docs_dir, docs_dir):
        raise ValueError(f"no supported documents (pdf/txt/md/csv) in {cfg.docs_dir}")
    build_log: list[str] = []

    def log(msg: str) -> None:
        line = f"[{time.time() - t0:7.1f}s] {msg}"
        build_log.append(line)
        (run_dir / "build.log").write_text("\n".join(build_log) + "\n", encoding="utf-8")
        hooks.log(msg)

    usage = UsageTracker()
    llm = build_client(s, model=s.model, usage=usage)
    judge_llm = llm.with_model(s.judge_model)

    def stage(name: str) -> None:
        hooks.stage(name)
        log(f"stage: {name}")

    # ---------------------------------------------------------------- intake
    stage("profile")
    with usage.stage("intake"):
        profile, docs = profile_corpus(docs_dir, llm)
        write_json(run_dir / "doc_profile.json", profile)
        log(f"profiled {len(profile.docs)} docs ({profile.kind}, {profile.total_words} words)")

        stage("interview")
        questions, q_log = generate_questions(cfg.brief, profile, llm)
        asker = None if cfg.unattended else cfg.asker
        clarifications = interview(questions, asker)
        write_json(run_dir / "intake_transcript.json", {
            "mode": "unattended" if asker is None else "interactive",
            "questions": [q.model_dump() for q in questions], "selection_log": q_log,
            "clarifications": [c.model_dump() for c in clarifications]})

        stage("requirements")
        req = build_requirements(cfg.brief, profile, clarifications, llm)
        write_json(run_dir / "requirements.draft.json", req)

    stage("tools")
    with usage.stage("generator"):
        selection = select_tools(req, profile, llm, cfg.brief)
    write_json(run_dir / "tool_selection.json", selection.model_dump() | {"accepted": selection.accepted})
    log(f"tools accepted={selection.accepted} rejected={[d.tool for d in selection.decisions if not d.accepted]}")

    stage("groundability")
    retrieval_cfg, _ = choose_retrieval(profile, docs)
    embedder = get_embedder(s)
    index = HybridIndex(chunk_corpus(docs, retrieval_cfg), embedder)
    index_cache = {(retrieval_cfg.chunk_size, retrieval_cfg.chunk_overlap, retrieval_cfg.table_rows_per_chunk): index}
    with usage.stage("groundability"):
        req, ground = apply_groundability(req, index, llm, profile=profile, tools=selection.accepted)
    review_log: list[str] = []
    if cfg.review is not None and not cfg.unattended:
        stage("review")
        req, review_log = cfg.review(req)
        log("; ".join(review_log))
    write_json(run_dir / "groundability.json", ground)
    write_json(run_dir / "requirements.json", req)
    if review_log:
        write_json(run_dir / "requirements_review.json", {"log": review_log})
    log(f"groundability: {sum(i.verdict == 'SUPPORTED' for i in ground.items)} supported, "
        f"{sum(i.verdict == 'PARTIAL' for i in ground.items)} partial, flagged gaps={[g.topic for g in req.flagged_gaps]}")

    stage("generate")
    with usage.stage("generator"):
        agent_id = f"{slugify(req.agent_name, 24)}-{run_id.split('_')[0]}"
        defn, selection, notes = generate_agent(req, profile, docs, llm, agent_id=agent_id, brief=cfg.brief,
                                                model=s.model, selection=selection)
    save_definition(defn, run_dir / "agent_definition.v1.yaml")
    write_json(run_dir / "generation_notes.json", notes)
    runtime = AgentRuntime(defn, docs_dir, llm=llm, settings=s, embedder=embedder, _docs=docs,
                           _index_cache=index_cache)

    stage("evals")
    with usage.stage("evals"):
        evalset = generate_evalset(req, profile, docs, runtime.index, defn.tools, llm, total=cfg.n_evals)
    write_json(run_dir / "evalset.json", evalset)
    log(f"eval set: {len(evalset.cases)} cases, {len(evalset.dropped)} dropped, sha256 {evalset.sha256[:12]}")

    tournament = None
    if cfg.tournament:
        from forgeai.optimizer.tournament import run_tournament

        stage("tournament")
        with usage.stage("tournament"):
            runtime, tournament, _ = run_tournament(runtime, evalset, judge_llm=judge_llm, llm=llm)
        write_json(run_dir / "tournament.json", tournament)
        save_definition(runtime.definition, run_dir / "agent_definition.v1.yaml")
        log(f"prompt tournament winner: {tournament.winner} "
            f"({[(e.name, e.train_score) for e in tournament.entries]})")

    classifier = make_classifier(llm)
    stage("baseline")
    with usage.stage("eval_baseline"):
        baseline = evaluate_set(runtime, evalset, judge_llm=judge_llm, label="baseline", classifier=classifier)
    write_json(run_dir / "eval_results_baseline.json", baseline)
    hooks.eval_run(baseline)
    log(f"baseline: overall={baseline.scorecard.overall:.3f} by_split={baseline.scorecard.by_split}")

    stage("calibration")
    with usage.stage("calibration"):
        calibration = calibrate(runtime, evalset, judge_llm)
    write_json(run_dir / "judge_calibration.json", calibration)
    log(f"judge calibration: catch={calibration.catch_rate} known_good_pass={calibration.known_good_pass_rate}")

    stage("optimize")

    def budget_ok() -> bool:
        if cfg.token_budget is not None and usage.total_tokens() > cfg.token_budget:
            log(f"token budget {cfg.token_budget} exceeded ({usage.total_tokens()})")
            return False
        if cfg.time_budget_s is not None and time.time() - t0 > cfg.time_budget_s:
            log(f"time budget {cfg.time_budget_s}s exceeded")
            return False
        return True

    with usage.stage("optimize"):
        best_rt, final_run, it_log, iter_runs = optimize(
            runtime, evalset, baseline, judge_llm=judge_llm, critic_llm=llm, max_iters=cfg.max_iters,
            patience=cfg.patience, min_gain=cfg.min_gain, notify=log, budget_ok=budget_ok, scope=req.scope)
    for rec in it_log.iterations:
        hooks.iteration(rec)
    for r in iter_runs:
        write_json(run_dir / f"eval_results_{r.label}.json", r)
        hooks.eval_run(r)
    write_json(run_dir / "iteration_log.json", it_log)
    save_definition(best_rt.definition, run_dir / "agent_definition.yaml")
    from forgeai.optimizer.examples import leakage_check

    leakage = leakage_check(best_rt.definition, evalset.cases, best_rt.index)
    write_json(run_dir / "leakage_check.json", leakage.model_dump() | {"ok": leakage.ok})
    log(f"leakage check: {len(leakage.leaks)} leak(s) among {leakage.n_examples} prompt example(s), "
        f"max cosine {leakage.max_cosine}")
    if not leakage.ok:
        raise RuntimeError(f"leakage check failed: {leakage.leaks[:3]}")
    final_run = final_run.model_copy(update={"label": "final"})
    write_json(run_dir / "eval_results_final.json", final_run)
    log(f"final: v{best_rt.definition.version} overall={final_run.scorecard.overall:.3f} "
        f"by_split={final_run.scorecard.by_split} ({it_log.stop_reason})")

    stage("report")
    rep = usage.report()
    budget = {"tokens": cfg.token_budget, "seconds": cfg.time_budget_s, "min_gain": cfg.min_gain,
              "patience": cfg.patience, "max_iters": cfg.max_iters}
    write_json(run_dir / "usage.json", rep)
    md = build_report(run_id=run_id, brief=cfg.brief, model=s.model, judge_model=s.judge_model, profile=profile,
                      requirements=req, groundability=ground, tools=selection, initial=defn,
                      final=best_rt.definition, evalset=evalset, baseline=baseline, final_run=final_run,
                      iterations=it_log, calibration=calibration, usage=rep, wall_time_s=time.time() - t0,
                      intake_log=q_log, tournament=tournament, review_log=review_log, budget=budget,
                      leakage=leakage.model_dump() | {"ok": leakage.ok})
    (run_dir / "report.md").write_text(md, encoding="utf-8")
    summary = {
        "run_id": run_id, "agent_id": best_rt.definition.id, "model": s.model, "judge_model": s.judge_model,
        "baseline": baseline.scorecard.model_dump(), "final": final_run.scorecard.model_dump(),
        "final_version": best_rt.definition.version, "flagged_gaps": [g.topic for g in req.flagged_gaps],
        "tools": best_rt.definition.tools, "stop_reason": it_log.stop_reason,
        "wall_time_s": round(time.time() - t0, 1), "tokens": rep.total.prompt_tokens + rep.total.completion_tokens,
        "budget": budget,
    }
    write_json(run_dir / "build_summary.json", summary)
    log("done")
    return BuildResult(run_id=run_id, run_dir=run_dir, baseline=summary["baseline"], final=summary["final"],
                       flagged_gaps=summary["flagged_gaps"], tools=summary["tools"])
