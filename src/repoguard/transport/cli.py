"""Typer CLI for indexing, reviewing PR diffs, and running golden evals."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from repoguard.agents.pipeline import ReviewOrchestrator
from repoguard.config import Settings
from repoguard.infrastructure.git_diff import GitDiffAdapter
from repoguard.infrastructure.github_adapter import GitHubPrPublisher
from repoguard.infrastructure.mcp_server import RepoToolService
from repoguard.infrastructure.sqlite_store import SqliteRepoStore
from repoguard.transport.api import index_repository

app = typer.Typer(help="repoguard: Agentic Code Reviewer powered by Google ADK + MCP")
console = Console()


@app.command()
def index(
    repo: Annotated[Path, typer.Option(help="Path to git repository")] = Path("./demo_repo"),
) -> None:
    """Index repository Python symbols and call edges into SQLite."""
    cfg = Settings()
    store = SqliteRepoStore(cfg.repoguard_db_path)
    stats = index_repository(repo.resolve(), store)
    console.print(f"[green]Indexed[/green] {stats['files']} files, {stats['symbols']} symbols, {stats['edges']} call edges.")


@app.command()
def review(
    repo: Annotated[Path, typer.Option(help="Path to git repository")] = Path("./demo_repo"),
    base: Annotated[str, typer.Option(help="Base git ref")] = "main",
    head: Annotated[str, typer.Option(help="Head git ref")] = "feat/refund-refactor",
    github_pr: Annotated[str | None, typer.Option(help="Optional owner/repo#number to publish comments")] = None,
) -> None:
    """Run multi-agent code review on base..head diff."""
    cfg = Settings()
    resolved = repo.resolve()
    store = SqliteRepoStore(cfg.repoguard_db_path)
    index_repository(resolved, store)
    diff_adapter = GitDiffAdapter(resolved)
    hunks = diff_adapter.get_diff(base, head)
    tools = RepoToolService(repo_root=resolved, store=store, diff_source=diff_adapter)
    orchestrator = ReviewOrchestrator(settings=cfg, tools=tools)
    result = asyncio.run(
        orchestrator.run_review(
            repo_path=resolved,
            base_ref=base,
            head_ref=head,
            hunks=hunks,
            on_trace=lambda ev: console.print(
                f"[dim]{ev.agent}[/dim] ({ev.event_type}) {ev.payload}"
            ),
        )
    )
    store.save_review(result)

    console.print(f"\n[bold]Run {result.run_id}[/bold] ({result.provider}) | Risk: [yellow]{result.risk_tier}[/yellow]")
    console.print(result.summary)
    console.print(f"Verified: [green]{len(result.accepted)}[/green] | Rejected by Critic: [dim]{len(result.rejected)}[/dim]\n")

    for item in result.accepted:
        console.print(f"  [{item.finding.severity.upper()}] {item.finding.file_path}:{item.finding.line} - {item.finding.title}")
        console.print(f"    {item.finding.claim}")

    if github_pr and cfg.github_token:
        slug, num_str = github_pr.split("#", 1)
        pub = GitHubPrPublisher(cfg.github_token).publish_review(
            repo_slug=slug,
            pr_number=int(num_str),
            result=result,
        )
        console.print(f"[green]Published to GitHub:[/green] {pub.get('html_url')}")


@app.command("eval")
def run_eval(
    gate: Annotated[bool, typer.Option(help="Exit non-zero if eval thresholds fail (for CI)")] = False,
    min_precision: Annotated[float, typer.Option(help="Minimum precision threshold")] = 0.80,
    min_recall: Annotated[float, typer.Option(help="Minimum recall threshold")] = 0.80,
    max_fpr: Annotated[float, typer.Option(help="Maximum false-positive rate threshold")] = 0.15,
) -> None:
    """Run golden evaluation suite and print precision/recall scorecard."""
    import sys

    if str(Path.cwd()) not in sys.path:
        sys.path.insert(0, str(Path.cwd()))
    from evals.run_eval import run_eval_suite

    cfg = Settings()
    store = SqliteRepoStore(cfg.repoguard_db_path)
    report = asyncio.run(run_eval_suite(settings=cfg, store=store))

    table = Table(title=f"repoguard Eval Scorecard ({report.provider})")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Precision", f"{report.precision:.1%}")
    table.add_row("Recall", f"{report.recall:.1%}")
    table.add_row("False-Positive Rate", f"{report.false_positive_rate:.1%}")
    table.add_row("Cross-File Evidence Rate", f"{report.cross_file_evidence_rate:.1%}")
    table.add_row("Avg Latency", f"{report.avg_latency_ms:.0f} ms")
    table.add_row("Avg Cost / PR", f"${report.avg_cost_usd:.4f}")
    console.print(table)

    if gate:
        failures: list[str] = []
        if report.precision < min_precision:
            failures.append(f"precision {report.precision:.1%} < {min_precision:.1%}")
        if report.recall < min_recall:
            failures.append(f"recall {report.recall:.1%} < {min_recall:.1%}")
        if report.false_positive_rate > max_fpr:
            failures.append(f"false_positive_rate {report.false_positive_rate:.1%} > {max_fpr:.1%}")
        if failures:
            console.print(f"[red]Eval gate FAILED:[/red] {', '.join(failures)}")
            raise typer.Exit(code=1)
        console.print("[green]Eval gate PASSED.[/green]")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the FastAPI backend server."""
    uvicorn.run("repoguard.transport.api:app", host=host, port=port, reload=False)
