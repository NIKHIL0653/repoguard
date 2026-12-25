"""Integration tests for MCP repository tools and path-traversal guards."""

from __future__ import annotations

from pathlib import Path

import pytest

from repoguard.domain.exceptions import McpToolError
from repoguard.infrastructure.ast_indexer import extract_python_file
from repoguard.infrastructure.git_diff import GitDiffAdapter
from repoguard.infrastructure.mcp_server import RepoToolService
from repoguard.infrastructure.sqlite_store import SqliteRepoStore


def test_mcp_tools_query_callers_and_block_path_traversal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "payments").mkdir(parents=True)
    (repo / "orders").mkdir(parents=True)

    service_code = "def charge_card(amount: int) -> int:\n    return amount\n"
    caller_code = "from payments.service import charge_card\n\ndef run():\n    return charge_card(100)\n"
    (repo / "payments" / "service.py").write_text(service_code, encoding="utf-8")
    (repo / "orders" / "checkout.py").write_text(caller_code, encoding="utf-8")

    store = SqliteRepoStore(tmp_path / "test.db")
    for rel, src in [("payments/service.py", service_code), ("orders/checkout.py", caller_code)]:
        syms, edges = extract_python_file(rel, src)
        store.upsert_file_index(rel, src, syms, edges)

    tools = RepoToolService(repo_root=repo, store=store, diff_source=GitDiffAdapter(repo))

    callers = tools.get_symbol_callers("charge_card")
    assert len(callers) == 1
    assert callers[0]["caller_file"] == "orders/checkout.py"

    sliced = tools.read_file_slice("orders/checkout.py", 1, 4)
    assert "charge_card(100)" in sliced["content"]

    with pytest.raises(McpToolError):
        tools.read_file_slice("../../etc/passwd", 1, 5)
