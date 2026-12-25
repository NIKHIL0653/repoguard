# repoguard — Agentic Code Reviewer (Google ADK + MCP)

A clean-architecture, repo-aware agentic code review system modeled on Greptile.

## Key Engineering Highlights
- **Clean Architecture:** Pure `domain/` (Pydantic v2 models + `Protocol` ports + typed exceptions) decoupled from `infrastructure/` (AST call graph + SQLite FTS5 + `MCPServer` + GitHub PR adapter), `agents/` (Google ADK), and `transport/` (Typer CLI + FastAPI).
- **Repo-Aware MCP Server:** Read-only `MCPServer` tools (`get_symbol_callers`, `get_symbol_definition`, `read_file_slice`, `search_code`, `find_related_tests`, `get_git_blame`) with path-traversal protection.
- **Google ADK Multi-Agent Pipeline:** `SequentialAgent` (`TriageAgent` -> `ContextAgent` -> `ParallelAgent` [`LogicContractAgent`, `SecurityAgent`, `TestCoverageAgent`] -> `VerifierAgent` anti-noise critic gate).
- **Enterprise Provider Routing:** Primary **Vertex AI (GCP credits via ADC)** -> **NVIDIA Build Nemotron (LiteLLM)** -> **Gemini API** fallback -> offline deterministic stub for zero-cost CI.
- **Observability & 2-Tier CI Eval Gate:** **Langfuse** tracing (agent/MCP spans, tokens, cost, noise suppression) + **GitHub Actions** 2-tier gate (`Tier 1` deterministic plumbing smoke + `Tier 2` live NVIDIA NIM eval gate).

## Quick Start
1. Copy `.env.example` to `.env` and configure Vertex AI (`gcloud auth application-default login`), optional `GITHUB_TOKEN`, and optional `LANGFUSE_*` keys.
2. Install & run tests:
   ```bash
   uv sync --extra dev
   uv run pytest -q --cov=src/repoguard --cov-report=term-missing
   ```
3. Run a review & post directly to a GitHub PR:
   ```bash
   uv run repoguard review --repo ./demo_repo --base main --head feat/refund-refactor --github-pr <owner>/<repo>#1
   ```
4. Run the golden eval gate locally:
   ```bash
   uv run repoguard eval --gate
   ```
