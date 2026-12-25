"""Typed domain exceptions for fail-fast error handling."""

from __future__ import annotations


class RepoguardError(Exception):
    """Base domain exception with machine-readable error_code."""

    def __init__(self, message: str, *, error_code: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class RepoIndexError(RepoguardError):
    """Raised when repository indexing or AST parsing fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="REPO_INDEX_ERROR")


class DiffSourceError(RepoguardError):
    """Raised when git diff or blame extraction fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="DIFF_SOURCE_ERROR")


class McpToolError(RepoguardError):
    """Raised when an MCP repository tool fails or rejects an unsafe path."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="MCP_TOOL_ERROR")


class BudgetExceededError(RepoguardError):
    """Raised when a review run exceeds configured token, tool-call, or USD limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="BUDGET_EXCEEDED")


class ReviewPipelineError(RepoguardError):
    """Raised when agent orchestration fails after bounded retries."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="REVIEW_PIPELINE_ERROR")


class PublishReviewError(RepoguardError):
    """Raised when publishing a review to an external host (e.g. GitHub) fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="PUBLISH_REVIEW_ERROR")
