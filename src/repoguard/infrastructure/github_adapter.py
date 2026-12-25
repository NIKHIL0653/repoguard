"""Thin GitHub PR review adapter implementing ReviewPublisherPort."""

from __future__ import annotations

import httpx

from repoguard.domain.exceptions import PublishReviewError
from repoguard.domain.models import ReviewResult


class GitHubPrPublisher:
    """Publishes verified review comments to a GitHub Pull Request via REST API."""

    def __init__(self, token: str, *, timeout_seconds: float = 15.0) -> None:
        if not token.strip():
            raise PublishReviewError("GITHUB_TOKEN is required to publish a GitHub PR review")
        self._token = token
        self._timeout = timeout_seconds

    def publish_review(
        self,
        *,
        repo_slug: str,
        pr_number: int,
        result: ReviewResult,
    ) -> dict[str, object]:
        """Post accepted findings as an inline GitHub PR review."""
        comments = [
            {
                "path": item.finding.file_path,
                "line": item.finding.line,
                "side": "RIGHT",
                "body": _format_pr_comment(item.finding.severity, item.finding.title, item.finding.claim, item.reason, item.finding.suggested_patch),
            }
            for item in result.accepted
        ]
        payload = {
            "event": "COMMENT",
            "body": (
                f"### repoguard Agentic Review (`{result.risk_tier.upper()}` risk)\n\n"
                f"{result.summary}\n\n"
                f"- Verified findings: **{len(result.accepted)}**\n"
                f"- Suppressed false positives: **{len(result.rejected)}**\n"
                f"- Latency: `{result.total_latency_ms:.0f}ms` | Cost: `${result.estimated_cost_usd:.4f}`"
            ),
            "comments": comments,
        }
        url = f"https://api.github.com/repos/{repo_slug}/pulls/{pr_number}/reviews"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise PublishReviewError(f"GitHub PR review post failed: {exc}") from exc

        return {"id": data.get("id"), "html_url": data.get("html_url"), "comments_posted": len(comments)}


def _format_pr_comment(
    severity: str,
    title: str,
    claim: str,
    verifier_reason: str,
    suggested_patch: str | None,
) -> str:
    lines = [
        f"**[{severity.upper()}] {title}**",
        "",
        claim,
        "",
        f"_Verifier check:_ {verifier_reason}",
    ]
    if suggested_patch:
        lines.extend(["", "```suggestion", suggested_patch, "```"])
    return "\n".join(lines)
