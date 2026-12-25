# repoguard — Agentic Code Reviewer (Google ADK + MCP)

A clean-architecture, repo-aware agentic code review system modeled on Greptile.

## Key Engineering Highlights
- **Clean Architecture:** Pure `domain/` (Pydantic v2 models + `Protocol` ports + typed exceptions) decoupled from `infrastructure/` (AST call graph + SQLite FTS5 + `FastMCP` + GitHub adapter), `agents/` (Google ADK), and `transport/` (FastAPI SSE + React).
- **Repo-Aware MCP Server:** Read-only `FastMCP` tools (`get_symbol_callers`, `get_symbol_definition`, `read_file_slice`, `search_code`, `find_related_tests`, `get_git_blame`) with path-traversal protection.
- **Google ADK Multi-Agent Pipeline:** `SequentialAgent` (`TriageAgent` -> `ContextAgent` -> `ParallelAgent` [`LogicContractAgent`, `SecurityAgent`, `TestCoverageAgent`] -> `VerifierAgent` anti-noise critic gate).
- **Enterprise Provider Routing:** Primary **Vertex AI (GCP credits via ADC)** -> **NVIDIA Build Nemotron (LiteLLM)** -> **Gemini API** fallback -> offline deterministic stub for zero-cost CI.
- **Golden Eval Suite:** Measures Precision, Recall, False-Positive Rate (on clean negative-control PRs), Cross-File Evidence Rate, Latency, and Cost/PR.

## Quick Start
1. Copy `.env.example` to `.env` and configure Vertex AI (`gcloud auth application-default login`), or comment out Vertex AI to use `NVIDIA_API_KEY` (Nemotron primary) + `GEMINI_API_KEY` (fallback).
2. Install & run tests:
   ```bash
   uv sync --extra dev
   uv run pytest -q --cov=src/repoguard --cov-report=term-missing
   ```
3. Run the end-to-end review & evals on [demo_repo](demo_repo/README.md):
   ```bash
   uv run repoguard review --repo ./demo_repo --base main --head feat/refund-refactor
   uv run repoguard eval
   ```
4. Launch the Split-Pane Review Console:
   ```bash
   uv run repoguard serve
   cd web && npm install && npm run dev
   ```
