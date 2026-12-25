"""Unit tests for golden evaluation scoring math."""

from __future__ import annotations

from evals.run_eval import score_case
from repoguard.domain.models import CandidateFinding, EvidenceRef, VerifiedFinding


def test_score_case_matches_cross_file_evidence() -> None:
    case = {
        "id": "c1",
        "is_negative_control": False,
        "expected_findings": [
            {
                "file_path": "payments/service.py",
                "line_range": [1, 15],
                "must_mention_any": ["idempotency_key"],
                "must_cite_cross_file": "orders/checkout.py",
            }
        ],
    }
    vf = VerifiedFinding(
        finding=CandidateFinding(
            id="logic-1",
            agent="logic",
            file_path="payments/service.py",
            line=5,
            severity="critical",
            title="Signature mismatch",
            claim="Caller omits idempotency_key",
            cross_file_refs=["orders/checkout.py"],
        ),
        status="accepted",
        confidence=0.95,
        reason="Verified",
        evidence=[
            EvidenceRef(
                file_path="orders/checkout.py",
                line_start=8,
                line_end=8,
                snippet="charge_card(total_cents, 'USD')",
                relation="caller",
            )
        ],
    )
    matched, fp, cited = score_case(case, [vf])
    assert matched == 1
    assert fp == 0
    assert cited is True


def test_score_case_counts_negative_control_false_positive() -> None:
    case = {"id": "neg", "is_negative_control": True, "expected_findings": []}
    vf = VerifiedFinding(
        finding=CandidateFinding(
            id="logic-2",
            agent="logic",
            file_path="api/webhooks.py",
            line=3,
            severity="warning",
            title="False alarm",
            claim="Spurious warning",
        ),
        status="accepted",
        confidence=0.6,
        reason="Test",
    )
    matched, fp, _ = score_case(case, [vf])
    assert matched == 0
    assert fp == 1
