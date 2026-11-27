"""Honest, deterministic report.md built only from the run's artifacts (no LLM)."""

from __future__ import annotations

from collections import Counter

from forgeai.llm.usage import UsageReport
from forgeai.schemas import (AgentDefinition, CalibrationReport, CorpusProfile, EvalRun, EvalSet, GroundabilityReport,
                             IterationLog, Requirements, ToolSelection)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n (well-behaved at small n and at 0% / 100%)."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def _ci(rate: float | None, n: int) -> str:
    """'82.6% [63–93] (n=23)' - every score in the report carries its 95% interval."""
    if rate is None or n == 0:
        return "n/a"
    k = round(rate * n)
    lo, hi = wilson(k, n)
    return f"{rate * 100:.1f}% [{lo * 100:.0f}–{hi * 100:.0f}] (n={n})"


def _md_escape(s: str, n: int = 160) -> str:
    s = " ".join(str(s).split()).replace("|", "\\|")
    return s if len(s) <= n else s[: n - 1] + "…"


def build_report(*, run_id: str, brief: str, model: str, judge_model: str, profile: CorpusProfile,
                 requirements: Requirements, groundability: GroundabilityReport, tools: ToolSelection,
                 initial: AgentDefinition, final: AgentDefinition, evalset: EvalSet, baseline: EvalRun,
                 final_run: EvalRun, iterations: IterationLog, calibration: CalibrationReport | None,
                 usage: UsageReport, wall_time_s: float, intake_log: list[str], tournament=None,  # type: ignore[no-untyped-def]
                 review_log: list[str] | None = None, budget: dict | None = None,
                 leakage: dict | None = None) -> str:
    L: list[str] = []
    add = L.append
    b, f = baseline.scorecard, final_run.scorecard
    n_test = sum(1 for c in evalset.cases if c.split == "test")
    n_train = len(evalset.cases) - n_test

    add(f"# ForgeAI build report: `{run_id}`\n")
    add(f"- **Agent:** {final.name} (`{final.id}`), definition v{final.version}")
    add(f"- **Model:** `{model}` (generator and agent); **judge:** `{judge_model}`")
    add(f"- **Eval set:** {len(evalset.cases)} cases ({n_train} train / {n_test} held-out test), "
        f"sha256 `{evalset.sha256[:16]}…`, frozen {evalset.frozen_at}")
    add(f"- **Wall time:** {wall_time_s / 60:.1f} min; **LLM calls:** {usage.total.calls} "
        f"({usage.total.cached_calls} served from the disk cache); **tokens:** "
        f"{usage.total.prompt_tokens + usage.total.completion_tokens:,}")
    if usage.total.cached_calls:
        add(f"- **Note:** {usage.total.cached_calls} of {usage.total.calls} LLM calls were cache hits from an earlier "
            f"identical run. Their original latency ({usage.total.cached_latency_s / 60:.1f} min) is listed separately "
            "below, so the wall time understates a cold run.")
    add("")
    add("## Brief\n")
    add("> " + "\n> ".join(brief.strip().splitlines()) + "\n")

    # ------------------------------------------------------------ headline
    add("## Headline scores\n")
    n_cat = Counter(c.category for c in evalset.cases)
    add("Each cell is the pass rate with a **95% Wilson confidence interval** and the number of cases.\n")
    add("| | overall | train | held-out test | answerable | out_of_scope | edge |")
    add("|---|---|---|---|---|---|---|")
    for label, sc in (("baseline (v1)", b), (f"final (v{final.version})", f)):
        add(f"| {label} | {_ci(sc.overall, sc.n)} | {_ci(sc.by_split.get('train'), n_train)} | "
            f"{_ci(sc.by_split.get('test'), n_test)} | {_ci(sc.by_category.get('answerable'), n_cat['answerable'])} | "
            f"{_ci(sc.by_category.get('out_of_scope'), n_cat['out_of_scope'])} | "
            f"{_ci(sc.by_category.get('edge'), n_cat['edge'])} |")
    add("")
    lo, hi = wilson(round(f.overall * f.n), f.n)
    add(f"Noise: with n={f.n} the overall score could plausibly lie anywhere from {lo:.0%} to {hi:.0%}. Differences "
        "smaller than the interval width (for example between baseline and final, or between train and held-out) "
        "are not evidence of a real change.\n")
    honesty: list[str] = []
    tr, te = f.by_split.get("train", 0), f.by_split.get("test", 0)
    if n_test:
        honesty.append(f"The held-out split has only {n_test} cases, so one case moves its score by "
                       f"{100 / n_test:.1f} points. Small differences are noise.")
    if te < tr:
        honesty.append(f"The held-out test score ({_pct(te)}) is **lower** than train ({_pct(tr)}). Some of the "
                       "train gains may not generalise.")
    if f.overall >= 0.999:
        honesty.append("The final score is 100%. Treat this with suspicion: the eval set may be too easy for this "
                       "corpus. Inspect the cases in `evalset.json`.")
    if f.overall < b.overall:
        honesty.append("The final overall score is below the baseline. Decisions use train only, so held-out "
                       "noise can make this happen.")
    if f.judge_disagreements:
        honesty.append(f"In {f.judge_disagreements} case(s) the LLM judge and the deterministic fact check "
                       "disagreed. See `eval_results_final.json`.")
    if honesty:
        add("**Read before quoting these numbers:**\n")
        L.extend(f"- {h}" for h in honesty)
        add("")

    # ------------------------------------------------------------ definition
    add("## Final agent definition\n")
    r = final.retrieval
    add(f"- **Tools:** {', '.join(final.tools) or 'none'}")
    add(f"- **Retrieval:** chunk_size={r.chunk_size} words, overlap={r.chunk_overlap}, rows/chunk="
        f"{r.table_rows_per_chunk}, top_k={r.top_k}, weights dense={r.hybrid_weights.dense}/bm25="
        f"{r.hybrid_weights.bm25}, min_score={r.min_score}, query_rewrite={r.query_rewrite}")
    oc = final.output_contract
    add(f"- **Output contract:** format={oc.format}, must_cite_sources={oc.must_cite_sources}, "
        f"max_length={oc.max_length} words")
    add(f"- **Runtime policies:** tool pre-router={final.tool_policy.pre_route_lookup}, "
        f"strip_ungrounded={oc.strip_ungrounded}, few-shot examples={len(final.few_shot)}")
    add(f"- **Refusal topics:** {', '.join(final.refusal_policy.refuse_topics) or 'none'}; "
        f"{len(final.refusal_policy.examples)} refusal example(s)")
    add("\n<details><summary>System prompt</summary>\n\n```text\n" + final.system_prompt + "\n```\n</details>\n")

    add("### Tool selection (the LLM proposes, a deterministic filter decides)\n")
    add("| tool | proposed by LLM | attached | reason |")
    add("|---|---|---|---|")
    for d in tools.decisions:
        add(f"| {d.tool} | {'yes' if d.proposed_by_llm else 'no'} | {'**yes**' if d.accepted else 'no'} | "
            f"{_md_escape(d.reason)} |")
    add("")

    # ------------------------------------------------------------ intake
    add("## Intake\n")
    add(f"Corpus: {len(profile.docs)} file(s), {profile.total_words:,} words, kind={profile.kind}.\n")
    add("| file | type | size | headings / columns | summary |")
    add("|---|---|---|---|---|")
    for d in profile.docs:
        hc = ", ".join(d.columns) if d.columns else "; ".join(d.headings[:6])
        size = f"{d.n_rows} rows" if d.doc_type == "csv" else f"{d.n_words} words"
        add(f"| {d.file} | {d.doc_type} | {size} | {_md_escape(hc, 90)} | {_md_escape(d.summary, 120)} |")
    add("\n**Clarifying questions** (ranked by information value):\n")
    for c in requirements.clarifications:
        add(f"- ({c.information_value}) {c.question}  \n  → *{c.answer}* `[{c.source}]`")
    skipped = [x for x in intake_log if x.startswith("skipped")]
    if skipped:
        add(f"\n{len(skipped)} candidate question(s) were skipped (answered by the brief, duplicate or low value).")
    add("\n**Assumptions logged:**\n")
    L.extend(f"- {_md_escape(a, 300)}" for a in requirements.assumptions)
    add("")

    # ------------------------------------------------------------ groundability
    add("## Groundability guard\n")
    add(f"Thresholds: similarity below {groundability.thresholds['low']} means UNSUPPORTED (veto); "
        f"SUPPORTED needs at least {groundability.thresholds['high']}.\n")
    add("| topic | verdict | max sim | decided by | reason |")
    add("|---|---|---|---|---|")
    for it in groundability.items:
        v = f"**{it.verdict}**" if it.verdict != "SUPPORTED" else it.verdict
        add(f"| {_md_escape(it.topic, 60)} | {v} | {it.max_similarity:.2f} | {it.decided_by} | {_md_escape(it.reason, 120)} |")
    if requirements.flagged_gaps:
        add("\n**Flagged gaps.** These were requested in the brief but are not supported by the documents. They "
            "were converted to explicit refusal topics:\n")
        L.extend(f"- **{g.topic}**: {g.reason}" for g in requirements.flagged_gaps)
    else:
        add("\nNo topic was flagged as unsupported.")
    add("")

    if review_log:
        add("**Human checkpoint:** " + "; ".join(review_log) + "\n")

    # ------------------------------------------------------------ evals
    add("## Eval set\n")
    mix = Counter((c.category, c.subtype) for c in evalset.cases)
    add("| category | subtype | count |")
    add("|---|---|---|")
    for (cat, sub), n in sorted(mix.items()):
        add(f"| {cat} | {sub} | {n} |")
    reasons = Counter(d.reason.split(":")[0][:60] for d in evalset.dropped)
    add(f"\n{len(evalset.dropped)} candidate(s) were dropped or trimmed during generation and validation: "
        + "; ".join(f"{k} ({v})" for k, v in reasons.most_common(6)) + ".\n")

    # ------------------------------------------------------------ tournament
    if tournament is not None:
        add("## Prompt tournament (train split)\n")
        add("The candidates differ only in the persona paragraph. Scope, rules, retrieval and tools are identical. "
            "Ties are broken by the pairwise judge, which runs both orders and needs them to agree.\n")
        add("| candidate | train pass rate | by category | persona (excerpt) |")
        add("|---|---|---|---|")
        for e in tournament.entries:
            mark = " **(winner)**" if e.name == tournament.winner else ""
            add(f"| {e.name}{mark} | {_pct(e.train_score)} | "
                f"{', '.join(f'{k} {_pct(v)}' for k, v in e.by_category.items())} | {_md_escape(e.persona, 120)} |")
        if tournament.tie_break:
            add(f"\n{tournament.tie_break}")
        add("")

    # ------------------------------------------------------------ iterations
    add("## Critic-optimizer iterations\n")
    add(f"Stop reason: **{iterations.stop_reason}**. Keep/revert decisions use **train only**. Held-out "
        "failures are never shown to the critic.\n")
    if budget:
        add("Budget: " + ", ".join(f"{k}={v}" for k, v in budget.items() if v is not None) + "\n")
    add("Each iteration proposes up to 2 patches for different failure classes. Each is scored on the train split, "
        "and the better one is kept only if it beats the current train score. Held-out scores are computed only "
        "for kept patches.\n")
    add("| iter | failure counts (train) | candidate patch | train before→after | targeted answers changed | fixed / broke | why (evidence) | kept |")
    add("|---|---|---|---|---|---|---|---|")
    for it in iterations.iterations:
        counts = ", ".join(f"{k}:{v}" for k, v in it.failure_counts.items())
        if not it.candidates:
            add(f"| {it.iteration} | {counts} | - | - | - | - | {_md_escape(it.rationale, 100)} | no |")
        for c in it.candidates:
            add(f"| {it.iteration} | {counts} | {c.patch.target} → `{c.patch.kind}`: {_md_escape(c.patch.description, 90)} | "
                f"{_ci(it.score_before.train, n_train)} → {_ci(c.train_score, n_train)} | "
                f"{c.targeted_answers_changed}/{len(c.targeted_case_ids)} | {len(c.fixed_case_ids)} / {len(c.broke_case_ids)} | "
                f"{_md_escape(c.explanation, 140)} | {'**yes**' if c.chosen and it.kept else 'no'} |")
    if not iterations.iterations:
        add("| - | - | - | - | - | - | - | - |")
    kept_its = [it for it in iterations.iterations if it.kept]
    if kept_its:
        for it in kept_its:
            add(f"\nIteration {it.iteration} kept: held-out {_ci(it.score_before.test, n_test)} → "
                f"{_ci(it.score_after.test if it.score_after else None, n_test)}.")
    else:
        add("\n**No patch was kept.** The evidence column shows, for each patch, whether the agent's answers "
            "changed at all, what it fixed and what it broke.")
    add("\nFull diffs and rationales are in `iteration_log.json`.\n")

    # ------------------------------------------------------------ failures
    add("## Remaining failures (final definition)\n")
    fails = [x for x in final_run.results if not x.passed]
    if not fails:
        add("None.\n")
    else:
        by_cls = Counter(x.failure_class or "UNCLASSIFIED" for x in fails)
        add("Root causes: " + ", ".join(f"{k} ×{v}" for k, v in by_cls.most_common()) + "\n")
        add("| case | split | category | root cause | reason | question | answer (excerpt) |")
        add("|---|---|---|---|---|---|---|")
        for x in fails:
            add(f"| {x.case_id} | {x.split} | {x.category}/{x.subtype} | {x.failure_class or '-'} | "
                f"{_md_escape(x.failure_reason or '; '.join(x.checks.vetoes), 90)} | {_md_escape(x.question, 80)} | "
                f"{_md_escape(x.response.answer, 90)} |")
    add("")

    # ------------------------------------------------------------ calibration
    add("## Judge calibration\n")
    if calibration is None or not calibration.probes:
        add("Not run (no answerable cases with evidence).\n")
    else:
        n_cases = len({p.case_id for p in calibration.probes})
        add(f"Synthetic probes were built on {n_cases} answerable case(s). Each probe is a known-good answer, a "
            "hallucinated-fact answer or a wrong refusal.\n")
        add("| probe | expected | full judge catch/pass rate | LLM-only catch rate |")
        add("|---|---|---|---|")
        add(f"| hallucinated fact | FAIL | {_pct(calibration.catch_rate.get('hallucinated_fact'))} caught | "
            f"{_pct(calibration.llm_only_catch_rate.get('hallucinated_fact'))} |")
        add(f"| wrong refusal | FAIL | {_pct(calibration.catch_rate.get('wrong_refusal'))} caught | n/a (deterministic) |")
        add(f"| known good | PASS | {_pct(calibration.known_good_pass_rate)} passed | - |")
        add("\nThe gap between the full judge and the LLM-only rate shows what the deterministic vetoes add.\n")

    # ------------------------------------------------------------ leakage
    if leakage is not None:
        add("## Prompt-example leakage check\n")
        add(f"The final definition has {leakage.get('n_examples', 0)} prompt example(s) (refusal examples and "
            f"few-shot). They were compared with all {leakage.get('n_cases', 0)} eval questions (train and "
            f"held-out). The maximum cosine is {leakage.get('max_cosine', 0)} and the threshold is "
            f"{leakage.get('threshold')}. Result: **{'PASS' if leakage.get('ok') else 'FAIL'}** "
            f"({len(leakage.get('leaks', []))} leak(s)).\n")

    # ------------------------------------------------------------ spend
    add("## Token and latency spend\n")
    add("| stage | calls | cached | json retries | prompt tok | completion tok | live LLM latency (s) | cached calls' original latency (s) |")
    add("|---|---|---|---|---|---|---|---|")
    for name, s in usage.stages.items():
        add(f"| {name} | {s.calls} | {s.cached_calls} | {s.json_retries} | {s.prompt_tokens:,} | "
            f"{s.completion_tokens:,} | {s.latency_s:.1f} | {s.cached_latency_s:.1f} |")
    t = usage.total
    add(f"| **total** | {t.calls} | {t.cached_calls} | {t.json_retries} | {t.prompt_tokens:,} | "
        f"{t.completion_tokens:,} | {t.latency_s:.1f} | {t.cached_latency_s:.1f} |\n")

    # ------------------------------------------------------------ limitations
    add("## Limitations\n")
    L.extend(f"- {x}" for x in [
        f"The eval set is generated by the same model family that is being evaluated (`{model}`). Key facts are "
        "validated against the source text, but question difficulty and realism are only as good as the generator.",
        "Fact coverage is lexical/fuzzy, so a correct paraphrase of a non-numeric fact can be scored as missing. The "
        "LLM judge mitigates this, and `judge_disagreements` counts the conflicts.",
        "Groundedness uses sentence-to-chunk similarity plus a strict number check. It cannot detect wrong "
        "reasoning over correct facts.",
        "Out-of-scope 'adjacent' questions are filtered by embedding distance to the corpus, so some borderline "
        "questions are excluded by design.",
        f"Small samples: {len(evalset.cases)} cases in total. Treat per-category rates as indicative only.",
        "Scores are for one run with temperature 0 and a fixed seed. Ollama is not bit-exact across hardware.",
    ])
    add("")
    return "\n".join(L)


