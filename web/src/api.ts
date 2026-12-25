export interface DiffHunk {
  file_path: string;
  old_start: number;
  old_count: number;
  new_start: number;
  new_count: number;
  patch: string;
}

export interface EvidenceRef {
  file_path: string;
  line_start: number;
  line_end: number;
  snippet: string;
  relation: string;
}

export interface CandidateFinding {
  id: string;
  agent: string;
  file_path: string;
  line: number;
  severity: "critical" | "warning" | "nit";
  title: string;
  claim: string;
  suggested_patch?: string | null;
}

export interface VerifiedFinding {
  finding: CandidateFinding;
  status: "accepted" | "rejected";
  confidence: number;
  reason: string;
  evidence: EvidenceRef[];
}

export interface TraceEvent {
  request_id: string;
  ts: string;
  stage: string;
  agent: string;
  event_type: string;
  latency_ms: number;
  payload: Record<string, unknown>;
}

export interface ReviewResult {
  run_id: string;
  repo_path: string;
  base_ref: string;
  head_ref: string;
  provider: string;
  risk_tier: string;
  summary: string;
  hunks: DiffHunk[];
  accepted: VerifiedFinding[];
  rejected: VerifiedFinding[];
  traces: TraceEvent[];
  total_latency_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface EvalCaseResult {
  case_id: string;
  category: string;
  passed: boolean;
  is_negative_control: boolean;
  expected_count: number;
  matched_count: number;
  false_positives: number;
  cited_cross_file: boolean;
  latency_ms: number;
  estimated_cost_usd: number;
  details: string;
}

export interface EvalReport {
  eval_id: string;
  ts: string;
  provider: string;
  total_cases: number;
  precision: number;
  recall: number;
  false_positive_rate: number;
  cross_file_evidence_rate: number;
  avg_latency_ms: number;
  avg_cost_usd: number;
  cases: EvalCaseResult[];
}

export async function streamReview(
  params: { repo_path: string; base_ref: string; head_ref: string },
  onTrace: (event: TraceEvent) => void,
  onComplete: (result: ReviewResult) => void,
  onError: (message: string) => void
): Promise<void> {
  const res = await fetch("/api/reviews/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params)
  });
  if (!res.ok || !res.body) {
    onError(`HTTP ${res.status}`);
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      let eventType = "message";
      let dataLine = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        if (line.startsWith("data:")) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      if (eventType === "trace") onTrace(JSON.parse(dataLine) as TraceEvent);
      if (eventType === "complete") onComplete(JSON.parse(dataLine) as ReviewResult);
      if (eventType === "error") {
        const err = JSON.parse(dataLine) as { message?: string };
        onError(err.message ?? "Review failed");
      }
    }
  }
}

export async function submitFeedback(runId: string, findingId: string, helpful: boolean): Promise<void> {
  await fetch("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ run_id: runId, finding_id: findingId, helpful })
  });
}

export async function fetchLatestEval(): Promise<EvalReport | null> {
  const res = await fetch("/api/evals/latest");
  const json = (await res.json()) as { report: EvalReport | null };
  return json.report;
}

export async function runEvalSuiteApi(): Promise<EvalReport> {
  const res = await fetch("/api/evals/run", { method: "POST" });
  const json = (await res.json()) as { report: EvalReport };
  return json.report;
}

export interface RunSummary {
  run_id: string;
  base_ref: string;
  head_ref: string;
  risk_tier: string;
  accepted_count: number;
  rejected_count: number;
  total_latency_ms: number;
  estimated_cost_usd: number;
}

export interface ObservabilityMetrics {
  total_runs: number;
  total_accepted: number;
  total_rejected: number;
  suppression_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  runs: RunSummary[];
}

export async function fetchMetrics(): Promise<ObservabilityMetrics> {
  const res = await fetch("/api/metrics");
  return (await res.json()) as ObservabilityMetrics;
}
