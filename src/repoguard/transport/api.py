"""FastAPI transport layer with SSE live trace streaming, review endpoints, and evals."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from repoguard.agents.pipeline import ReviewOrchestrator
from repoguard.config import Settings
from repoguard.domain.exceptions import RepoguardError
from repoguard.domain.models import FeedbackRecord, TraceEvent
from repoguard.infrastructure.ast_indexer import extract_python_file, iter_python_files
from repoguard.infrastructure.git_diff import GitDiffAdapter
from repoguard.infrastructure.github_adapter import GitHubPrPublisher
from repoguard.infrastructure.mcp_server import RepoToolService
from repoguard.infrastructure.sqlite_store import SqliteRepoStore


class IndexRequest(BaseModel):
    repo_path: str | None = None


class ReviewRequest(BaseModel):
    repo_path: str | None = None
    base_ref: str = "main"
    head_ref: str = "feat/refund-refactor"


class PublishGitHubRequest(BaseModel):
    repo_slug: str = Field(..., min_length=3)
    pr_number: int = Field(..., ge=1)


def index_repository(repo_path: Path, store: SqliteRepoStore) -> dict[str, int]:
    """Index all Python files in repo_path into SQLite AST graph + FTS5."""
    store.reset_index()
    files = iter_python_files(repo_path)
    total_symbols = 0
    total_edges = 0
    for abs_path in files:
        rel_path = abs_path.relative_to(repo_path).as_posix()
        source = abs_path.read_text(encoding="utf-8", errors="replace")
        symbols, edges = extract_python_file(rel_path, source)
        store.upsert_file_index(rel_path, source, symbols, edges)
        total_symbols += len(symbols)
        total_edges += len(edges)
    return {"files": len(files), "symbols": total_symbols, "edges": total_edges}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build configured FastAPI application."""
    cfg = settings or Settings()
    app = FastAPI(title="repoguard", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    store = SqliteRepoStore(cfg.repoguard_db_path)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "provider": cfg.resolve_provider()}

    @app.post("/api/index")
    def api_index(req: IndexRequest) -> dict[str, Any]:
        repo = Path(req.repo_path or cfg.default_repo_path).resolve()
        try:
            stats = index_repository(repo, store)
        except RepoguardError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error_code": exc.error_code, "message": str(exc)},
            ) from exc
        return {"repo_path": str(repo), **stats}

    @app.post("/api/reviews/stream")
    async def api_review_stream(req: ReviewRequest) -> StreamingResponse:
        repo = Path(req.repo_path or cfg.default_repo_path).resolve()
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def _on_trace(event: TraceEvent) -> None:
            await queue.put(f"event: trace\ndata: {event.model_dump_json()}\n\n")

        async def _runner() -> None:
            try:
                index_repository(repo, store)
                diff_adapter = GitDiffAdapter(repo)
                hunks = diff_adapter.get_diff(req.base_ref, req.head_ref)
                tools = RepoToolService(repo_root=repo, store=store, diff_source=diff_adapter)
                orchestrator = ReviewOrchestrator(settings=cfg, tools=tools)
                result = await orchestrator.run_review(
                    repo_path=repo,
                    base_ref=req.base_ref,
                    head_ref=req.head_ref,
                    hunks=hunks,
                    on_trace=_on_trace,
                )
                store.save_review(result)
                await queue.put(f"event: complete\ndata: {result.model_dump_json()}\n\n")
            except RepoguardError as exc:
                err = json.dumps({"error_code": exc.error_code, "message": str(exc)})
                await queue.put(f"event: error\ndata: {err}\n\n")
            except Exception as exc:  # noqa: BLE001 - surface unexpected runner errors to SSE client
                err = json.dumps({"error_code": "INTERNAL_ERROR", "message": str(exc)})
                await queue.put(f"event: error\ndata: {err}\n\n")
            finally:
                await queue.put(None)

        async def _event_stream() -> AsyncGenerator[str, None]:
            task = asyncio.create_task(_runner())
            try:
                while True:
                    chunk = await queue.get()
                    if chunk is None:
                        break
                    yield chunk
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(_event_stream(), media_type="text/event-stream")

    @app.get("/api/reviews")
    def api_list_reviews() -> list[dict[str, object]]:
        return store.list_recent_reviews()

    @app.get("/api/metrics")
    def api_metrics() -> dict[str, Any]:
        runs = store.list_recent_reviews(limit=100)
        if not runs:
            return {
                "total_runs": 0,
                "total_accepted": 0,
                "total_rejected": 0,
                "suppression_rate": 0.0,
                "avg_latency_ms": 0.0,
                "p95_latency_ms": 0.0,
                "total_cost_usd": 0.0,
                "runs": [],
            }
        latencies = sorted(float(r.get("total_latency_ms", 0.0)) for r in runs)
        p95_idx = min(len(latencies) - 1, round(0.95 * (len(latencies) - 1)))
        total_accepted = sum(int(r.get("accepted_count", 0)) for r in runs)
        total_rejected = sum(int(r.get("rejected_count", 0)) for r in runs)
        total_candidates = total_accepted + total_rejected
        return {
            "total_runs": len(runs),
            "total_accepted": total_accepted,
            "total_rejected": total_rejected,
            "suppression_rate": round((total_rejected / total_candidates) if total_candidates else 0.0, 4),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2),
            "p95_latency_ms": round(latencies[p95_idx], 2),
            "total_cost_usd": round(sum(float(r.get("estimated_cost_usd", 0.0)) for r in runs), 6),
            "runs": runs[:20],
        }

    @app.get("/api/reviews/{run_id}")
    def api_get_review(run_id: str) -> dict[str, Any]:
        result = store.get_review(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Review run not found")
        return result.model_dump()

    @app.post("/api/reviews/{run_id}/publish-github")
    def api_publish_github(run_id: str, req: PublishGitHubRequest) -> dict[str, object]:
        result = store.get_review(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Review run not found")
        if not cfg.github_token:
            raise HTTPException(status_code=400, detail="GITHUB_TOKEN is not configured")
        try:
            publisher = GitHubPrPublisher(cfg.github_token)
            return publisher.publish_review(
                repo_slug=req.repo_slug,
                pr_number=req.pr_number,
                result=result,
            )
        except RepoguardError as exc:
            raise HTTPException(
                status_code=502,
                detail={"error_code": exc.error_code, "message": str(exc)},
            ) from exc

    @app.post("/api/feedback")
    def api_feedback(record: FeedbackRecord) -> dict[str, str]:
        store.save_feedback(record)
        return {"status": "saved"}

    @app.get("/api/evals/latest")
    def api_latest_eval() -> dict[str, Any]:
        report = store.get_latest_eval_report()
        if report is None:
            return {"status": "empty", "report": None}
        return {"status": "ok", "report": report.model_dump()}

    @app.post("/api/evals/run")
    async def api_run_evals() -> dict[str, Any]:
        import sys

        if str(Path.cwd()) not in sys.path:
            sys.path.insert(0, str(Path.cwd()))
        from evals.run_eval import run_eval_suite

        report = await run_eval_suite(settings=cfg, store=store)
        return {"status": "ok", "report": report.model_dump()}

    return app


app = create_app()
