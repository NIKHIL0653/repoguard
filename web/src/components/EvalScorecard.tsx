import { useEffect, useState } from "react";
import { EvalReport, fetchLatestEval, runEvalSuiteApi } from "../api";

export function EvalScorecard() {
  const [report, setReport] = useState<EvalReport | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    void fetchLatestEval().then(setReport);
  }, []);

  const handleRun = async () => {
    setRunning(true);
    try {
      const next = await runEvalSuiteApi();
      setReport(next);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>Golden Eval Scorecard</h2>
        <button className="btn" disabled={running} onClick={() => void handleRun()}>
          {running ? "Running Evals..." : "Run Evals"}
        </button>
      </div>

      {!report ? (
        <div className="card">No eval report yet. Click <strong>Run Evals</strong> to benchmark the pipeline.</div>
      ) : (
        <>
          <div className="metrics-grid">
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Precision</div>
              <div className="metric-val">{(report.precision * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Recall</div>
              <div className="metric-val">{(report.recall * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>False-Positive Rate</div>
              <div className="metric-val">{(report.false_positive_rate * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Cross-File Evidence</div>
              <div className="metric-val">{(report.cross_file_evidence_rate * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Avg Latency</div>
              <div className="metric-val">{report.avg_latency_ms.toFixed(0)}ms</div>
            </div>
            <div className="metric-box">
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Avg Cost / PR</div>
              <div className="metric-val">${report.avg_cost_usd.toFixed(4)}</div>
            </div>
          </div>

          <div className="card">
            <table>
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Category</th>
                  <th>Status</th>
                  <th>Matched</th>
                  <th>False Positives</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {report.cases.map((c) => (
                  <tr key={c.case_id}>
                    <td>{c.case_id}</td>
                    <td>{c.category}</td>
                    <td style={{ color: c.passed ? "var(--ok)" : "var(--danger)", fontWeight: 600 }}>
                      {c.passed ? "PASS" : "FAIL"}
                    </td>
                    <td>
                      {c.matched_count}/{c.expected_count}
                    </td>
                    <td>{c.false_positives}</td>
                    <td style={{ color: "var(--muted)" }}>{c.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
