"""AST-based symbol and call-graph extractor for Python repositories."""

from __future__ import annotations

import ast
from pathlib import Path

from repoguard.domain.exceptions import RepoIndexError
from repoguard.domain.models import CallEdge, SymbolNode

_IGNORED_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules", ".repoguard"})


def iter_python_files(repo_root: Path) -> list[Path]:
    """Return sorted relative Python file paths inside repo_root."""
    if not repo_root.exists() or not repo_root.is_dir():
        raise RepoIndexError(f"Repository root does not exist: {repo_root}")
    files: list[Path] = []
    for path in repo_root.rglob("*.py"):
        if any(part in _IGNORED_DIRS for part in path.relative_to(repo_root).parts):
            continue
        files.append(path)
    return sorted(files)


class _AstVisitor(ast.NodeVisitor):
    """Collects symbol definitions and call edges in a single AST pass."""

    def __init__(self, file_path: str, lines: list[str]) -> None:
        self.file_path = file_path
        self.lines = lines
        self.symbols: list[SymbolNode] = []
        self.edges: list[CallEdge] = []
        self._scope_stack: list[str] = []
        self._class_stack: list[str] = []

    def _signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        args = [arg.arg for arg in node.args.posonlyargs + node.args.args]
        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        args.extend(arg.arg for arg in node.args.kwonlyargs)
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        return f"{prefix} {node.name}({', '.join(args)})"

    def _record_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        is_method = bool(self._class_stack)
        kind: str
        if is_method:
            kind = "method"
        elif isinstance(node, ast.AsyncFunctionDef):
            kind = "async_function"
        else:
            kind = "function"

        qualified = ".".join([*self._scope_stack, node.name])
        self.symbols.append(
            SymbolNode(
                name=node.name,
                qualified_name=qualified,
                kind=kind,  # type: ignore[arg-type]
                file_path=self.file_path,
                line_start=node.lineno,
                line_end=node.end_lineno or node.lineno,
                signature=self._signature(node),
                docstring=ast.get_docstring(node),
            )
        )
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualified = ".".join([*self._scope_stack, node.name])
        self.symbols.append(
            SymbolNode(
                name=node.name,
                qualified_name=qualified,
                kind="class",
                file_path=self.file_path,
                line_start=node.lineno,
                line_end=node.end_lineno or node.lineno,
                signature=f"class {node.name}",
                docstring=ast.get_docstring(node),
            )
        )
        self._class_stack.append(node.name)
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()
        self._class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._record_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._record_function(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee: str | None = None
        if isinstance(node.func, ast.Name):
            callee = node.func.id
        elif isinstance(node.func, ast.Attribute):
            callee = node.func.attr

        if callee:
            line_idx = max(0, node.lineno - 1)
            snippet = self.lines[line_idx].strip() if line_idx < len(self.lines) else ""
            caller_symbol = ".".join(self._scope_stack) if self._scope_stack else "<module>"
            self.edges.append(
                CallEdge(
                    caller_file=self.file_path,
                    caller_symbol=caller_symbol,
                    caller_line=node.lineno,
                    callee_name=callee,
                    snippet=snippet,
                )
            )
        self.generic_visit(node)


def extract_python_file(
    file_path: str,
    source: str,
) -> tuple[list[SymbolNode], list[CallEdge]]:
    """Parse Python source into SymbolNode definitions and CallEdge references."""
    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError as exc:
        raise RepoIndexError(f"Syntax error while indexing {file_path}: {exc}") from exc

    visitor = _AstVisitor(file_path=file_path, lines=source.splitlines())
    visitor.visit(tree)
    return visitor.symbols, visitor.edges
