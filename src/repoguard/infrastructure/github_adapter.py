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
        diff_files = {h.file_path for h in result.hunks}
        comments: list[dict[str, object]] = []
        cross_file_notes: list[str] = []
        for item in result.accepted:
            formatted = _format_pr_comment(
                item.finding.severity,
                item.finding.title,
                item.finding.claim,
                item.reason,
                item.finding.suggested_patch,
            )
            # GitHub rejects inline comments on files outside the PR diff (HTTP 422).
            if item.finding.file_path in diff_files:
                comments.append(
                    {
                        "path": item.finding.file_path,
                        "line": item.finding.line,
                        "side": "RIGHT",
                        "body": formatted,
                    }
                )
            else:
                cross_file_notes.append(
                    f"- **`{item.finding.file_path}:{item.finding.line}`** — {formatted}"
                )

        has_critical = any(i.finding.severity == "critical" for i in result.accepted)
        verdict = (
            "Changes recommended before merging"
            if has_critical
            else ("Approved with minor warnings" if result.accepted else "Looks good to merge")
        )
        verdict_icon = "🔴" if has_critical else ("🟡" if result.accepted else "🟢")

        body_parts = [
            "## `repoguard` Agentic Code Review",
            "",
            f"**Recommendation:** {verdict_icon} **{verdict}**",
            "",
            "### Executive Summary",
            result.summary,
            "",
            "### Review Telemetry",
            "| Metric | Value |",
            "|---|---|",
            f"| Risk Tier | `{result.risk_tier.upper()}` |",
            f"| Verified Findings | **{len(result.accepted)}** |",
            f"| Suppressed False Positives | **{len(result.rejected)}** |",
            f"| Provider | `{result.provider}` |",
            f"| Latency | `{result.total_latency_ms:.0f} ms` |",
            f"| Tokens / Cost | `{result.total_tokens:,}` / `${result.estimated_cost_usd:.4f}` |",
        ]

        if result.accepted:
            body_parts.extend(
                [
                    "",
                    "### Findings Overview",
                    "| Severity | Location | Agent | Summary |",
                    "|---|---|---|---|",
                    *[
                        f"| `{i.finding.severity.upper()}` | `{i.finding.file_path}:{i.finding.line}` | `{i.finding.agent}` | {i.finding.title} |"
                        for i in result.accepted
                    ],
                ]
            )

        if cross_file_notes:
            body_parts.extend(
                ["", "### Cross-File Findings (outside PR diff)", *cross_file_notes]
            )

        if result.rejected:
            body_parts.extend(
                [
                    "",
                    f"<details><summary>Suppressed False Positives ({len(result.rejected)}) — Verifier Critic Gate</summary>",
                    "",
                    *[
                        f"- **`{i.finding.file_path}:{i.finding.line}`** ({i.finding.title}): {i.reason}"
                        for i in result.rejected
                    ],
                    "",
                    "</details>",
                ]
            )

        payload = {
            "event": "COMMENT",
            "body": "\n".join(body_parts),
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
                if resp.is_error:
                    raise PublishReviewError(
                        f"GitHub PR review post failed ({resp.status_code}): {resp.text}"
                    )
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
        cleaned = suggested_patch.replace("\\n", "\n").strip()
        is_unified_diff = cleaned.startswith("@@") or "\n-" in cleaned or "\n+" in cleaned
        looks_like_prose = len(cleaned.split()) > 6 and not any(
            tok in cleaned for tok in ("def ", "return ", "=", "(", "subprocess.")
        )
        if not is_unified_diff and not looks_like_prose:
            lines.extend(["", "```suggestion", cleaned, "```"])
        else:
            lines.extend(["", f"_Suggested fix:_ {cleaned}"])
    return "\n".join(lines)
