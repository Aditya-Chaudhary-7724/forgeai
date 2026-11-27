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


def main() -> None:
    app()


if __name__ == "__main__":
    main()
