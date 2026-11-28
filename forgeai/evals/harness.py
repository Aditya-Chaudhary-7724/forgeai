"""Run an agent over an eval set and judge every case."""

from __future__ import annotations

import statistics
from typing import Callable, Iterable

from forgeai.judge.judge import disagreement, judge_case
from forgeai.llm import LLMClient
from forgeai.llm.backends import ProviderFatalError
from forgeai.runner.agent import AgentRuntime
from forgeai.schemas import (AgentResponse, CaseResult, DeterministicChecks, EvalCase, EvalRun, EvalSet, Scorecard)

Classifier = Callable[[EvalCase, CaseResult, AgentRuntime], CaseResult]
Progress = Callable[[int, int, CaseResult], None]


def _rate(results: list[CaseResult]) -> float:
    return round(sum(r.passed for r in results) / len(results), 4) if results else 0.0


def scorecard(results: list[CaseResult]) -> Scorecard:
    cats = sorted({r.category for r in results})
    splits = sorted({r.split for r in results})
    cov = [r.checks.fact_coverage for r in results if r.checks.fact_coverage is not None]
    grd = [r.checks.groundedness for r in results if r.checks.groundedness is not None]
    return Scorecard(
        n=len(results), passed=sum(r.passed for r in results), overall=_rate(results),
        by_category={c: _rate([r for r in results if r.category == c]) for c in cats},
        by_split={s: _rate([r for r in results if r.split == s]) for s in splits},
        by_split_category={s: {c: _rate([r for r in results if r.split == s and r.category == c]) for c in cats
                               if any(r.split == s and r.category == c for r in results)} for s in splits},
        mean_fact_coverage=round(statistics.mean(cov), 3) if cov else None,
        mean_groundedness=round(statistics.mean(grd), 3) if grd else None,
        judge_disagreements=sum(disagreement(r) for r in results),
    )


def evaluate(runtime: AgentRuntime, cases: Iterable[EvalCase], *, judge_llm: LLMClient | None, label: str,
             evalset_sha: str, classifier: Classifier | None = None, progress: Progress | None = None) -> EvalRun:
    cases = list(cases)
    oc = runtime.definition.output_contract
    results: list[CaseResult] = []
    for i, case in enumerate(cases, 1):
        try:
            resp = runtime.answer(case.question)
            texts = [runtime.index.by_id[h.chunk_id].text for h in (resp.trace.retrieved if resp.trace else [])
                     if h.chunk_id in runtime.index.by_id]
            res = judge_case(case, resp, texts, judge_llm=judge_llm, embedder=runtime.embedder,
                             refusal_template=oc.refusal_template, must_cite=oc.must_cite_sources)
        except ProviderFatalError:  # quota / bad key is not an agent failure: never let it become a 0 score
            raise
        except Exception as exc:  # one broken case must not kill the run; it is recorded as a failure
            res = CaseResult(case_id=case.id, category=case.category, subtype=case.subtype, split=case.split,
                             question=case.question, response=AgentResponse(answer=""),
                             checks=DeterministicChecks(refusal_detected=False, refusal_correct=False,
                                                        vetoes=["runtime error"]),
                             passed=False, decided_by="error", error=f"{type(exc).__name__}: {exc}"[:500])
        if classifier is not None and not res.passed and res.error is None:
            res = classifier(case, res, runtime)
        results.append(res)
        if progress:
            progress(i, len(cases), res)
    return EvalRun(label=label, agent_version=runtime.definition.version, evalset_sha256=evalset_sha,
                   results=results, scorecard=scorecard(results))


def evaluate_set(runtime: AgentRuntime, evalset: EvalSet, **kw) -> EvalRun:  # type: ignore[no-untyped-def]
    return evaluate(runtime, evalset.cases, evalset_sha=evalset.sha256, **kw)
