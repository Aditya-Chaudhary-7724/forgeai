"""ForgeAI command line: build / chat / eval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from forgeai.config import get_settings

app = typer.Typer(add_completion=False, help="ForgeAI: brief + documents -> tested, self-improving RAG agent.")
console = Console()
FAST_PROFILE = {"model": "qwen2.5:3b", "n_evals": 20, "max_iters": 1}


@app.callback()
def _root() -> None:
    """ForgeAI: brief + documents -> tested, self-improving RAG agent."""


def _settings(model: Optional[str], judge_model: Optional[str] = None):  # type: ignore[no-untyped-def]
    return get_settings().with_overrides(model=model, judge_model=judge_model)


def _resolve_agent_path(agent: Path) -> Path:
    return agent / "agent_definition.yaml" if agent.is_dir() else agent


@app.command()
def chat(
    agent: Path = typer.Option(..., "--agent", "-a", help="agent_definition.yaml or its run folder"),
    model: Optional[str] = typer.Option(None, help="override the model in the definition"),
    question: Optional[str] = typer.Option(None, "--question", "-q", help="ask one question and exit"),
    show_trace: bool = typer.Option(False, "--trace", help="print retrieval trace"),
) -> None:
    """Chat with ANY generated agent definition."""
    from forgeai.runner import AgentRuntime

    path = _resolve_agent_path(agent)
    if not path.exists():
        raise typer.BadParameter(f"{path} not found")
    settings = _settings(model)
    rt = AgentRuntime.from_path(path, settings=settings)
    if model:
        rt.llm = rt.llm.with_model(model)
    d = rt.definition
    console.print(Panel(f"[bold]{d.name}[/] v{d.version}  tools={d.tools or 'none'}  model={rt.llm.model}\n"
                        f"{d.description}", title="ForgeAI agent"))

    def ask(q: str) -> None:
        r = rt.answer(q)
        style = "yellow" if r.refused else "green"
        console.print(Panel(r.answer, title="refused" if r.refused else "answer", border_style=style))
        if r.citations:
            console.print("[dim]citations:[/] " + ", ".join(c.chunk_id for c in r.citations))
        for tc in r.tool_calls:
            console.print(f"[dim]tool[/] {tc.tool}({json.dumps(tc.args)}) -> "
                          f"{tc.error or json.dumps(tc.result, default=str)[:300]}")
        if show_trace and r.trace:
            t = Table("chunk", "dense", "dense_rank", "bm25_rank", "rrf")
            for h in r.trace.retrieved:
                t.add_row(h.chunk_id, f"{h.dense_score:.3f}", str(h.dense_rank), str(h.bm25_rank), f"{h.fused_score:.4f}")
            console.print(t)

    if question:
        ask(question)
        return
    console.print("[dim]Type a question (empty line or 'exit' to quit).[/]")
    while True:
        try:
            q = console.input("[bold cyan]you> [/]").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        ask(q)


@app.command()
def build(
    brief: Path = typer.Option(..., "--brief", "-b", exists=True, dir_okay=False, help="brief text file"),
    docs: Path = typer.Option(..., "--docs", "-d", exists=True, file_okay=False, help="folder of PDF/TXT/MD/CSV"),
    unattended: bool = typer.Option(False, "--unattended", help="auto-answer clarifying questions with defaults"),
    model: Optional[str] = typer.Option(None, "--model", help="generator/agent model (default FORGEAI_MODEL)"),
    judge_model: Optional[str] = typer.Option(None, "--judge-model", help="judge model (default FORGEAI_JUDGE_MODEL)"),
    max_iters: int = typer.Option(3, "--max-iters", min=0, max=10),
    n_evals: int = typer.Option(38, "--n-evals", min=20, max=80),
    patience: int = typer.Option(1, "--patience", min=1, help="stop after N iterations without train gain"),
    min_gain: float = typer.Option(0.0, "--min-gain", help="an iteration must beat this train gain to be kept"),
    token_budget: Optional[int] = typer.Option(None, "--token-budget", help="stop optimising beyond N tokens"),
    time_budget: Optional[float] = typer.Option(None, "--time-budget", help="stop optimising after N seconds"),
    run_id: Optional[str] = typer.Option(None, "--run-id"),
    tournament: bool = typer.Option(False, "--tournament", help="stretch: pick the best of 3 candidate prompts"),
    fast: bool = typer.Option(False, "--fast", help="live-demo profile: qwen2.5:3b (agent+judge), 20 evals, 1 "
                                                    "iteration; explicit --model/--n-evals/--max-iters still win"),
    review: bool = typer.Option(True, "--review/--no-review",
                                help="human checkpoint: approve/edit requirements.json (skipped when --unattended)"),
) -> None:
    """Build, evaluate and optimise an agent from a brief + documents -> runs/<run_id>/."""
    from forgeai.pipeline import BuildConfig, BuildHooks, run_build
    from forgeai.schemas import ClarifyingQuestion

    if fast:  # explicit flags override the profile
        model = model or FAST_PROFILE["model"]
        judge_model = judge_model or FAST_PROFILE["model"]
        if n_evals == 38:
            n_evals = FAST_PROFILE["n_evals"]
        if max_iters == 3:
            max_iters = FAST_PROFILE["max_iters"]
        console.print(f"[bold]fast profile[/]: model={model} judge={judge_model} n_evals={n_evals} max_iters={max_iters}")
    settings = _settings(model, judge_model)

    def ask(q: ClarifyingQuestion) -> str:
        console.print(Panel(f"{q.question}\n[dim]why: {q.rationale} · information value {q.information_value}/5[/]",
                            title="clarifying question", border_style="cyan"))
        return console.input(f"[bold]answer[/] [dim](enter = '{q.default_answer}')[/]: ")

    def review_fn(req):  # type: ignore[no-untyped-def]
        from rich.syntax import Syntax

        from forgeai.intake.checkpoint import review_requirements

        return review_requirements(
            req, confirm=lambda p: console.input(f"[bold]{p}[/] "),
            edit=lambda text: typer.edit(text, extension=".json"),
            show=lambda text: console.print(Syntax(text, "json", word_wrap=True) if text.lstrip().startswith("{")
                                            else f"[red]{text}[/]"))

    hooks = BuildHooks(stage=lambda st: console.rule(f"[bold]{st}"), log=lambda m: console.print(f"[dim]{m}[/]"))
    cfg = BuildConfig(brief=brief.read_text(encoding="utf-8"), docs_dir=docs, unattended=unattended, asker=ask,
                      max_iters=max_iters, n_evals=n_evals, patience=patience, min_gain=min_gain,
                      run_id=run_id, settings=settings, token_budget=token_budget, time_budget_s=time_budget,
                      review=review_fn if review else None, tournament=tournament)
    res = run_build(cfg, hooks)
    t = Table("", "overall", "train", "test", *sorted(res.final["by_category"]), title=f"run {res.run_id}")
    for label, sc in (("baseline", res.baseline), ("final", res.final)):
        t.add_row(label, f"{sc['overall']:.1%}", f"{sc['by_split'].get('train', 0):.1%}",
                  f"{sc['by_split'].get('test', 0):.1%}", *[f"{sc['by_category'][c]:.1%}" for c in sorted(sc['by_category'])])
    console.print(t)
    console.print(f"tools: {res.tools or 'none'} · flagged gaps: {res.flagged_gaps or 'none'}")
    console.print(f"artifacts: [bold]{res.run_dir}[/] (see report.md)")


@app.command("eval")
def eval_cmd(
    agent: Path = typer.Option(..., "--agent", "-a", help="agent_definition.yaml or its run folder"),
    evalset: Path = typer.Option(..., "--evalset", "-e", exists=True, dir_okay=False),
    model: Optional[str] = typer.Option(None, "--model"),
    judge_model: Optional[str] = typer.Option(None, "--judge-model"),
    split: Optional[str] = typer.Option(None, "--split", help="train | test (default: all)"),
    out: Optional[Path] = typer.Option(None, "--out", help="write the EvalRun JSON here"),
    min_score: Optional[float] = typer.Option(None, "--fail-under", help="exit 1 if overall < this (CI gate)"),
) -> None:
    """Regression mode: run a frozen eval set against an agent definition."""
    from forgeai.evals.generator import verify_hash
    from forgeai.evals.harness import evaluate
    from forgeai.llm import build_client
    from forgeai.optimizer.loop import make_classifier
    from forgeai.runner import AgentRuntime
    from forgeai.schemas import EvalSet

    settings = _settings(model, judge_model)
    es = EvalSet.model_validate_json(evalset.read_text(encoding="utf-8"))
    if not verify_hash(es):
        console.print("[red]eval set hash mismatch: the frozen eval set was modified[/]")
        raise typer.Exit(2)
    rt = AgentRuntime.from_path(_resolve_agent_path(agent), settings=settings)
    if model:
        rt.llm = rt.llm.with_model(model)
    judge = build_client(settings, model=settings.judge_model, usage=rt.llm.usage)
    cases = [c for c in es.cases if split is None or c.split == split]
    run = evaluate(rt, cases, judge_llm=judge, label="regression", evalset_sha=es.sha256,
                   classifier=make_classifier(rt.llm),
                   progress=lambda i, n, r: console.print(
                       f"[{'green' if r.passed else 'red'}]{'PASS' if r.passed else 'FAIL'}[/] {i}/{n} {r.case_id} "
                       f"[dim]{r.failure_class or ''} {r.question[:70]}[/]"))
    sc = run.scorecard
    console.print(Panel(f"overall {sc.overall:.1%} ({sc.passed}/{sc.n}) · by split {sc.by_split} · "
                        f"by category {sc.by_category}", title=f"regression: {rt.definition.name} v{rt.definition.version}"))
    if out:
        out.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    if min_score is not None and sc.overall < min_score:
        raise typer.Exit(1)


@app.command()
def report(run: Path = typer.Option(..., "--run", "-r", exists=True, file_okay=False, help="runs/<run_id>")) -> None:
    """Re-render report.md from a run's artifacts (deterministic, no LLM calls)."""
    from forgeai.report.report import render_from_run

    (run / "report.md").write_text(render_from_run(run), encoding="utf-8")
    console.print(f"wrote {run / 'report.md'}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
