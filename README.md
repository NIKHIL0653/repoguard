# repoguard

**Repo-aware, multi-agent code review system modeled on Greptile — built with Clean Architecture, Google ADK, an AST-backed MCP server, Langfuse observability, and an automated CI Eval Gate.**

Unlike shallow *"send git diff to one prompt"* demos, `repoguard` indexes the repository's symbol and call graph, retrieves cross-file callers via **Model Context Protocol (MCP)**, fans out across parallel specialist agents, suppresses noisy false positives with a **Verifier Critic Gate**, and publishes enterprise-grade reviews directly onto **GitHub Pull Requests**.

---

## Demo

<!-- Drag and drop your demo video (.mp4 / .gif) here in GitHub -->

### Screenshots

| GitHub PR | GitHub PR WARNINGS & ALERTS |
|---|---|
| ![PR Review Summary 1](images/github-pr-summary.png) | ![PR Review Summary 2](images/github-pr-summary-2.png) |

| PR Agent Summary Report | Observability Dashboard |
|---|---|
| ![Inline Review Comment](images/github-pr-inline.png) | ![Langfuse Trace](images/langfuse-trace.png) |

| Eval Gate |
|---|
| ![CI Eval Gate](images/ci-eval-gate.png) |

---

## End-to-End Architecture

```mermaid
flowchart LR
    subgraph Input["1. Trigger"]
        PR["Git Diff<br/>(Local / GitHub PR)"]
    end

    subgraph Index["2. Repo Intelligence"]
        AST["Python AST Indexer"]
        DB["SQLite Call Graph<br/>+ FTS5 Search"]
        MCP["Read-Only MCP Tools<br/>(Path-Traversal Guarded)"]
    end

    subgraph ADK["3. Google ADK Multi-Agent Pipeline"]
        T["TriageAgent<br/>(Fast model)"]
        C["ContextAgent<br/>(MCP Retrieval)"]
        subgraph Par["Parallel Fan-Out"]
            L["LogicContractAgent<br/>(Strong model)"]
            S["SecurityAgent<br/>(Fast model)"]
            TC["TestCoverageAgent<br/>(Fast model)"]
        end
        V["VerifierAgent<br/>(Critic / Anti-Noise Gate)"]
    end

    subgraph Output["4. Delivery & Proof"]
        GH["GitHub PR Review API<br/>(Inline + Cross-File Summary)"]
        LF["Langfuse Traces & Scores"]
        CI["GitHub Actions<br/>LLM Eval Gate"]
    end

    PR --> AST --> DB --> MCP
    PR --> T --> C
    C <-->|"get_symbol_callers<br/>find_related_tests"| MCP
    C --> Par --> V
    V <-->|"read_file_slice"| MCP
    V --> GH
    V --> LF
    V -.->|"Gated on PRs"| CI
```

---

## End-to-End Data Flow

1. **Diff Extraction:** `git_diff.py` extracts the unified diff between `base` and `head` using safe list-argument subprocesses (never `shell=True`) and parses structured `DiffHunk` models.
2. **AST Indexing:** `ast_indexer.py` parses repository Python files into immutable `SymbolNode` definitions and `CallEdge` references, stored in SQLite + FTS5 (`sqlite_store.py`).
3. **Triage:** `TriageAgent` classifies risk (`low` / `medium` / `high`) and identifies changed symbols.
4. **Cross-File Retrieval (MCP):** `ContextAgent` queries read-only MCP tools (`get_symbol_callers`, `get_symbol_definition`, `find_related_tests`, `read_file_slice`) to pull *only* impacted callers and tests from outside the diff.
5. **Parallel Specialist Review:** Three isolated agents run concurrently—checking **logic/contracts**, **security vulnerabilities**, and **missing test coverage**.
6. **Verifier Critic Gate:** `VerifierAgent` re-reads actual source lines via MCP, **rejects** stylistic nits, trivial helpers, duplicates, and unsupported claims, and attaches grounded `EvidenceRef` snippets to accepted findings.
7. **Publish & Observe:** Verified reviews post to GitHub PRs (`github_adapter.py`)—splitting in-diff inline comments from cross-file findings—while every agent span, tool call, latency, token count, and noise-suppression score streams to **Langfuse**.
8. **CI Regression Gate:** On code/prompt changes (never on docs-only commits), GitHub Actions runs `ruff`, `pytest`, and the live **LLM Eval Gate** against golden PR fixtures.

---

## Layer-by-Layer Architecture Breakdown

### 1. Domain Layer (`src/repoguard/domain/`)
Pure Python + Pydantic v2 (`frozen=True`) with **zero framework imports**. Defines all contracts, `Protocol` ports, and typed domain exceptions (`error_code`).

```mermaid
flowchart LR
    DH["DiffHunk"] --> RR["ReviewResult"]
    CF["CandidateFinding"] --> VF["VerifiedFinding"]
    ER["EvidenceRef"] --> VF
    VF --> RR
    TE["TraceEvent"] --> RR
```

