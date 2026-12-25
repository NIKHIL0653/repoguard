"""Safe git diff and git blame adapter implementing DiffSourcePort."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from repoguard.domain.exceptions import DiffSourceError
from repoguard.domain.models import DiffHunk

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class GitDiffAdapter:
    """Extracts structured unified diffs and blame lines via safe list-arg subprocesses."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()

    def _run_git(self, args: list[str]) -> str:
        try:
            proc = subprocess.run(
                ["git", "-C", str(self.repo_root), *args],
                capture_output=True,
                text=True,
                check=True,
                timeout=15,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            stderr = getattr(exc, "stderr", "") or str(exc)
            raise DiffSourceError(f"git {' '.join(args)} failed: {stderr.strip()}") from exc
        return proc.stdout

    def get_diff(self, base_ref: str, head_ref: str) -> list[DiffHunk]:
        """Parse unified diff between base_ref and head_ref into structured DiffHunks."""
        raw = self._run_git(["diff", "--unified=3", f"{base_ref}..{head_ref}"])
        return parse_unified_diff(raw)

    def get_blame(self, file_path: str, line_start: int, line_end: int) -> list[str]:
        """Return porcelain blame summary lines for a bounded line range."""
        resolved = (self.repo_root / file_path).resolve()
        if not resolved.is_relative_to(self.repo_root):
            raise DiffSourceError(f"Path escapes repository root: {file_path}")
        raw = self._run_git(
            ["blame", "--line-porcelain", f"-L{line_start},{line_end}", file_path]
        )
        summaries: list[str] = []
        author = ""
        summary = ""
        for line in raw.splitlines():
            if line.startswith("author "):
                author = line[len("author ") :]
            elif line.startswith("summary "):
                summary = line[len("summary ") :]
                summaries.append(f"{author}: {summary}")
        return summaries[:10]


def parse_unified_diff(raw_diff: str) -> list[DiffHunk]:
    """Parse raw unified diff text into a list of DiffHunk models."""
    hunks: list[DiffHunk] = []
    current_file: str | None = None
    hunk_lines: list[str] = []
    old_start = old_count = new_start = new_count = 0
    added_lines: list[int] = []
    removed_lines: list[int] = []
    cur_old = cur_new = 0

    def _flush() -> None:
        if current_file and hunk_lines:
            hunks.append(
                DiffHunk(
                    file_path=current_file,
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                    patch="\n".join(hunk_lines),
                    added_lines=list(added_lines),
                    removed_lines=list(removed_lines),
                )
            )

    for line in raw_diff.splitlines():
        if line.startswith("+++ b/"):
            _flush()
            hunk_lines.clear()
            current_file = line[6:].strip()
            continue
        if line.startswith("--- "):
            continue
        match = _HUNK_HEADER_RE.match(line)
        if match:
            _flush()
            hunk_lines = [line]
            old_start = int(match.group(1))
            old_count = int(match.group(2) or "1")
            new_start = int(match.group(3))
            new_count = int(match.group(4) or "1")
            cur_old = old_start
            cur_new = new_start
            added_lines = []
            removed_lines = []
            continue
        if current_file and hunk_lines:
            hunk_lines.append(line)
            if line.startswith("+") and not line.startswith("+++"):
                added_lines.append(cur_new)
                cur_new += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed_lines.append(cur_old)
                cur_old += 1
            else:
                cur_old += 1
                cur_new += 1

    _flush()
    return hunks
