"""Critic-optimizer loop: classify -> up to 2 targeted patches -> score each on TRAIN -> keep the better one
only if it beats the current train score, else revert.

The held-out TEST split is never used for decisions and its failures are never shown to the critic; it is
evaluated only for a kept patch (and at baseline) so the report can show train vs held-out.
"""

from __future__ import annotations

import difflib
from collections import Counter
from typing import Callable

from forgeai.evals.harness import evaluate, scorecard
from forgeai.llm import LLMClient
from forgeai.optimizer.classifier import classify_failure
from forgeai.optimizer.examples import leakage_check
from forgeai.optimizer.patches import PatchContext, propose_patch
from forgeai.runner.agent import AgentRuntime, definition_yaml
from forgeai.schemas import (CandidateRecord, EvalRun, EvalSet, IterationLog, IterationRecord, Patch, ScoreSnapshot)

PRIORITY = ["RETRIEVAL_MISS", "WRONG_REFUSAL", "HALLUCINATION", "PROMPT_DEFECT"]
MAX_CANDIDATES = 2
Notify = Callable[[str], None]


def snapshot(run: EvalRun) -> ScoreSnapshot:
    sc = run.scorecard
    return ScoreSnapshot(train=sc.by_split.get("train", 0.0), test=sc.by_split.get("test"), overall=sc.overall,
                         by_category=sc.by_category)


def make_classifier(tiebreak_llm: LLMClient | None):  # type: ignore[no-untyped-def]
    return lambda case, res, rt: classify_failure(case, res, rt, tiebreak_llm)


def diff_definitions(a: AgentRuntime, b: AgentRuntime) -> str:
    return "".join(difflib.unified_diff(definition_yaml(a.definition).splitlines(True),
                                        definition_yaml(b.definition).splitlines(True),
                                        fromfile=f"v{a.definition.version}", tofile=f"v{b.definition.version}"))


def explain(patch: Patch, before: EvalRun, after: EvalRun, targeted: list[str]) -> CandidateRecord:
    """Per-patch evidence: did the agent's behaviour change at all, what got fixed, what broke."""
    b = {r.case_id: r for r in before.results}
    a = {r.case_id: r for r in after.results}
    changed = sum(1 for cid in targeted if cid in a and a[cid].response.answer != b[cid].response.answer)
    fixed = [cid for cid in targeted if cid in a and a[cid].passed]
    broke = [cid for cid, r in a.items() if not r.passed and b[cid].passed]
    other_fixed = [cid for cid, r in a.items() if r.passed and not b[cid].passed and cid not in targeted]
    n = len(targeted)
    if changed == 0 and not other_fixed and not broke:
        why = (f"no observable effect: the agent produced identical answers on all {n} targeted case(s)"
               + (" (a prompt-text patch the model ignored)" if patch.kind.startswith(("prompt.", "refusal."))
                  else ""))
    elif not fixed and not broke:
        why = f"changed {changed}/{n} targeted answer(s) but none of them now passes"
    else:
        why = (f"fixed {len(fixed)}/{n} targeted (+{len(other_fixed)} other), broke {len(broke)} previously "
               f"passing train case(s)")
    return CandidateRecord(patch=patch, train_score=after.scorecard.by_split.get("train", 0.0),
                           targeted_case_ids=targeted, targeted_answers_changed=changed, fixed_case_ids=fixed,
                           broke_case_ids=broke, explanation=why)