### 2. Infrastructure & MCP Layer (`src/repoguard/infrastructure/`)
Handles all external I/O behind domain interfaces: AST parsing, SQLite call graph + FTS5 lexical search, safe Git diff/blame, bounded read-only MCP tools (`MAX_SLICE_LINES = 120`, path-traversal guard via `is_relative_to`), and the GitHub PR Reviews adapter.

```mermaid
flowchart LR
    Tools["RepoToolService (MCP)"] --> Guard["_safe_resolve()<br/>Blocks ../ traversal"]
    Guard --> SQLite["SQLite Graph + FTS5"]
    Guard --> Git["Safe git diff / blame"]
```

### 3. Agent Orchestration Layer (`src/repoguard/agents/`)
Built on **Google ADK** (`SequentialAgent` + `ParallelAgent`) with cost-aware model routing, strict Pydantic output schemas, explicit ADK session-state injection (`{context_bundle?}`, `{logic_findings?}`), token/USD/tool-call budget tracking, fail-fast error handling (`401`/`403`/`404`/`410`), and automatic provider failover (**Vertex AI** or **NVIDIA Build → Gemini API**).

```mermaid
flowchart LR
    T["TriageAgent<br/>(Fast)"] --> C["ContextAgent<br/>(Fast + MCP)"]
    C --> L["Logic<br/>(Strong)"]
    C --> S["Security<br/>(Fast)"]
    C --> TC["Tests<br/>(Fast)"]
    L --> V["VerifierAgent<br/>(Strong + MCP)"]
    S --> V
    TC --> V
```

### 4. Observability & CI Eval Gate (`observability.py`, `evals/`, `.github/workflows/`)
Structured JSON logs (`request_id`, `latency_ms`, `error_code`), **Langfuse v5** OpenTelemetry tracing with custom KPI scores (`accepted_findings`, `rejected_findings`, `noise_suppression_rate`, `estimated_cost_usd`), and a golden eval suite scored deterministically in GitHub Actions (including clean **negative-control PRs** to measure False-Positive Rate).

```mermaid
flowchart LR
    Code["Code / Prompt Push"] --> LT["Job 1: Lint & Tests<br/>(ruff + pytest)"]
    LT --> EG["Job 2: LLM Eval Gate<br/>(Precision, Recall, FPR)"]
    EG -->|"Pass"| Merge["Safe to Merge"]
    EG -->|"Fail"| Block["Blocked"]
```

---

## Engineering Techniques & Distinguishing Factors

| Shallow Demo | `repoguard` | Why It Matters |
|---|---|---|
| Dumps raw git diff into 1 prompt | **AST call graph + SQLite FTS5** served via **MCP** | Catches *cross-file* signature breaks and broken callers diff-only tools miss. |
| Linear prompt chain | **Google ADK** `SequentialAgent` + `ParallelAgent` with cost-aware model routing | Fast model handles triage/context/security/tests; strong model runs only on contract reasoning and verification. |
| Noisy, hallucinated PR comments | Dedicated **Verifier Critic Gate** with ground-truth MCP verification | Suppresses false positives before they reach developers and logs rejection reasons. |
| Unverified code suggestions | Smart GitHub PR adapter (`github_adapter.py`) | Splits cross-file findings out of inline comments (prevents HTTP `422`) and guards ```` ```suggestion ```` blocks against prose/`@@` diffs. |
| "Trust me, it works" | **Automated CI Eval Gate** + negative-control PRs + **Langfuse** tracing | Measures Precision, Recall, False-Positive Rate, Cross-File Evidence Rate, Latency, and Cost/PR before merging. |
| Hardcoded keys & fragile loops | 12-Factor `pydantic-settings`, fail-fast retries, token/cost/tool budgets | Permanent errors (`401`/`403`/`404`/`410`) and budget overflows fail immediately; docs-only pushes skip live evals to save credits. |
| Tightly coupled script | **Clean Architecture** (`domain` / `infrastructure` / `agents` / `transport`) | Swap SQLite → Postgres/pgvector or GitHub → GitLab without touching agents or domain logic. |

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Domain & Config** | Python 3.12, Pydantic v2 (`frozen=True`), `pydantic-settings`, `Protocol` ports |
| **Repo Intelligence & MCP** | stdlib `ast`, SQLite (FTS5 + call edges), safe `subprocess` Git adapter, `mcp` v2 (`MCPServer`) |
| **Agent Orchestration** | Google ADK (`SequentialAgent`, `ParallelAgent`, `LlmAgent`), Vertex AI / Gemini / LiteLLM |
| **Delivery & Observability** | GitHub PR Reviews API (`httpx`), Typer CLI, FastAPI, structured JSON logs, **Langfuse v5** |
| **Quality & CI** | `pytest`, `ruff`, `mypy`, GitHub Actions (`paths`-filtered LLM Eval Gate) |