def render_from_run(run_dir) -> str:  # type: ignore[no-untyped-def]
    """Rebuild report.md purely from a run folder's artifacts (no LLM, no re-run)."""
    import json
    from pathlib import Path

    from forgeai.runner.agent import load_definition
    from forgeai.schemas import ToolDecision

    d = Path(run_dir)

    def j(name: str):  # type: ignore[no-untyped-def]
        return json.loads((d / name).read_text(encoding="utf-8"))

    summary = j("build_summary.json")
    sel = j("tool_selection.json")
    cal = d / "judge_calibration.json"
    return build_report(
        run_id=summary["run_id"], brief=(d / "brief.txt").read_text(encoding="utf-8"), model=summary["model"],
        judge_model=summary["judge_model"], profile=CorpusProfile.model_validate(j("doc_profile.json")),
        requirements=Requirements.model_validate(j("requirements.json")),
        groundability=GroundabilityReport.model_validate(j("groundability.json")),
        tools=ToolSelection(llm_proposed=sel["llm_proposed"], decisions=[ToolDecision(**x) for x in sel["decisions"]]),
        initial=load_definition(d / "agent_definition.v1.yaml"), final=load_definition(d / "agent_definition.yaml"),
        evalset=EvalSet.model_validate(j("evalset.json")), baseline=EvalRun.model_validate(j("eval_results_baseline.json")),
        final_run=EvalRun.model_validate(j("eval_results_final.json")),
        iterations=IterationLog.model_validate(j("iteration_log.json")),
        calibration=CalibrationReport.model_validate(j("judge_calibration.json")) if cal.exists() else None,
        usage=UsageReport.model_validate(j("usage.json")), wall_time_s=float(summary["wall_time_s"]),
        intake_log=j("intake_transcript.json").get("selection_log", []),
        tournament=_load_tournament(d), budget=summary.get("budget"),
        leakage=j("leakage_check.json") if (d / "leakage_check.json").exists() else None, review_log=(j("requirements_review.json")["log"]
                                                    if (d / "requirements_review.json").exists() else None))


def _load_tournament(d):  # type: ignore[no-untyped-def]
    from forgeai.optimizer.tournament import TournamentReport

    p = d / "tournament.json"
    return TournamentReport.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None
