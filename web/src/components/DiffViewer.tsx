import { useState } from "react";
import { DiffHunk, VerifiedFinding, submitFeedback } from "../api";

interface Props {
  runId: string | null;
  hunks: DiffHunk[];
  accepted: VerifiedFinding[];
}

export function DiffViewer({ runId, hunks, accepted }: Props) {
  const [voted, setVoted] = useState<Record<string, boolean>>({});

  const vote = async (findingId: string, helpful: boolean) => {
    if (!runId) return;
    await submitFeedback(runId, findingId, helpful);
    setVoted((prev) => ({ ...prev, [findingId]: helpful }));
  };

  if (hunks.length === 0) {
    return (
      <div className="card">
        <h3>PR Diff & Inline Comments</h3>
        <p style={{ color: "var(--muted)", fontSize: 13 }}>
          Click <strong>Run Review</strong> to inspect the diff and cross-file findings.
        </p>
      </div>
    );
  }

  return (
    <div className="card">
      <h3>PR Diff & Grounded Comments ({accepted.length} verified)</h3>
      {hunks.map((hunk, idx) => {
        const fileFindings = accepted.filter((f) => f.finding.file_path === hunk.file_path);
        return (
          <div key={`${hunk.file_path}-${idx}`} style={{ marginBottom: 16 }}>
            <div style={{ fontSize: 13, fontWeight: 600 }}>{hunk.file_path}</div>
            <pre className="diff">
              {hunk.patch.split("\n").map((line, i) => {
                const cls = line.startsWith("+") ? "line-add" : line.startsWith("-") ? "line-del" : "";
                return (
                  <div key={i} className={cls}>
                    {line}
                  </div>
                );
              })}
            </pre>
            {fileFindings.map((item) => (
              <div
                key={item.finding.id}
                className={`finding ${item.finding.severity === "warning" ? "warning" : ""}`}
              >
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                  <strong>
                    [{item.finding.severity.toUpperCase()}] {item.finding.title}
                  </strong>
                  <span style={{ color: "var(--muted)" }}>
                    {item.finding.agent} · conf {(item.confidence * 100).toFixed(0)}%
                  </span>
                </div>
                <p style={{ fontSize: 13, margin: "6px 0" }}>{item.finding.claim}</p>
                {item.evidence.map((ev, eIdx) => (
                  <div key={eIdx} className="evidence">
                    <div style={{ color: "var(--accent)" }}>
                      Evidence ({ev.relation}): {ev.file_path}:{ev.line_start}
                    </div>
                    <code>{ev.snippet}</code>
                  </div>
                ))}
                {item.finding.suggested_patch && (
                  <pre className="diff" style={{ marginTop: 8 }}>
                    {item.finding.suggested_patch}
                  </pre>
                )}
                <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                  <button
                    className="btn secondary"
                    disabled={voted[item.finding.id] !== undefined}
                    onClick={() => void vote(item.finding.id, true)}
                  >
                    Helpful
                  </button>
                  <button
                    className="btn secondary"
                    disabled={voted[item.finding.id] !== undefined}
                    onClick={() => void vote(item.finding.id, false)}
                  >
                    False Positive
                  </button>
                  {voted[item.finding.id] !== undefined && (
                    <span style={{ fontSize: 12, color: "var(--ok)", alignSelf: "center" }}>
                      Feedback saved
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}
