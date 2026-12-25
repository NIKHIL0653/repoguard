"""Typed Pydantic v2 output schemas for each Google ADK agent stage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from repoguard.domain.models import CandidateFinding, EvidenceRef


class TriagePlan(BaseModel):
    """Structured output of TriageAgent."""

    model_config = ConfigDict(frozen=True)

    risk_tier: Literal["low", "medium", "high"]
    skip_deep_review: bool = False
    changed_symbols: list[str] = Field(default_factory=list)
    focus_areas: list[str] = Field(default_factory=list)
    rationale: str


class ContextBundle(BaseModel):
    """Structured cross-file context assembled by ContextAgent via MCP."""

    model_config = ConfigDict(frozen=True)

    callers_summary: list[str] = Field(default_factory=list)
    related_tests: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    notes: str = ""


class SpecialistFindings(BaseModel):
    """Structured output emitted by Logic, Security, and Test agents."""

    model_config = ConfigDict(frozen=True)

    findings: list[CandidateFinding] = Field(default_factory=list)


class VerifierDecisionItem(BaseModel):
    """Single verification verdict for a candidate finding."""

    model_config = ConfigDict(frozen=True)

    finding_id: str
    status: Literal["accepted", "rejected"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)


class VerifierReport(BaseModel):
    """Structured output of VerifierAgent."""

    model_config = ConfigDict(frozen=True)

    summary: str
    decisions: list[VerifierDecisionItem] = Field(default_factory=list)
