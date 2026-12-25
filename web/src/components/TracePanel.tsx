import { useState } from "react";
import { ReviewResult, TraceEvent } from "../api";

interface Props {
  traces: TraceEvent[];
  result: ReviewResult | null;
}

export function TracePanel({ traces, result }: Props) {
  const [showRejected, setShowRejected] = useState(false);

  return (
    <div className="card">
      <h3>Live ADK + MCP Agent Trace</h3>
      {result && (
        <div
          style={{
            marginBottom: 12,
            padding: 10,
            borderRadius: 8,
            background: "#0b1220",
            border: "1px solid var(--border)",
            fontSize: 12
          }}
        >
          <div>
            <strong>Verifier Funnel:</strong>{" "}
            {result.accepted.length + result.rejected.length} candidates →{" "}
            <span style={{ color: "var(--warn)" }}>{result.rejected.length} rejected</span> →{" "}
            <span style={{ color: "var(--ok)" }}>{result.accepted.length} verified</span>
          </div>
          <div style={{ color: "var(--muted)", marginTop: 4 }}>
            Provider: {result.provider} · Risk: {result.risk_tier.toUpperCase()} ·{" "}
            {result.total_latency_ms.toFixed(0)}ms · ${result.estimated_cost_usd.toFixed(4)}
          </div>
          {result.rejected.length > 0 && (
            <button
              className="btn secondary"
              style={{ marginTop: 8, padding: "4px 10px", fontSize: 12 }}
              onClick={() => setShowRejected((s) => !s)}
            >
              {showRejected ? "Hide" : "Inspect"} Rejected Findings ({result.rejected.length})
            </button>
          )}
        </div>
      )}

      {showRejected &&
        result?.rejected.map((item) => (
          <div key={item.finding.id} className="finding rejected" style={{ marginBottom: 10 }}>
            <div style={{ fontSize: 12 }}>
              <strong>[DROPPED] {item.finding.title}</strong>
            </div>
            <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>{item.reason}</div>
          </div>
        ))}

      <div>
        {traces.length === 0 && (
          <p style={{ color: "var(--muted)", fontSize: 13 }}>
            Waiting for review stream...
          </p>
        )}
        {traces.map((t, idx) => (
          <div key={idx} className="trace-item">
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <strong>
                {t.agent} <span style={{ color: "var(--accent)" }}>({t.event_type})</span>
              </strong>
              <span style={{ color: "var(--muted)" }}>{t.latency_ms.toFixed(0)}ms</span>
            </div>
            <div style={{ color: "var(--muted)", marginTop: 4 }}>
              {JSON.stringify(t.payload)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
