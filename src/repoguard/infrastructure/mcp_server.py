"""Read-only MCP server exposing AST graph, code search, and git blame tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - mcp<2 fallback
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

from repoguard.domain.exceptions import McpToolError
from repoguard.domain.ports import DiffSourcePort, RepoGraphPort

MAX_SLICE_LINES = 120


class RepoToolService:
    """Pure, testable read-only repository tools wrapped by FastMCP and ADK."""

    def __init__(
        self,
        repo_root: Path,
        store: RepoGraphPort,
        diff_source: DiffSourcePort,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.store = store
        self.diff_source = diff_source

    def _safe_resolve(self, rel_path: str) -> Path:
        target = (self.repo_root / rel_path).resolve()
        if not target.is_relative_to(self.repo_root):
            raise McpToolError(f"Path traversal blocked: {rel_path}")
        if not target.exists() or not target.is_file():
            raise McpToolError(f"File not found: {rel_path}")
        return target

    def get_symbol_callers(self, symbol_name: str) -> list[dict[str, Any]]:
        """Find all cross-file call sites invoking symbol_name."""
        edges = self.store.find_symbol_callers(symbol_name)
        return [edge.model_dump() for edge in edges]

    def get_symbol_definition(self, symbol_name: str) -> list[dict[str, Any]]:
        """Return AST definitions and signatures for symbol_name."""
        nodes = self.store.find_symbol_definitions(symbol_name)
        return [node.model_dump() for node in nodes]

    def read_file_slice(self, path: str, start_line: int, end_line: int) -> dict[str, Any]:
        """Read a bounded slice of lines (max 120 lines) from a repository file."""
        if start_line < 1 or end_line < start_line:
            raise McpToolError(f"Invalid line range: {start_line}..{end_line}")
        capped_end = min(end_line, start_line + MAX_SLICE_LINES - 1)
        resolved = self._safe_resolve(path)
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
        selected = lines[start_line - 1 : capped_end]
        numbered = [f"{idx}: {text}" for idx, text in enumerate(selected, start=start_line)]
        return {
            "file_path": path,
            "line_start": start_line,
            "line_end": start_line + max(0, len(selected) - 1),
            "content": "\n".join(numbered),
        }

    def search_code(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Run FTS5 lexical search across indexed repository files."""
        capped = max(1, min(limit, 20))
        return self.store.search_code(query, limit=capped)

    def find_related_tests(self, file_path: str) -> list[str]:
        """Find test files that reference or correspond to file_path."""
        return self.store.find_related_tests(file_path)

    def get_git_blame(self, path: str, start_line: int, end_line: int) -> list[str]:
        """Return recent commit authors and subjects for a line range."""
        self._safe_resolve(path)
        return self.diff_source.get_blame(path, start_line, end_line)


def build_mcp_server(tools: RepoToolService) -> MCPServer:
    """Create an MCPServer exposing all read-only repository tools."""
    mcp = MCPServer("repoguard-mcp")
    mcp.tool()(tools.get_symbol_callers)
    mcp.tool()(tools.get_symbol_definition)
    mcp.tool()(tools.read_file_slice)
    mcp.tool()(tools.search_code)
    mcp.tool()(tools.find_related_tests)
    mcp.tool()(tools.get_git_blame)
    return mcp
