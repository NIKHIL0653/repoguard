"""Tests for offline multi-agent pipeline, provider resolution, and Verifier gate."""

from __future__ import annotations

from pathlib import Path

from repoguard.agents.pipeline import ReviewOrchestrator
from repoguard.config import Settings
from repoguard.domain.models import TraceEvent
from repoguard.infrastructure.ast_indexer import extract_python_file
from repoguard.infrastructure.git_diff import GitDiffAdapter, parse_unified_diff
from repoguard.infrastructure.mcp_server import RepoToolService
from repoguard.infrastructure.sqlite_store import SqliteRepoStore


def test_provider_resolution_priority() -> None:
    s_vertex = Settings(
        _env_file=None,
        GOOGLE_GENAI_USE_VERTEXAI=True,
        GOOGLE_CLOUD_PROJECT="demo-proj",
        GEMINI_API_KEY="k",
    )
    assert s_vertex.resolve_provider() == "vertex_ai"

    s_nvidia = Settings(
        _env_file=None,
        GOOGLE_GENAI_USE_VERTEXAI=False,
        NVIDIA_API_KEY="nvapi-k",
        GEMINI_API_KEY="k",
    )
    assert s_nvidia.resolve_provider() == "nvidia"
    assert s_nvidia.resolve_models() == (
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b",
    )

    s_gemini = Settings(_env_file=None, GOOGLE_GENAI_USE_VERTEXAI=False, GEMINI_API_KEY="k")
    assert s_gemini.resolve_provider() == "gemini_api"


async def test_offline_pipeline_catches_cross_file_bug_and_rejects_nit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "payments").mkdir(parents=True)
    (repo / "orders").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    svc = "def charge_card(amount: int, currency: str, idempotency_key: str) -> dict:\n    return {}\n"
    chk = "from payments.service import charge_card\ndef complete():\n    return charge_card(10, 'USD')\n"
    tst = "from orders.checkout import complete\ndef test_ok():\n    assert complete() == {}\n"

    (repo / "payments" / "service.py").write_text(svc, encoding="utf-8")
    (repo / "orders" / "checkout.py").write_text(chk, encoding="utf-8")
    (repo / "tests" / "test_checkout.py").write_text(tst, encoding="utf-8")

    store = SqliteRepoStore(tmp_path / "test.db")
    for rel, src in [
        ("payments/service.py", svc),
        ("orders/checkout.py", chk),
        ("tests/test_checkout.py", tst),
    ]:
        syms, edges = extract_python_file(rel, src)
        store.upsert_file_index(rel, src, syms, edges)

    raw_diff = """--- a/payments/service.py
+++ b/payments/service.py
@@ -1,2 +1,2 @@
-def charge_card(amount: int, currency: str) -> dict:
+def charge_card(amount: int, currency: str, idempotency_key: str) -> dict:
     return {}
--- a/api/webhooks.py
+++ b/api/webhooks.py
@@ -1,2 +1,3 @@
 def handle():
+    # format_audit_note helper
     return "ok"
"""
    hunks = parse_unified_diff(raw_diff)
    events: list[TraceEvent] = []
    tools = RepoToolService(repo_root=repo, store=store, diff_source=GitDiffAdapter(repo))
    orchestrator = ReviewOrchestrator(
        settings=Settings(_env_file=None, GOOGLE_GENAI_USE_VERTEXAI=False),
        tools=tools,
    )

    result = await orchestrator.run_review(
        repo_path=repo,
        base_ref="main",
        head_ref="feat/refund-refactor",
        hunks=hunks,
        on_trace=events.append,
    )
    assert any("signature mismatch" in item.finding.title.lower() for item in result.accepted)
    assert any(item.status == "rejected" for item in result.rejected)
    assert len(events) >= 3


async def test_nvidia_automatically_falls_back_to_gemini(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    from unittest.mock import AsyncMock

    from repoguard.domain.exceptions import ReviewPipelineError
    from repoguard.domain.models import ReviewResult

    repo = tmp_path / "repo"
    repo.mkdir()
    store = SqliteRepoStore(tmp_path / "fb.db")
    tools = RepoToolService(repo_root=repo, store=store, diff_source=GitDiffAdapter(repo))
    cfg = Settings(
        _env_file=None,
        GOOGLE_GENAI_USE_VERTEXAI=False,
        NVIDIA_API_KEY="nvapi-key",
        GEMINI_API_KEY="gem-key",
    )
    orchestrator = ReviewOrchestrator(settings=cfg, tools=tools)

    expected = ReviewResult(
        run_id="r1",
        repo_path=str(repo),
        base_ref="main",
        head_ref="feat",
        provider="gemini_api",
        risk_tier="low",
        summary="ok",
        hunks=[],
        accepted=[],
        rejected=[],
        traces=[],
        total_latency_ms=10.0,
        total_tokens=0,
        estimated_cost_usd=0.0,
    )
    mock_adk = AsyncMock(
        side_effect=[ReviewPipelineError("410 gone"), expected]
    )
    monkeypatch.setattr(orchestrator, "_run_google_adk", mock_adk)  # type: ignore[attr-defined]

    result = await orchestrator.run_review(
        repo_path=repo,
        base_ref="main",
        head_ref="feat",
        hunks=[],
    )
    assert result.provider == "gemini_api"
    assert mock_adk.await_count == 2
