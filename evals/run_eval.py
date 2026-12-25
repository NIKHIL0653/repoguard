"""Deterministic golden evaluation runner for repoguard."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from repoguard.agents.pipeline import ReviewOrchestrator
from repoguard.config import Settings
from repoguard.domain.models import EvalCaseResult, EvalReport, VerifiedFinding
from repoguard.infrastructure.git_diff import GitDiffAdapter
from repoguard.infrastructure.mcp_server import RepoToolService
from repoguard.infrastructure.sqlite_store import SqliteRepoStore
from repoguard.transport.api import index_repository

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


def score_case(case: dict[str, Any], accepted: list[VerifiedFinding]) -> tuple[int, int, bool]:
    """Return (matched_expected, false_positives, cited_cross_file) for a single eval case."""
    expected_list = case.get("expected_findings", [])
    is_negative = bool(case.get("is_negative_control", False))

    if is_negative:
        fp = sum(1 for item in accepted if item.finding.severity in {"critical", "warning"})
        return 0, fp, True

    matched = 0
    cited_cross_file = True
    used_ids: set[str] = set()

    for exp in expected_list:
        exp_file = exp["file_path"]
        low, high = exp["line_range"]
        keywords = [k.lower() for k in exp.get("must_mention_any", [])]
        req_cross = exp.get("must_cite_cross_file")

        hit: VerifiedFinding | None = None
        valid_files = {exp_file}
        if req_cross:
            valid_files.add(req_cross)
        for cand in accepted:
            if cand.finding.id in used_ids:
                continue
            if cand.finding.file_path not in valid_files:
                continue
            if not (low <= cand.finding.line <= high):
                continue
            blob = f"{cand.finding.title} {cand.finding.claim}".lower()
            if keywords and not any(kw in blob for kw in keywords):
                continue
            hit = cand
            break

        if hit is not None:
            matched += 1
            used_ids.add(hit.finding.id)
            if req_cross:
                evidence_files = {ev.file_path for ev in hit.evidence}
                mentioned = req_cross.lower() in f"{hit.finding.file_path} {hit.finding.claim}".lower()
                if (
                    req_cross not in evidence_files
                    and req_cross not in hit.finding.cross_file_refs
                    and not mentioned
                ):
                    cited_cross_file = False
        elif req_cross:
            cited_cross_file = False

    return matched, 0, cited_cross_file


async def run_eval_suite(
    *,
    settings: Settings | None = None,
    store: SqliteRepoStore | None = None,
    dataset_path: Path = DEFAULT_DATASET_PATH,
    repo_path: Path | None = None,
) -> EvalReport:
    """Execute all golden eval cases and persist an EvalReport."""
    cfg = settings or Settings()
    repo = (repo_path or cfg.default_repo_path).resolve()
    db = store or SqliteRepoStore(cfg.repoguard_db_path)
    index_repository(repo, db)

    dataset: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    diff_adapter = GitDiffAdapter(repo)
    tools = RepoToolService(repo_root=repo, store=db, diff_source=diff_adapter)
    orchestrator = ReviewOrchestrator(settings=cfg, tools=tools)

    case_results: list[EvalCaseResult] = []
    total_expected = 0
    total_matched = 0
    total_fp = 0
    negative_total = 0
    cross_file_required = 0
    cross_file_hits = 0
    total_latency = 0.0
    total_cost = 0.0
    provider_used = cfg.resolve_provider()

    for case in dataset:
        hunks = diff_adapter.get_diff(case["base_ref"], case["head_ref"])
        result = await orchestrator.run_review(
            repo_path=repo,
            base_ref=case["base_ref"],
            head_ref=case["head_ref"],
            hunks=hunks,
        )
        provider_used = result.provider
        matched, fp, cited = score_case(case, result.accepted)
        exp_count = len(case.get("expected_findings", []))
        is_neg = bool(case.get("is_negative_control", False))

        total_expected += exp_count
        total_matched += matched
        total_fp += fp
        if is_neg:
            negative_total += 1
        if any(e.get("must_cite_cross_file") for e in case.get("expected_findings", [])):
            cross_file_required += 1
            if cited:
                cross_file_hits += 1

        total_latency += result.total_latency_ms
        total_cost += result.estimated_cost_usd
        passed = (fp == 0) if is_neg else (matched == exp_count and cited)

        case_results.append(
            EvalCaseResult(
                case_id=case["id"],
                category=case["category"],
                passed=passed,
                is_negative_control=is_neg,
                expected_count=exp_count,
                matched_count=matched,
                false_positives=fp,
                cited_cross_file=cited,
                latency_ms=result.total_latency_ms,
                estimated_cost_usd=result.estimated_cost_usd,
                details=f"accepted={len(result.accepted)}, rejected={len(result.rejected)}",
            )
        )

    total_emitted_positive = total_matched + total_fp
    precision = (total_matched / total_emitted_positive) if total_emitted_positive else 1.0
    recall = (total_matched / total_expected) if total_expected else 1.0
    fpr = (total_fp / negative_total) if negative_total else 0.0
    cross_rate = (cross_file_hits / cross_file_required) if cross_file_required else 1.0
    count = max(1, len(case_results))

    report = EvalReport(
        eval_id=uuid.uuid4().hex[:10],
        provider=provider_used,
        total_cases=len(case_results),
        precision=round(precision, 4),
        recall=round(recall, 4),
        false_positive_rate=round(fpr, 4),
        cross_file_evidence_rate=round(cross_rate, 4),
        avg_latency_ms=round(total_latency / count, 2),
        avg_cost_usd=round(total_cost / count, 6),
        cases=case_results,
    )
    db.save_eval_report(report)
    return report


if __name__ == "__main__":
    import asyncio

    asyncio.run(run_eval_suite())
