"""Immutable Pydantic v2 domain models shared across all repoguard layers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FrozenModel(BaseModel):
    """Base immutable domain model."""

    model_config = ConfigDict(frozen=True)


class SymbolNode(FrozenModel):
    """Indexed code symbol extracted from AST."""

    name: str
    qualified_name: str
    kind: Literal["function", "async_function", "class", "method"]
    file_path: str
    line_start: int
    line_end: int
    signature: str
    docstring: str | None = None


class CallEdge(FrozenModel):
    """Directed call relationship between a caller location and a target symbol."""

    caller_file: str
    caller_symbol: str
    caller_line: int
    callee_name: str
    snippet: str


class DiffHunk(FrozenModel):
    """Parsed unified diff hunk for a single changed file."""

    file_path: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    patch: str
    added_lines: list[int] = Field(default_factory=list)
    removed_lines: list[int] = Field(default_factory=list)


class EvidenceRef(FrozenModel):
    """Concrete source-code evidence backing a finding."""

    file_path: str
    line_start: int
    line_end: int
    snippet: str
    relation: Literal["definition", "caller", "test", "diff"]


class CandidateFinding(FrozenModel):
    """Unverified finding emitted by a parallel specialist agent."""

    id: str
    agent: Literal["logic", "security", "test"]
    file_path: str
    line: int
    severity: Literal["critical", "warning", "nit"]
    title: str
    claim: str
    suggested_patch: str | None = None
    cross_file_refs: list[str] = Field(default_factory=list)


class VerifiedFinding(FrozenModel):
    """Finding after passing through the Verifier/Critic gate."""

    finding: CandidateFinding
    status: Literal["accepted", "rejected"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)


class TraceEvent(FrozenModel):
    """Real-time observability event streamed to the UI via SSE."""

    request_id: str
    ts: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    stage: str
    agent: str
    event_type: Literal["start", "tool_call", "result", "error", "summary"]
    latency_ms: float = 0.0
    payload: dict[str, Any] = Field(default_factory=dict)


class ReviewResult(FrozenModel):
    """Complete output of a single code review run."""

    run_id: str
    repo_path: str
    base_ref: str
    head_ref: str
    provider: str
    risk_tier: Literal["low", "medium", "high"]
    summary: str
    hunks: list[DiffHunk]
    accepted: list[VerifiedFinding]
    rejected: list[VerifiedFinding]
    traces: list[TraceEvent]
    total_latency_ms: float
    total_tokens: int
    estimated_cost_usd: float


class FeedbackRecord(FrozenModel):
    """Developer feedback on a verified finding."""

    run_id: str
    finding_id: str
    helpful: bool
    note: str | None = None


class EvalCaseResult(FrozenModel):
    """Result for a single golden evaluation case."""

    case_id: str
    category: str
    passed: bool
    is_negative_control: bool
    expected_count: int
    matched_count: int
    false_positives: int
    cited_cross_file: bool
    latency_ms: float
    estimated_cost_usd: float
    details: str


class EvalReport(FrozenModel):
    """Aggregate benchmark report across all golden eval cases."""

    eval_id: str
    ts: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    provider: str
    total_cases: int
    precision: float
    recall: float
    false_positive_rate: float
    cross_file_evidence_rate: float
    avg_latency_ms: float
    avg_cost_usd: float
    cases: list[EvalCaseResult]
