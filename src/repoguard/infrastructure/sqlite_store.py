"""SQLite persistence for AST symbol graph, FTS5 code search, review runs, and evals."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from repoguard.domain.models import (
    CallEdge,
    EvalReport,
    FeedbackRecord,
    ReviewResult,
    SymbolNode,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS files (
    file_path TEXT PRIMARY KEY,
    content TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(
    file_path,
    content
);

CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    file_path TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    signature TEXT NOT NULL,
    docstring TEXT
);

CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);

CREATE TABLE IF NOT EXISTS call_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    caller_file TEXT NOT NULL,
    caller_symbol TEXT NOT NULL,
    caller_line INTEGER NOT NULL,
    callee_name TEXT NOT NULL,
    snippet TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_call_edges_callee ON call_edges(callee_name);

CREATE TABLE IF NOT EXISTS reviews (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    helpful INTEGER NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS eval_reports (
    eval_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    payload_json TEXT NOT NULL
);
"""


class SqliteRepoStore:
    """SQLite implementation of RepoGraphPort."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def reset_index(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM files")
            conn.execute("DELETE FROM files_fts")
            conn.execute("DELETE FROM symbols")
            conn.execute("DELETE FROM call_edges")

    def upsert_file_index(
        self,
        file_path: str,
        content: str,
        symbols: list[SymbolNode],
        edges: list[CallEdge],
    ) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM files WHERE file_path = ?", (file_path,))
            conn.execute("DELETE FROM files_fts WHERE file_path = ?", (file_path,))
            conn.execute("DELETE FROM symbols WHERE file_path = ?", (file_path,))
            conn.execute("DELETE FROM call_edges WHERE caller_file = ?", (file_path,))

            conn.execute(
                "INSERT INTO files (file_path, content) VALUES (?, ?)",
                (file_path, content),
            )
            conn.execute(
                "INSERT INTO files_fts (file_path, content) VALUES (?, ?)",
                (file_path, content),
            )
            conn.executemany(
                """
                INSERT INTO symbols (
                    name, qualified_name, kind, file_path, line_start, line_end, signature, docstring
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.name,
                        s.qualified_name,
                        s.kind,
                        s.file_path,
                        s.line_start,
                        s.line_end,
                        s.signature,
                        s.docstring,
                    )
                    for s in symbols
                ],
            )
            conn.executemany(
                """
                INSERT INTO call_edges (
                    caller_file, caller_symbol, caller_line, callee_name, snippet
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        e.caller_file,
                        e.caller_symbol,
                        e.caller_line,
                        e.callee_name,
                        e.snippet,
                    )
                    for e in edges
                ],
            )

    def find_symbol_definitions(self, symbol_name: str) -> list[SymbolNode]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT name, qualified_name, kind, file_path, line_start, line_end, signature, docstring
                FROM symbols
                WHERE name = ? OR qualified_name = ?
                ORDER BY file_path, line_start
                """,
                (symbol_name, symbol_name),
            ).fetchall()
        return [SymbolNode(**dict(row)) for row in rows]

    def find_symbol_callers(self, symbol_name: str) -> list[CallEdge]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT caller_file, caller_symbol, caller_line, callee_name, snippet
                FROM call_edges
                WHERE callee_name = ?
                ORDER BY caller_file, caller_line
                """,
                (symbol_name,),
            ).fetchall()
        return [CallEdge(**dict(row)) for row in rows]

    def search_code(self, query: str, limit: int = 8) -> list[dict[str, object]]:
        safe_query = " ".join(
            f'"{token.replace(chr(34), "")}"' for token in query.split() if token.strip()
        )
        if not safe_query:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT file_path, snippet(files_fts, 1, '>>', '<<', '...', 24) AS match_snippet
                FROM files_fts
                WHERE files_fts MATCH ?
                LIMIT ?
                """,
                (safe_query, limit),
            ).fetchall()
        return [{"file_path": r["file_path"], "snippet": r["match_snippet"]} for r in rows]

    def find_related_tests(self, file_path: str) -> list[str]:
        stem = Path(file_path).stem
        module_parts = [p for p in Path(file_path).with_suffix("").parts if p not in {"src"}]
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT file_path, content FROM files WHERE file_path LIKE '%test%.py'"
            ).fetchall()

        matches: list[str] = []
        for row in rows:
            test_path = str(row["file_path"])
            content = str(row["content"])
            if stem in test_path or any(part in content for part in module_parts):
                matches.append(test_path)
        return sorted(set(matches))

    def save_review(self, result: ReviewResult) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO reviews (run_id, payload_json) VALUES (?, ?)",
                (result.run_id, result.model_dump_json()),
            )

    def get_review(self, run_id: str) -> ReviewResult | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM reviews WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return ReviewResult.model_validate_json(row["payload_json"])

    def list_recent_reviews(self, limit: int = 10) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM reviews ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        summaries: list[dict[str, object]] = []
        for row in rows:
            data = json.loads(row["payload_json"])
            summaries.append(
                {
                    "run_id": data["run_id"],
                    "base_ref": data["base_ref"],
                    "head_ref": data["head_ref"],
                    "risk_tier": data["risk_tier"],
                    "accepted_count": len(data.get("accepted", [])),
                    "rejected_count": len(data.get("rejected", [])),
                    "total_latency_ms": data.get("total_latency_ms", 0.0),
                    "estimated_cost_usd": data.get("estimated_cost_usd", 0.0),
                }
            )
        return summaries

    def save_feedback(self, record: FeedbackRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO feedback (run_id, finding_id, helpful, note) VALUES (?, ?, ?, ?)",
                (record.run_id, record.finding_id, int(record.helpful), record.note),
            )

    def save_eval_report(self, report: EvalReport) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO eval_reports (eval_id, payload_json) VALUES (?, ?)",
                (report.eval_id, report.model_dump_json()),
            )

    def get_latest_eval_report(self) -> EvalReport | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM eval_reports ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
        if not row:
            return None
        return EvalReport.model_validate_json(row["payload_json"])
