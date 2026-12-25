import { useEffect, useState } from "react";
import { ObservabilityMetrics, ReviewResult, TraceEvent, fetchMetrics, streamReview } from "./api";
import { DiffViewer } from "./components/DiffViewer";
import { TracePanel } from "./components/TracePanel";
import { EvalScorecard } from "./components/EvalScorecard";

function ObservabilityTab() {
  const [metrics, setMetrics] = useState<ObservabilityMetrics | null>(null);

  useEffect(() => {
    void fetchMetrics().then(setMetrics);
  }, []);

  if (!metrics) return <div style={{ padding: 20 }}>Loading telemetry...</div>;

  return (
    <div style={{ padding: 20 }}>
      <h2 style={{ margin: "0 0 16px", fontSize: 18 }}>Observability & Telemetry</h2>
      <div className="metrics-grid">
        <div className="metric-box">
          <div style={{ fontSize: 12, color: "var(--muted)" }}>Total Reviews</div>
          <div className="metric-val">{metrics.total_runs}</div>
        </div>
        <div className="metric-box">
          <div style={{ fontSize: 12, color: "var(--muted)" }}>Noise Suppression</div>
          <div className="metric-val">{(metrics.suppression_rate * 100).toFixed(1)}%</div>
        </div>
        <div className="metric-box">
          <div style={{ fontSize: 12, color: "var(--muted)" }}>Avg Latency</div>
          <div className="metric-val">{metrics.avg_latency_ms.toFixed(0)}ms</div>
        </div>
        <div className="metric-box">
          <div style={{ fontSize: 12, color: "var(--muted)" }}>P95 Latency</div>
          <div className="metric-val">{metrics.p95_latency_ms.toFixed(0)}ms</div>
        </div>
        <div className="metric-box">
          <div style={{ fontSize: 12, color: "var(--muted)" }}>Total Spend</div>
          <div className="metric-val">${metrics.total_cost_usd.toFixed(4)}</div>
        </div>
      </div>
      <div className="card">
        <h3>Recent Review Runs</h3>
        <table>
          <thead>
            <tr>
              <th>Run ID</th>
              <th>Diff</th>
              <th>Risk</th>
              <th>Accepted</th>
              <th>Rejected</th>
              <th>Latency</th>
              <th>Cost</th>
            </tr>
          </thead>
          <tbody>
            {metrics.runs.map((r) => (
              <tr key={r.run_id}>
                <td><code>{r.run_id}</code></td>
                <td>{r.base_ref}..{r.head_ref}</td>
                <td>{r.risk_tier.toUpperCase()}</td>
                <td style={{ color: "var(--ok)" }}>{r.accepted_count}</td>
                <td style={{ color: "var(--warn)" }}>{r.rejected_count}</td>
                <td>{r.total_latency_ms.toFixed(0)}ms</td>
                <td>${r.estimated_cost_usd.toFixed(4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState<"review" | "evals" | "obs">("review");
  const [repoPath, setRepoPath] = useState("./demo_repo");
  const [baseRef, setBaseRef] = useState("main");
  const [headRef, setHeadRef] = useState("feat/refund-refactor");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [traces, setTraces] = useState<TraceEvent[]>([]);
  const [result, setResult] = useState<ReviewResult | null>(null);

  const handleRun = async () => {
    setRunning(true);
    setError(null);
    setTraces([]);
    setResult(null);
    try {
      await streamReview(
        { repo_path: repoPath, base_ref: baseRef, head_ref: headRef },
        (ev) => setTraces((prev) => [...prev, ev]),
        (res) => setResult(res),
        (msg) => setError(msg)
      );
    } finally {
      setRunning(false);
    }
  };

  return (
    <div>
      <header className="topbar">
        <div className="brand">
          <span>repoguard</span>
          <span className="pill">Google ADK + MCP</span>
        </div>
        <div className="tabs">
          <button
            className={`tab ${tab === "review" ? "active" : ""}`}
            onClick={() => setTab("review")}
          >
            Review Console
          </button>
          <button
            className={`tab ${tab === "evals" ? "active" : ""}`}
            onClick={() => setTab("evals")}
          >
            Eval Scorecard
          </button>
          <button
            className={`tab ${tab === "obs" ? "active" : ""}`}
            onClick={() => setTab("obs")}
          >
            Observability
          </button>
        </div>
      </header>

      {tab === "review" ? (
        <>
          <div className="controls">
            <input value={repoPath} onChange={(e) => setRepoPath(e.target.value)} placeholder="Repo path" />
            <input value={baseRef} onChange={(e) => setBaseRef(e.target.value)} placeholder="Base branch" />
            <input value={headRef} onChange={(e) => setHeadRef(e.target.value)} placeholder="Head branch" />
            <button className="btn" disabled={running} onClick={() => void handleRun()}>
              {running ? "Reviewing..." : "Run Review"}
            </button>
            {error && <span style={{ color: "var(--danger)", fontSize: 13 }}>{error}</span>}
          </div>
          <main className="split">
            <DiffViewer runId={result?.run_id ?? null} hunks={result?.hunks ?? []} accepted={result?.accepted ?? []} />
            <TracePanel traces={traces} result={result} />
          </main>
        </>
      ) : tab === "evals" ? (
        <EvalScorecard />
      ) : (
        <ObservabilityTab />
      )}
    </div>
  );
}
