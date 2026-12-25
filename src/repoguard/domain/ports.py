"""Abstract ports (Protocols) decoupling domain logic from infrastructure."""

from __future__ import annotations

from typing import Protocol

from repoguard.domain.models import (
    CallEdge,
    DiffHunk,
    EvalReport,
    FeedbackRecord,
    ReviewResult,
    SymbolNode,
)


class RepoGraphPort(Protocol):
    """Persistence and query interface for indexed code symbols, call edges, and runs."""

    def reset_index(self) -> None: ...

    def upsert_file_index(
        self,
        file_path: str,
        content: str,
        symbols: list[SymbolNode],
        edges: list[CallEdge],
    ) -> None: ...

    def find_symbol_definitions(self, symbol_name: str) -> list[SymbolNode]: ...

    def find_symbol_callers(self, symbol_name: str) -> list[CallEdge]: ...

    def search_code(self, query: str, limit: int = 8) -> list[dict[str, object]]: ...

    def find_related_tests(self, file_path: str) -> list[str]: ...

    def save_review(self, result: ReviewResult) -> None: ...

    def get_review(self, run_id: str) -> ReviewResult | None: ...

    def save_feedback(self, record: FeedbackRecord) -> None: ...

    def save_eval_report(self, report: EvalReport) -> None: ...

    def get_latest_eval_report(self) -> EvalReport | None: ...


class DiffSourcePort(Protocol):
    """Interface for extracting structured git diffs and blame context."""

    def get_diff(self, base_ref: str, head_ref: str) -> list[DiffHunk]: ...

    def get_blame(self, file_path: str, line_start: int, line_end: int) -> list[str]: ...


class ReviewPublisherPort(Protocol):
    """Interface for publishing verified review findings to an external host."""

    def publish_review(
        self,
        *,
        repo_slug: str,
        pr_number: int,
        result: ReviewResult,
    ) -> dict[str, object]: ...