def optimize(runtime: AgentRuntime, evalset: EvalSet, baseline: EvalRun, *, judge_llm: LLMClient | None,
             critic_llm: LLMClient | None, max_iters: int = 3, patience: int = 1, min_gain: float = 0.0,
             notify: Notify | None = None, budget_ok: Callable[[], bool] | None = None,
             max_candidates: int = MAX_CANDIDATES, scope: str = "",
             ) -> tuple[AgentRuntime, EvalRun, IterationLog, list[EvalRun]]:
    log = IterationLog(max_iters=max_iters)
    best_rt, best_run = runtime, baseline
    history: list[str] = []
    runs: list[EvalRun] = []
    no_gain = 0
    cases_by_id = {c.id: c for c in evalset.cases}
    train_cases = [c for c in evalset.cases if c.split == "train"]
    test_cases = [c for c in evalset.cases if c.split == "test"]
    classifier = make_classifier(critic_llm)
    say = notify or (lambda _m: None)
    ctx = PatchContext(cases=evalset.cases, index=runtime.index, scope=scope or runtime.definition.description)

    for it in range(1, max_iters + 1):
        if budget_ok is not None and not budget_ok():
            log.stop_reason = f"budget exhausted before iteration {it}"
            break
        train_res = [r for r in best_run.results if r.split == "train"]
        train_fail = [r for r in train_res if not r.passed]
        if not train_fail:
            log.stop_reason = "all train cases pass"
            break
        counts = Counter(r.failure_class or "UNCLASSIFIED" for r in train_fail)
        ordered = sorted((c for c in counts if c in PRIORITY), key=lambda c: (-counts[c], PRIORITY.index(c)))
        proposals = []
        for target in ordered:  # one candidate per failure class, up to max_candidates classes
            if len(proposals) >= max_candidates:
                break
            failing = [(cases_by_id[r.case_id], r) for r in train_fail if r.failure_class == target]
            prop = propose_patch(target, failing, best_rt.definition, history, critic_llm, ctx=ctx)
            if prop and not leakage_check(prop[1], evalset.cases, best_rt.index).ok:
                say(f"iteration {it}: rejected {prop[0].kind}: a prompt example is a near-duplicate of an eval case")
                history.append(prop[0].kind)
                prop = None
            if prop:
                proposals.append((target, prop, [r.case_id for r in train_fail if r.failure_class == target]))
        before = snapshot(best_run)
        if not proposals:
            log.iterations.append(IterationRecord(
                iteration=it, failure_counts=dict(counts), target_class=None, targeted_case_ids=[], patch=None,
                rationale="no untried patch left for any failure class", diff="", score_before=before,
                score_after=None, kept=False, decision_reason="stopped"))
            log.stop_reason = "no applicable patch left"
            break
        base_train = EvalRun(label="train-baseline", agent_version=best_run.agent_version,
                             evalset_sha256=evalset.sha256, results=train_res, scorecard=scorecard(train_res))
        cands: list[tuple[CandidateRecord, AgentRuntime, EvalRun]] = []
        for k, (target, (patch, new_def), targeted) in enumerate(proposals):
            history.append(patch.kind)
            new_def.version = best_rt.definition.version + 1
            cand_rt = best_rt.with_definition(new_def)
            say(f"iteration {it}{'ab'[k]}: {target} x{counts[target]} -> {patch.kind}: {patch.description}")
            cand_run = evaluate(cand_rt, train_cases, judge_llm=judge_llm, label=f"iter{it}{'ab'[k]}-train",
                                evalset_sha=evalset.sha256, classifier=classifier)
            runs.append(cand_run)
            rec = explain(patch, base_train, cand_run, targeted)
            say(f"iteration {it}{'ab'[k]}: train {before.train:.3f} -> {rec.train_score:.3f}; {rec.explanation}")
            cands.append((rec, cand_rt, cand_run))
        best_rec, best_cand_rt, best_cand_run = max(cands, key=lambda x: x[0].train_score)  # first wins ties
        best_rec.chosen = True
        gain = best_rec.train_score - before.train
        diff = diff_definitions(best_rt, best_cand_rt)
        targeted_all = sorted({cid for c, _, _ in cands for cid in c.targeted_case_ids})
        rationale = " | ".join(f"{c.patch.target} -> {c.patch.kind}: {c.patch.description}. Result: {c.explanation} "
                               f"(train {c.train_score:.3f})" for c, _, _ in cands)
        if gain > min_gain:
            test_run = evaluate(best_cand_rt, test_cases, judge_llm=judge_llm, label=f"iter{it}-test",
                                evalset_sha=evalset.sha256, classifier=classifier)
            full = best_cand_run.results + test_run.results
            full_run = EvalRun(label=f"iter{it}", agent_version=best_cand_rt.definition.version,
                               evalset_sha256=evalset.sha256, results=full, scorecard=scorecard(full))
            runs.append(full_run)
            after = snapshot(full_run)
            kept, reason = True, (f"kept {best_rec.patch.kind}: train {before.train:.3f} -> {after.train:.3f} "
                                  f"(+{gain:.3f}); held-out {before.test} -> {after.test}")
            best_rt, best_run = best_cand_rt, full_run
            no_gain = 0
        else:
            after = ScoreSnapshot(train=best_rec.train_score, test=None, overall=best_rec.train_score)
            kept = False
            reason = (f"best candidate {best_rec.patch.kind}: train {before.train:.3f} -> {best_rec.train_score:.3f} "
                      f"({gain:+.3f}); reverted ({'score dropped' if gain < 0 else 'no gain'})")
            no_gain += 1
        log.iterations.append(IterationRecord(
            iteration=it, failure_counts=dict(counts), target_class=best_rec.patch.target,
            targeted_case_ids=targeted_all, patch=best_rec.patch, rationale=rationale, diff=diff,
            score_before=before, score_after=after, kept=kept, decision_reason=reason,
            candidates=[c for c, _, _ in cands]))
        say(f"iteration {it}: {reason}")
        if no_gain >= patience:
            log.stop_reason = f"early stop: {no_gain} iteration(s) without train gain"
            break
    else:
        log.stop_reason = f"reached max_iters={max_iters}"
    if not log.stop_reason:
        log.stop_reason = "completed"
    return best_rt, best_run, log, runs
