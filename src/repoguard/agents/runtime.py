"""LLM provider configuration, bounded retries, cost tracking, and SSE event helpers."""

from __future__ import annotations

import asyncio
import os
import random
from collections.abc import Awaitable, Callable
from typing import Any

from repoguard.config import ProviderName, Settings
from repoguard.domain.exceptions import BudgetExceededError, ReviewPipelineError
from repoguard.domain.models import TraceEvent

# Approximate USD per 1M tokens (blended in/out) for cost telemetry
_COST_PER_1M_TOKENS: dict[str, float] = {
    "flash": 0.35,
    "pro": 3.50,
}


def configure_adk_environment(
    settings: Settings,
    *,
    provider_override: ProviderName | None = None,
) -> ProviderName:
    """Export provider env vars for Google ADK / LiteLLM and return active provider."""
    provider = provider_override or settings.resolve_provider()
    if provider == "vertex_ai":
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
        if settings.google_cloud_project:
            os.environ["GOOGLE_CLOUD_PROJECT"] = settings.google_cloud_project
        os.environ["GOOGLE_CLOUD_LOCATION"] = settings.google_cloud_location
        os.environ.pop("GEMINI_API_KEY", None)
    elif provider == "gemini_api":
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
        if settings.gemini_api_key:
            os.environ["GEMINI_API_KEY"] = settings.gemini_api_key
    elif provider == "nvidia":
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
        os.environ.pop("GEMINI_API_KEY", None)
        if settings.nvidia_api_key:
            os.environ["NVIDIA_NIM_API_KEY"] = settings.nvidia_api_key
        os.environ["NVIDIA_NIM_API_BASE"] = settings.nvidia_base_url
    return provider


def build_adk_model(
    settings: Settings,
    *,
    tier: str,
    provider_override: ProviderName | None = None,
) -> Any:
    """Return either a Gemini model string or LiteLlm wrapper for NVIDIA Build."""
    provider = provider_override or settings.resolve_provider()
    fast_model, strong_model = settings.resolve_models(provider)
    model_name = strong_model if tier == "strong" else fast_model
    if provider == "nvidia":
        from google.adk.models.lite_llm import LiteLlm

        return LiteLlm(
            model=model_name,
            api_base=settings.nvidia_base_url,
            api_key=settings.nvidia_api_key,
            timeout=settings.llm_timeout_seconds,
            # Keep NVIDIA NIM agent turns responsive (~2s vs 40s thinking traces)
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
    return model_name


def estimate_cost_usd(model_name: str, total_tokens: int) -> float:
    """Estimate USD spend from token count and model tier."""
    lower = model_name.lower()
    if ":free" in lower or lower.endswith("/free"):
        return 0.0
    rate = _COST_PER_1M_TOKENS["pro"] if "pro" in lower else _COST_PER_1M_TOKENS["flash"]
    return round((total_tokens / 1_000_000) * rate, 6)


class RunBudgetTracker:
    """Tracks token, cost, and MCP tool-call budgets for a single review run."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.total_tokens = 0
        self.total_cost_usd = 0.0
        self.mcp_calls = 0

    def record_tokens(self, tokens: int, model_name: str) -> None:
        self.total_tokens += max(0, tokens)
        self.total_cost_usd = round(
            self.total_cost_usd + estimate_cost_usd(model_name, tokens),
            6,
        )
        if self.total_tokens > self.settings.max_tokens_per_review:
            raise BudgetExceededError(
                f"Token budget exceeded ({self.total_tokens} > {self.settings.max_tokens_per_review})"
            )
        if self.total_cost_usd > self.settings.max_cost_usd_per_review:
            raise BudgetExceededError(
                f"Cost budget exceeded (${self.total_cost_usd:.4f} > ${self.settings.max_cost_usd_per_review:.2f})"
            )

    def record_mcp_call(self) -> None:
        self.mcp_calls += 1
        if self.mcp_calls > self.settings.max_mcp_tool_calls:
            raise BudgetExceededError(
                f"MCP tool-call budget exceeded ({self.mcp_calls} > {self.settings.max_mcp_tool_calls})"
            )


def _is_non_retryable(exc: Exception) -> bool:
    """Return True for permanent auth/model-not-found/budget errors."""
    if isinstance(exc, BudgetExceededError):
        return True
    name = type(exc).__name__
    if name in {"AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError"}:
        return True
    msg = str(exc)
    return any(code in msg for code in ("401", "403", "404", "410"))


async def run_with_backoff[T](
    fn: Callable[[], Awaitable[T]],
    *,
    timeout_seconds: float,
    max_retries: int,
    label: str,
) -> T:
    """Execute an async LLM/tool call with explicit timeout and exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return await asyncio.wait_for(fn(), timeout=timeout_seconds)
        except Exception as exc:
            if _is_non_retryable(exc):
                raise ReviewPipelineError(f"{label} non-retryable error: {exc}") from exc
            last_exc = exc
            if attempt >= max_retries:
                break
            delay = min(16.0, (2**attempt) + random.uniform(0.1, 0.6))
            await asyncio.sleep(delay)
    raise ReviewPipelineError(f"{label} failed after {max_retries + 1} attempts: {last_exc}")


TraceCallback = Callable[[TraceEvent], Awaitable[None] | None]


async def emit_trace(callback: TraceCallback | None, event: TraceEvent) -> None:
    """Invoke optional async or sync trace callback safely."""
    if callback is None:
        return
    maybe = callback(event)
    if asyncio.iscoroutine(maybe):
        await maybe
