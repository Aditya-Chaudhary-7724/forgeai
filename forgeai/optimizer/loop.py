"""Critic-optimizer loop: classify -> patch -> re-run -> keep or revert.

Decisions use the TRAIN split only; the held-out TEST split is evaluated and
reported every iteration but its failures are never shown to the critic.
"""

from __future__ import annotations

import difflib
from collections import Counter
from typing import Callable

from forgeai.evals.harness import evaluate
from forgeai.llm import LLMClient
from forgeai.optimizer.classifier import classify_failure
from forgeai.optimizer.patches import propose_patch
from forgeai.runner.agent import AgentRuntime, definition_yaml
from forgeai.schemas import EvalRun, EvalSet, IterationLog, IterationRecord, ScoreSnapshot

PRIORITY = ["RETRIEVAL_MISS", "WRONG_REFUSAL", "HALLUCINATION", "PROMPT_DEFECT"]
Notify = Callable[[str], None]


def snapshot(run: EvalRun) -> ScoreSnapshot:
    sc = run.scorecard
    return ScoreSnapshot(train=sc.by_split.get("train", 0.0), test=sc.by_split.get("test", 0.0), overall=sc.overall,
                         by_category=sc.by_category)


def make_classifier(tiebreak_llm: LLMClient | None):  # type: ignore[no-untyped-def]
    return lambda case, res, rt: classify_failure(case, res, rt, tiebreak_llm)


def diff_definitions(a: AgentRuntime, b: AgentRuntime) -> str:
    return "".join(difflib.unified_diff(definition_yaml(a.definition).splitlines(True),
                                        definition_yaml(b.definition).splitlines(True),
                                        fromfile=f"v{a.definition.version}", tofile=f"v{b.definition.version}"))


def optimize(runtime: AgentRuntime, evalset: EvalSet, baseline: EvalRun, *, judge_llm: LLMClient | None,
             critic_llm: LLMClient | None, max_iters: int = 3, patience: int = 1, min_gain: float = 0.0,
             notify: Notify | None = None, budget_ok: Callable[[], bool] | None = None
             ) -> tuple[AgentRuntime, EvalRun, IterationLog, list[EvalRun]]:
    log = IterationLog(max_iters=max_iters)
    best_rt, best_run = runtime, baseline
    history: list[str] = []
    runs: list[EvalRun] = []
    no_gain = 0
    cases_by_id = {c.id: c for c in evalset.cases}
    classifier = make_classifier(critic_llm)
    say = notify or (lambda _m: None)

    for it in range(1, max_iters + 1):
        if budget_ok is not None and not budget_ok():
            log.stop_reason = f"budget exhausted before iteration {it}"
            break
        train_fail = [r for r in best_run.results if r.split == "train" and not r.passed]
        if not train_fail:
            log.stop_reason = "all train cases pass"
            break
        counts = Counter(r.failure_class or "UNCLASSIFIED" for r in train_fail)
        ordered = sorted((c for c in counts if c in PRIORITY), key=lambda c: (-counts[c], PRIORITY.index(c)))
        proposal = None
        target = None
        for target in ordered:  # if every option for the top class is exhausted, try the next class
            failing = [(cases_by_id[r.case_id], r) for r in train_fail if r.failure_class == target]
            proposal = propose_patch(target, failing, best_rt.definition, history, critic_llm)
            if proposal:
                break
        before = snapshot(best_run)
        if proposal is None:
            log.iterations.append(IterationRecord(
                iteration=it, failure_counts=dict(counts), target_class=None, targeted_case_ids=[], patch=None,
                rationale="no untried patch left for any failure class", diff="", score_before=before,
                score_after=None, kept=False, decision_reason="stopped"))
            log.stop_reason = "no applicable patch left"
            break
        patch, new_def = proposal
        history.append(patch.kind)
        new_def.version = best_rt.definition.version + 1
        cand_rt = best_rt.with_definition(new_def)
        targeted = [r.case_id for r in train_fail if r.failure_class == target]
        say(f"iteration {it}: {target} x{counts[target]} -> {patch.kind}: {patch.description}")
        cand_run = evaluate(cand_rt, evalset.cases, judge_llm=judge_llm, label=f"iter{it}",
                            evalset_sha=evalset.sha256, classifier=classifier)
        runs.append(cand_run)
        after = snapshot(cand_run)
        gain = after.train - before.train
        fixed = [cid for cid in targeted if next(r for r in cand_run.results if r.case_id == cid).passed]
        rationale = (f"{counts[target]} train failure(s) classified {target}; patch {patch.kind}: "
                     f"{patch.description}. Fixed {len(fixed)}/{len(targeted)} targeted case(s).")
        if gain > min_gain:
            kept, reason = True, f"train score {before.train:.3f} -> {after.train:.3f} (+{gain:.3f}); kept"
            diff = diff_definitions(best_rt, cand_rt)
            best_rt, best_run = cand_rt, cand_run
            no_gain = 0
        else:
            kept = False
            reason = (f"train score {before.train:.3f} -> {after.train:.3f} ({gain:+.3f}); "
                      + ("reverted (score dropped)" if gain < 0 else "reverted (no gain)"))
            diff = diff_definitions(best_rt, cand_rt)
            no_gain += 1
        log.iterations.append(IterationRecord(
            iteration=it, failure_counts=dict(counts), target_class=target, targeted_case_ids=targeted, patch=patch,
            rationale=rationale, diff=diff, score_before=before, score_after=after, kept=kept, decision_reason=reason))
        say(f"iteration {it}: {reason} | held-out test {before.test:.3f} -> {after.test:.3f}")
        if no_gain >= patience:
            log.stop_reason = f"early stop: {no_gain} iteration(s) without train gain"
            break
    else:
        log.stop_reason = f"reached max_iters={max_iters}"
    if not log.stop_reason:
        log.stop_reason = "completed"
    return best_rt, best_run, log, runs
