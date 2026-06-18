"""Interactive REPL for the read-only SQL analyst agent.

  uv run python chat.py                  # interactive chat (remembers context)
  uv run python chat.py "your question"  # one-shot

As the agent runs, its tool calls and tool results are streamed to the terminal
so you can *watch it think*; the full structured trace also lands in Langfuse.
"""
from __future__ import annotations

import sys
import uuid

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from analyst.agent import build_agent
from analyst.config import settings
from analyst.observability import flush, langfuse_enabled, make_handler

console = Console()
LANGFUSE_URL = "http://localhost:3060"


def _msg_text(m) -> str:
    """Extract plain text from a message whose content may be a string or blocks."""
    c = getattr(m, "content", "")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        out = []
        for b in c:
            out.append(b.get("text", "") if isinstance(b, dict) else str(b))
        return "".join(out)
    return str(c)


def _preview(text: str, n: int = 220) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n] + "…"


def run_once(agent, handler, thread_id: str, question: str) -> None:
    config = {
        "configurable": {"thread_id": thread_id},
        "callbacks": [handler] if handler else [],
    }
    final = ""
    console.print()
    for update in agent.stream(
        {"messages": [{"role": "user", "content": question}]},
        config=config,
        stream_mode="updates",
    ):
        for _node, payload in update.items():
            msgs = payload.get("messages", []) if isinstance(payload, dict) else []
            for m in msgs:
                mtype = getattr(m, "type", "")
                if mtype == "ai":
                    for tc in getattr(m, "tool_calls", None) or []:
                        args = tc.get("args", {}) or {}
                        shown = args.get("query") or args.get("table") or ""
                        console.print(
                            f"[dim]→ tool[/dim] [cyan]{tc.get('name')}[/cyan]"
                            f"([yellow]{_preview(shown, 140)}[/yellow])"
                        )
                    text = _msg_text(m).strip()
                    if text:
                        final = text
                elif mtype == "tool":
                    console.print(
                        f"[dim]  ↳ {getattr(m, 'name', 'tool')} →[/dim] {_preview(_msg_text(m))}"
                    )
    console.print()
    console.print(Panel(Markdown(final or "(no answer)"), title="analyst", border_style="green"))


def main() -> None:
    one_shot = " ".join(sys.argv[1:]).strip()
    agent = build_agent()
    handler = make_handler()
    thread_id = str(uuid.uuid4())

    obs = f"[green]Langfuse[/green] → {LANGFUSE_URL}" if langfuse_enabled() else "[yellow]off[/yellow]"
    console.print(
        Panel.fit(
            "[bold]read-only SQL analyst[/bold] (Chinook sample DB)\n"
            f"model: [cyan]{settings.openai_model}[/cyan]    "
            f"db: [cyan]{settings.db_path}[/cyan]\n"
            f"observability: {obs}",
            border_style="blue",
        )
    )

    try:
        if one_shot:
            run_once(agent, handler, thread_id, one_shot)
            return
        console.print("[dim]Ask a question about the data. 'exit' or Ctrl-D to quit.[/dim]")
        while True:
            try:
                q = console.input("\n[bold blue]you ›[/bold blue] ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if q.lower() in {"exit", "quit", ":q"}:
                break
            if not q:
                continue
            try:
                run_once(agent, handler, thread_id, q)
            except Exception as e:  # keep the REPL alive on a bad run
                console.print(f"[red]Run failed:[/red] {e}")
    finally:
        flush()
        if langfuse_enabled():
            console.print(f"\n[dim]Traces flushed → {LANGFUSE_URL} (project: langchain-experiments)[/dim]")


if __name__ == "__main__":
    main()
