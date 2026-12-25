import { useState } from "react";
import { ReviewResult, TraceEvent, streamReview } from "./api";
import { DiffViewer } from "./components/DiffViewer";
import { TracePanel } from "./components/TracePanel";
import { EvalScorecard } from "./components/EvalScorecard";

export default function App() {
  const [tab, setTab] = useState<"review" | "evals">("review");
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
      ) : (
        <EvalScorecard />
      )}
    </div>
  );
}
